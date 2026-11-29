import hashlib
import math
import os
import sqlite3
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from google import genai
from google.genai import types
from pydantic import BaseModel

EMBED_DIM = 768
EMBED_BATCH_SIZE = 100
# One attempt plus one retry.
ATTEMPTS = 2
# Per HTTP call. Without it a stalled request (seen live: 504s under load) hangs the API worker forever.
HTTP_TIMEOUT_MS = 30_000

UNAVAILABLE_MESSAGE = "The AI service is unavailable right now. Try again in a minute."
BUDGET_MESSAGE = "The project's AI budget for this period is used up."


class Transport(Protocol):
    def generate_json(
        self, *, model: str, system: str, prompt: str, schema: type[BaseModel]
    ) -> tuple[str, int, int]: ...

    def embed(self, *, model: str, texts: list[str], task_type: str) -> list[list[float]]: ...


class GenaiTransport:
    def __init__(self, api_key: str) -> None:
        self._api_key = api_key
        self._client: genai.Client | None = None

    def _sdk(self) -> genai.Client:
        # Created on first use, so building the transport never touches the network.
        if self._client is None:
            self._client = genai.Client(api_key=self._api_key, http_options={"timeout": HTTP_TIMEOUT_MS})
        return self._client

    def generate_json(
        self, *, model: str, system: str, prompt: str, schema: type[BaseModel]
    ) -> tuple[str, int, int]:
        response = self._sdk().models.generate_content(
            model=model,
            contents=prompt,
            config={
                "response_mime_type": "application/json",
                "response_schema": schema,
                "system_instruction": system,
                "temperature": 0,
            },
        )
        usage = response.usage_metadata
        input_tokens = (usage.prompt_token_count if usage else None) or 0
        output_tokens = (usage.candidates_token_count if usage else None) or 0
        return response.text or "", input_tokens, output_tokens

    def embed(self, *, model: str, texts: list[str], task_type: str) -> list[list[float]]:
        vectors: list[list[float]] = []
        for start in range(0, len(texts), EMBED_BATCH_SIZE):
            batch = texts[start : start + EMBED_BATCH_SIZE]
            result = self._sdk().models.embed_content(
                model=model,
                contents=batch,
                config=types.EmbedContentConfig(
                    task_type=task_type, output_dimensionality=EMBED_DIM
                ),
            )
            for embedding in result.embeddings or []:
                vectors.append(list(embedding.values or []))
        return vectors


@dataclass(frozen=True)
class Pricing:
    # IDR per 1M tokens. Defaults are placeholders; from_env reads the real values.
    input_per_m: float = 0.0
    output_per_m: float = 0.0
    embed_per_m: float = 0.0


class BudgetExceeded(Exception):
    pass


class LlmUnavailable(Exception):
    pass


def _cache_key(
    *,
    user_id: str,
    course_id: str | None,
    version_id: str | None,
    model_id: str,
    operation: str,
    system: str,
    prompt: str,
    schema: type[BaseModel],
) -> str:
    # Hashing the system and prompt together keeps the key short and keeps prompt text out of the table.
    prompt_digest = hashlib.sha256((system + "\x1e" + prompt).encode("utf-8")).hexdigest()
    parts = [
        user_id,
        course_id or "",
        version_id or "",
        model_id,
        operation,
        prompt_digest,
        schema.__name__,
    ]
    return hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()


def _normalize(vector: list[float]) -> list[float]:
    if len(vector) != EMBED_DIM:
        raise ValueError(f"embedding must have {EMBED_DIM} floats, got {len(vector)}")
    # Dimensions below 3072 are not normalized by the API, so cosine search needs this here.
    norm = math.sqrt(sum(x * x for x in vector))
    if norm == 0.0:
        raise ValueError("embedding has zero norm and cannot be normalized")
    return [x / norm for x in vector]


def _call_with_retry[T](call: Callable[[], T]) -> T:
    last_error: Exception | None = None
    for _ in range(ATTEMPTS):
        try:
            return call()
        except Exception as exc:
            last_error = exc
    # The chained error can carry SDK details, so only the fixed message reaches the caller.
    raise LlmUnavailable(UNAVAILABLE_MESSAGE) from last_error


