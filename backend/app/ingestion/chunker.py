from dataclasses import dataclass

import tiktoken

from app.ingestion.pdf_pipeline import PageText

CHUNK_TOKENS = 400
OVERLAP_TOKENS = 60
_STRIDE = CHUNK_TOKENS - OVERLAP_TOKENS


@dataclass(frozen=True)
class Chunk:
    page_number: int
    chunk_index: int
    text: str
    token_count: int


def chunk_pages(pages: list[PageText]) -> list[Chunk]:
    encoding = tiktoken.get_encoding("cl100k_base")
    chunks: list[Chunk] = []
    for page in pages:
        if not page.text.strip():
            continue
        # disallowed_special=() so text such as "<|endoftext|>" in a PDF is encoded as plain text
        # instead of raising.
        token_ids = encoding.encode(page.text, disallowed_special=())
        for chunk_index, window in enumerate(_windows(token_ids)):
            chunks.append(
                Chunk(
                    page_number=page.page_number,
                    chunk_index=chunk_index,
                    text=encoding.decode(window),
                    token_count=len(window),
                )
            )
    return chunks


def _windows(token_ids: list[int]) -> list[list[int]]:
    # Each window after the first starts _STRIDE tokens later, so it shares OVERLAP_TOKENS with
    # the one before it. Stopping as soon as a window reaches the end means the last window is
    # never entirely inside the previous one.
    windows: list[list[int]] = []
    start = 0
    while True:
        end = min(start + CHUNK_TOKENS, len(token_ids))
        windows.append(token_ids[start:end])
        if end == len(token_ids):
            return windows
        start += _STRIDE
