"use client";
import { useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import { MathText } from "@/lib/math";
import { useApp } from "@/lib/store";
import type { AskResponse } from "@/lib/types";
import { errorText } from "./errors";

const SUGGESTIONS = [
  "How do I differentiate a composite function like f(g(x))?",
  "What base does log x use in these notes?",
  "What is the power rule?",
  "What is the capital of France?",
];

type Msg =
  | { id: number; kind: "user"; text: string }
  | { id: number; kind: "pending" }
  | { id: number; kind: "answer"; res: AskResponse }
  | { id: number; kind: "error"; question: string; message: string };

export function ChatPane() {
  const app = useApp();
  // A different course starts a fresh conversation: the body remounts with empty state.
  return <ChatBody key={app.course!.id} />;
}

function ChatBody() {
  const app = useApp();
  const course = app.course!;
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const nextId = useRef(0);
  const listRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const list = listRef.current;
    if (list) list.scrollTop = list.scrollHeight;
  }, [msgs]);

  function replace(id: number, m: Msg) {
    setMsgs(list => list.map(x => (x.id === id ? m : x)));
  }

  async function run(question: string, slot: number) {
    setBusy(true);
    try {
      const res = await api.ask(course.id, question);
      replace(slot, { id: slot, kind: "answer", res });
    } catch (e) {
      replace(slot, { id: slot, kind: "error", question, message: errorText(e) });
    } finally {
      setBusy(false);
    }
  }

  function send(text: string) {
    const q = text.trim();
    if (!q || busy) return;
    const userId = ++nextId.current;
    const slot = ++nextId.current;
    setMsgs(list => [...list, { id: userId, kind: "user", text: q }, { id: slot, kind: "pending" }]);
    void run(q, slot);
  }

  function retry(id: number, question: string) {
    if (busy) return;
    replace(id, { id, kind: "pending" });
    void run(question, id);
  }

  function submit() {
    const q = draft.trim();
    if (!q || busy) return;
    setDraft("");
    send(q);
  }

  const version = course.versions.find(v => v.id === course.active_source_version_id);
  const ready = !!version;

  return (
    <>
      <div className="askhead"><b>Ask</b><span className="tag working">Working</span></div>
      <div className="reading">
        {ready
          ? <>Every answer searches all <b>{version.total_pages} pages</b> of this course and cites the page it used. If the pages don&apos;t support an answer, it says so.</>
          : "Upload a PDF first. Answers come only from your course material."}
      </div>

      <div ref={listRef} className="chat" aria-live="polite">
        {msgs.length === 0 ? (
          ready ? (
            <>
              <div className="mt-3.5"><b className="serif text-2xl">Ask anything about <i>{course.title}</i>.</b></div>
              <div className="sugg">
                {SUGGESTIONS.map(s => <button key={s} type="button" onClick={() => send(s)}>✦ {s}</button>)}
              </div>
            </>
          ) : <div className="muted mt-3.5 text-[13px]">Nothing to ask about yet.</div>
        ) : (
          msgs.map(m => <MessageView key={m.id} m={m} busy={busy} onRetry={retry} />)
        )}
      </div>

      <form onSubmit={e => { e.preventDefault(); submit(); }} className="askform">
        <input
          className="inp"
          maxLength={1000}
          aria-label="Your question"
          placeholder={ready ? "Ask about your course material…" : "Upload a PDF to start asking"}
          disabled={!ready}
          value={draft}
          onChange={e => setDraft(e.target.value)}
        />
        <button className="btn shrink-0" disabled={busy || !ready}>Ask</button>
      </form>
    </>
  );
}

function MessageView({ m, busy, onRetry }: { m: Msg; busy: boolean; onRetry: (id: number, question: string) => void }) {
  if (m.kind === "user") {
    return (
      <div className="qbub"><MathText text={m.text} /></div>
    );
  }
  if (m.kind === "pending") {
    return <div className="typing py-1.5" role="status"><span /><span /><span /><span className="mono !h-auto !w-auto !animate-none !bg-transparent">reading your notes…</span></div>;
  }
  if (m.kind === "error") {
    return (
      <div className="banner conf">
        <p role="alert" className="text-pop">{m.message}</p>
        <button type="button" className="btn ghost sm mt-2" disabled={busy} onClick={() => onRetry(m.id, m.question)}>Retry</button>
      </div>
    );
  }
  return <AnswerView res={m.res} />;
}

function AnswerView({ res }: { res: AskResponse }) {
  const app = useApp();
  const paragraphs = res.answer_markdown.split(/\n\s*\n/).map(p => p.trim()).filter(Boolean);
  const insufficient = res.status === "insufficient_evidence";
  const showSources = !insufficient && res.claims.length > 0;
  const jump = res.page_jump;
  const jumpQuote = jump === null ? null : (res.claims.find(c => c.page_number === jump)?.quote ?? null);
  const dropped = res.dropped_count;

  const st = ({ supported: ["working", "Supported"], conflicting_sources: ["replay", "Sources disagree"], insufficient_evidence: ["planned", "Not enough evidence"] } as Record<string, [string, string]>)[res.status] ?? ["planned", res.status];

  return (
    <div className="abub">
      <div className="status">
        <span className={`tag ${st[0]}`}>{st[1]}</span>
        <span className="mono">{res.claims.length} citation{res.claims.length === 1 ? "" : "s"} checked · {dropped} dropped</span>
      </div>
      {res.status === "conflicting_sources" && res.conflict_note && (
        <div className="banner conf"><b>Two sources, two answers.</b> <MathText text={res.conflict_note} /></div>
      )}
      {insufficient ? (
        <div className="banner ins">{paragraphs.map((p, i) => <MathText key={i} text={p} />)} Try asking about something covered in your notes.</div>
      ) : paragraphs.map((p, i) => <p key={i}><MathText text={p} /></p>)}

      {showSources && (
        <div>
          {res.claims.map((c, i) => (
            <button key={i} type="button" className="cite" title={c.quote} onClick={() => app.openPage(c.page_number, c.quote)}>
              <b>p{c.page_number}</b><span>{c.quote}</span>
            </button>
          ))}
        </div>
      )}
      {jump !== null && !insufficient && !showSources && (
        <button type="button" className="btn ghost sm mt-1" onClick={() => app.openPage(jump, jumpQuote)}>Open page {jump}</button>
      )}

      <button type="button" className="btn mt-3 w-full" onClick={() => app.startTrace()}>Test my understanding →</button>
      <div className="mono mt-2">
        Live · {(res.meta.latency_ms / 1000).toFixed(1)} s · Rp {res.meta.cost_idr.toFixed(2)}{res.meta.cache_hit && " · cached"}
      </div>
    </div>
  );
}