class GeminiClient:
    def __init__(
        self,
        conn: sqlite3.Connection,
        transport: Transport,
        *,
        model_id: str,
        embed_model: str = "gemini-embedding-001",
        pricing: Pricing = Pricing(),
        budget_cap_idr: float = 150000.0,
        replay_only: bool = False,
    ) -> None:
        self._conn = conn
        self._transport = transport
        self._model_id = model_id
        self._embed_model = embed_model
        self._pricing = pricing
        self._budget_cap_idr = budget_cap_idr
        self._replay_only = replay_only

    def generate(
        self,
        *,
        user_id: str,
        course_id: str | None,
        version_id: str | None,
        operation: str,
        system: str,
        prompt: str,
        schema: type[BaseModel],
    ) -> tuple[BaseModel, dict]:
        start = time.perf_counter()
        key = _cache_key(
            user_id=user_id,
            course_id=course_id,
            version_id=version_id,
            model_id=self._model_id,
            operation=operation,
            system=system,
            prompt=prompt,
            schema=schema,
        )

        cached = self._conn.execute(
            "SELECT response_json, is_replay_fixture FROM llm_cache WHERE cache_key = ?", (key,)
        ).fetchone()
        parsed_cache: BaseModel | None = None
        if cached is not None:
            # A row that no longer fits the schema (e.g. after a schema change) is treated as a miss
            # and overwritten by the live call below.
            try:
                parsed_cache = schema.model_validate_json(cached[0])
            except ValueError:
                parsed_cache = None
        if cached is not None and parsed_cache is not None:
            parsed = parsed_cache
            latency_ms = _elapsed_ms(start)
            self._log_usage(
                user_id=user_id,
                course_id=course_id,
                operation=operation,
                model_id=self._model_id,
                latency_ms=latency_ms,
                cost_idr=0.0,
                cache_hit=True,
            )
            return parsed, {
                "cache_hit": True,
                "replay": bool(cached[1]),
                "latency_ms": latency_ms,
                "cost_idr": 0.0,
                "model_id": self._model_id,
            }

        # Offline demo mode: a cache miss must not reach the network.
        if self._replay_only:
            raise LlmUnavailable(UNAVAILABLE_MESSAGE)
        self._check_budget()

        def attempt() -> tuple[str, int, int, BaseModel]:
            text, input_tokens, output_tokens = self._transport.generate_json(
                model=self._model_id, system=system, prompt=prompt, schema=schema
            )
            # A malformed or off-schema answer counts as a failed attempt and gets the retry.
            return text, input_tokens, output_tokens, schema.model_validate_json(text)

        text, input_tokens, output_tokens, parsed = _call_with_retry(attempt)
        latency_ms = _elapsed_ms(start)
        cost_idr = self._cost(input_tokens, output_tokens)

        self._conn.execute(
            "INSERT OR REPLACE INTO llm_cache "
            "(cache_key, user_id, course_id, operation, model_id, response_json, is_replay_fixture) "
            "VALUES (?, ?, ?, ?, ?, ?, 0)",
            (key, user_id, course_id, operation, self._model_id, text),
        )
        self._log_usage(
            user_id=user_id,
            course_id=course_id,
            operation=operation,
            model_id=self._model_id,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            latency_ms=latency_ms,
            cost_idr=cost_idr,
            cache_hit=False,
        )
        return parsed, {
            "cache_hit": False,
            "replay": False,
            "latency_ms": latency_ms,
            "cost_idr": cost_idr,
            "model_id": self._model_id,
        }

    def embed_documents(self, user_id: str, course_id: str | None, texts: list[str]) -> list[list[float]]:
        return self._embed(user_id, course_id, texts, "RETRIEVAL_DOCUMENT")

    def embed_query(self, user_id: str, course_id: str | None, text: str) -> list[float]:
        return self._embed(user_id, course_id, [text], "RETRIEVAL_QUERY")[0]

    def spent_idr(self) -> float:
        row = self._conn.execute(
            "SELECT COALESCE(SUM(estimated_cost_idr), 0.0) FROM usage_telemetry"
        ).fetchone()
        return float(row[0])

    def _embed(
        self, user_id: str, course_id: str | None, texts: list[str], task_type: str
    ) -> list[list[float]]:
        if not texts:
            return []
        # Embeddings are not cached, so offline demo mode has no vectors to serve.
        if self._replay_only:
            raise LlmUnavailable(UNAVAILABLE_MESSAGE)
        self._check_budget()

        start = time.perf_counter()
        raw_vectors = _call_with_retry(
            lambda: self._transport.embed(model=self._embed_model, texts=texts, task_type=task_type)
        )
        # Estimate only: about four characters per token. The API's own count is not returned here.
        embedding_tokens = sum(len(text) // 4 for text in texts)
        self._log_usage(
            user_id=user_id,
            course_id=course_id,
            operation="embed",
            model_id=self._embed_model,
            embedding_tokens=embedding_tokens,
            latency_ms=_elapsed_ms(start),
            cost_idr=embedding_tokens * self._pricing.embed_per_m / 1_000_000,
            cache_hit=False,
        )

        # A wrong shape is deterministic for this config, so it is reported at once, not retried.
        if len(raw_vectors) != len(texts):
            raise ValueError(f"expected {len(texts)} embeddings, got {len(raw_vectors)}")
        return [_normalize(vector) for vector in raw_vectors]

    def _cost(self, input_tokens: int, output_tokens: int) -> float:
        return (
            input_tokens * self._pricing.input_per_m / 1_000_000
            + output_tokens * self._pricing.output_per_m / 1_000_000
        )

    def _check_budget(self) -> None:
        if self.spent_idr() >= self._budget_cap_idr:
            raise BudgetExceeded(BUDGET_MESSAGE)

    def _log_usage(
        self,
        *,
        user_id: str,
        course_id: str | None,
        operation: str,
        model_id: str,
        latency_ms: int,
        cost_idr: float,
        cache_hit: bool,
        input_tokens: int = 0,
        output_tokens: int = 0,
        embedding_tokens: int = 0,
    ) -> None:
        self._conn.execute(
            "INSERT INTO usage_telemetry "
            "(user_id, course_id, operation, model_id, input_tokens, output_tokens, "
            "embedding_tokens, latency_ms, estimated_cost_idr, cache_hit) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                user_id,
                course_id,
                operation,
                model_id,
                input_tokens,
                output_tokens,
                embedding_tokens,
                latency_ms,
                cost_idr,
                int(cache_hit),
            ),
        )
        self._conn.commit()


def _elapsed_ms(start: float) -> int:
    return int((time.perf_counter() - start) * 1000)


def from_env(conn: sqlite3.Connection) -> GeminiClient:
    model_id = os.environ.get("MODEL_ID", "")
    if not model_id:
        raise RuntimeError("MODEL_ID is not set; set it in the environment")

    replay_only = os.environ.get("REPLAY_ONLY") == "1"
    api_key = os.environ.get("GEMINI_API_KEY", "")
    if not api_key and not replay_only:
        raise RuntimeError("GEMINI_API_KEY is not set; it is required unless REPLAY_ONLY=1")

    pricing = Pricing(
        input_per_m=float(os.environ.get("PRICE_INPUT_PER_M_IDR", "0")),
        output_per_m=float(os.environ.get("PRICE_OUTPUT_PER_M_IDR", "0")),
        embed_per_m=float(os.environ.get("PRICE_EMBED_PER_M_IDR", "0")),
    )
    return GeminiClient(
        conn,
        GenaiTransport(api_key),
        model_id=model_id,
        embed_model=os.environ.get("EMBED_MODEL", "gemini-embedding-001"),
        pricing=pricing,
        budget_cap_idr=float(os.environ.get("BUDGET_CAP_IDR", "150000")),
        replay_only=replay_only,
    )
