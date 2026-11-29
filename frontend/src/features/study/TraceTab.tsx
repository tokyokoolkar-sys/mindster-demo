"use client";
// Test my understanding: answer a problem; if it is wrong, each concept it rests on is checked in turn until the
// weak one is found. The path shows the checks (passed, missed, current, ahead). Play demo types in the scripted
// answers for the seeded problem, so the whole flow can be seen without typing.
import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { api, ApiError, stepKey } from "@/lib/api";
import { MathText, ProblemText } from "@/lib/math";
import { useApp } from "@/lib/store";
import type { Problem, Trace } from "@/lib/types";
import { errorText } from "./errors";

type Failure = { message: string; conflict: boolean };
// A network failure keeps the answer and its key so Retry sends the same request again.
type Retry = { answer: string; key: string };

// Play demo: the scripted answers for the seeded problem, keyed by the prompt they answer. The root answer forgets
// the inner derivative; the checks then get the inner function and du/dx right and miss the chain rule itself, so
// the trace stops on a Chain rule gap. Only offered on a problem whose prompt is in this table.
const DEMO: Record<string, string> = {
  "Differentiate y = (3x + 1)^2.": "2(3x+1)",
  "Identify the inner function u = g(x) in y = (3x + 1)^2.": "3x+1",
  "What is du/dx for u = 3x + 1?": "3",
};
const TYPE_MS = 70;
const wait = (ms: number) => new Promise(r => setTimeout(r, ms));

export function TraceTab() {
  const app = useApp();
  const course = app.course!;
  const { nonce, problemId } = app.trace;
  const [root, setRoot] = useState<Problem | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    (async () => {
      try {
        const list = await api.problems(course.id);
        let found = problemId ? list.find(p => p.id === problemId) : undefined;
        // Saved gaps can start a practice problem, which is not in the non-practice list.
        if (problemId && !found) found = (await api.problems(course.id, true)).find(p => p.id === problemId);
        if (live) { setRoot(found ?? list[0] ?? null); setLoadError(null); }
      } catch (e) {
        if (live) setLoadError(errorText(e));
      } finally {
        if (live) setLoaded(true);
      }
    })();
    return () => { live = false; };
  }, [course.id, nonce, problemId]);

  let body;
  if (loadError) body = <div role="alert" className="banner conf">{loadError}</div>;
  else if (!loaded) body = <p className="muted">Loading…</p>;
  else if (!root) body = <p className="muted">No practice problems in this course yet.</p>;
  // The key restarts the flow for each request and each root problem.
  else body = <TraceFlow key={`${nonce}:${root.id}`} root={root} onRoot={setRoot} />;

  return (
    <div className="doc">
      <div className="crumb">{course.title} / Test my understanding</div>
      <h1>Test my <i>understanding</i></h1>
      <p className="muted">Answer a problem. If it is wrong, each idea it rests on is checked, one at a time, until the weak one is found.</p>
      {body}
    </div>
  );
}

type Node = { state: "pass" | "miss" | "unclear" | "now" | "ahead"; name: string };

function TraceFlow({ root, onRoot }: { root: Problem; onRoot: (p: Problem) => void }) {
  const app = useApp();
  const course = app.course!;
  const inputId = useId();
  const [answer, setAnswer] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<Failure | null>(null);
  const [rootMessage, setRootMessage] = useState<string | null>(null);
  const [correct, setCorrect] = useState(false);
  const [trace, setTrace] = useState<Trace | null>(null);
  const [retry, setRetry] = useState<Retry | null>(null);
  const [savedId, setSavedId] = useState<string | null>(null);
  const [demo, setDemo] = useState(false);
  const mounted = useRef(true);
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; }; }, []);

  function startOver() {
    setTrace(null); setCorrect(false); setRootMessage(null); setError(null); setRetry(null); setAnswer("");
  }

  async function checkRoot(e: FormEvent) {
    e.preventDefault();
    const text = answer.trim();
    if (!text || busy) return;
    setBusy(true); setError(null); setRootMessage(null); setCorrect(false);
    try {
      const res = await api.traceStart(course.id, root.id, text);
      if (res.outcome === "clarify") setRootMessage(res.message);
      else if (res.outcome === "correct") setCorrect(true);
      else { setTrace(res.trace); setAnswer(""); }
    } catch (err) {
      setError({ message: errorText(err), conflict: false });
    } finally {
      setBusy(false);
    }
  }

  async function tryPractice() {
    setBusy(true); setError(null);
    try {
      const all = await api.problems(course.id, true);
      const first = all.find(p => p.target_concept_id === root.target_concept_id) ?? all[0];
      if (first) onRoot(first);
      else setError({ message: "No practice problems in this course yet.", conflict: false });
    } catch (err) {
      setError({ message: errorText(err), conflict: false });
    } finally {
      setBusy(false);
    }
  }

  async function sendStep(traceId: string, text: string, key: string) {
    setBusy(true); setError(null);
    try {
      const next = await api.traceStep(course.id, traceId, text, key);
      setRetry(null); setAnswer(""); setTrace(next);
    } catch (err) {
      // Any server answer ends this key's life; only a network failure keeps it for Retry.
      setRetry(err instanceof ApiError ? null : { answer: text, key });
      setError({ message: errorText(err), conflict: err instanceof ApiError && err.status === 409 });
    } finally {
      setBusy(false);
    }
  }

  function submitStep(e: FormEvent) {
    e.preventDefault();
    const text = answer.trim();
    if (!trace || !text || busy || retry) return;
    void sendStep(trace.trace_id, text, stepKey());
  }

  async function saveGap(traceId: string) {
    setBusy(true); setError(null);
    try {
      await api.saveGap(course.id, traceId);
      // Locked before the refresh, so a failed refresh cannot lead to a second save of the same trace.
      setSavedId(traceId);
      await app.refreshGaps();
    } catch (err) {
      setError({ message: errorText(err), conflict: false });
    } finally {
      setBusy(false);
    }
  }

  // The chain-rule check asks the root prompt again; in the demo it gets the same wrong answer.
  const canDemo = root.prompt_text in DEMO;
  async function playDemo() {
    setDemo(true); setError(null); setRootMessage(null); setCorrect(false);
    try {
      let t = trace?.status === "active" ? trace : null;
      if (!t) setTrace(null);
      for (;;) {
        const p = t ? t.current_check?.prompt_text : root.prompt_text;
        const a = p === undefined ? undefined : DEMO[p];
        if (!a) break;
        for (let k = 1; k <= a.length; k++) { if (!mounted.current) return; setAnswer(a.slice(0, k)); await wait(TYPE_MS); }
        await wait(350);
        if (!t) {
          const res = await api.traceStart(course.id, root.id, a);
          if (res.outcome !== "trace") { setAnswer(""); if (res.outcome === "correct") setCorrect(true); break; }
          t = res.trace;
        } else {
          t = await api.traceStep(course.id, t.trace_id, a, stepKey());
        }
        if (!mounted.current) return;
        setAnswer(""); setTrace(t);
        if (t.status !== "active") break;
        await wait(700);
      }
    } catch (err) {
      if (mounted.current) setError({ message: errorText(err), conflict: err instanceof ApiError && err.status === 409 });
    } finally {
      if (mounted.current) setDemo(false);
    }
  }
  const locked = busy || demo;

  // The path: checks done (pass or miss), the current one, and the ones still ahead.
  const done = trace?.history ?? [];
  const active = trace?.status === "active";
  const count = trace ? Math.max(trace.total_steps, done.length + (active ? 1 : 0)) : 0;
  const nodes: Node[] = Array.from({ length: count }, (_, i) => {
    const h = done[i];
    if (h) return { state: h.grade === "pass" ? "pass" : h.grade === "fail" ? "miss" : "unclear", name: h.concept_name };
    if (i === done.length && active) return { state: "now", name: trace?.current_check?.concept_name ?? "" };
    return { state: "ahead", name: "" };
  });
  const reached = nodes.filter(n => n.state !== "ahead").length;
  const fill = count > 1 ? (100 * Math.max(0, reached - 1)) / (count - 1) : 0;

  const demoBtn = canDemo && (
    <button type="button" className="btn ghost" disabled={locked} onClick={() => void playDemo()} title="Type in the demo answers">
      {demo ? "Playing…" : "Play demo"}
    </button>
  );

  const check = trace?.current_check;
  const gap = trace?.gap;
  return (
    <div className="trace">
      <div className="problem">
        <div className="mono">
          Problem · <ProblemText text={root.prompt_text} />
          {active && " · that was not right, so we check what it rests on"}
        </div>

        {nodes.length > 0 && (
          <ol className="path" aria-label="Checks" style={{ "--fill": `${fill}%` } as React.CSSProperties}>
            {nodes.map((n, i) => (
              <li key={i} className={`pnode ${n.state}`} aria-current={n.state === "now" ? "step" : undefined}>
                <span className="ring">{n.state === "pass" ? "✓" : n.state === "miss" ? "✗" : i + 1}</span>
                <span className="nm">{n.name || " "}</span>
              </li>
            ))}
          </ol>
        )}

        {!trace && (
          <form onSubmit={checkRoot} className="qrow">
            <label htmlFor={inputId} className="q">Your answer</label>
            <input id={inputId} className="inp" placeholder="e.g. 6(3x+1)" autoComplete="off" value={answer} disabled={locked} onChange={e => setAnswer(e.target.value)} />
            <button className="btn" disabled={locked || !answer.trim()}>Check</button>
            {demoBtn}
          </form>
        )}
        {!trace && rootMessage && <p className="note warn">{rootMessage}</p>}
        {correct && (
          <div role="status" className="note ok">
            Correct. Nothing to trace.
            <button type="button" className="btn ghost sm ml-3" disabled={locked} onClick={() => void tryPractice()}>Try a practice problem</button>
          </div>
        )}

        {active && check && trace && (
          <form onSubmit={submitStep} className="qrow">
            <label htmlFor={inputId} className="q"><ProblemText text={check.prompt_text} /></label>
            <input id={inputId} className="inp" autoComplete="off" value={answer} disabled={locked || retry !== null} onChange={e => setAnswer(e.target.value)} />
            {retry ? <button type="button" className="btn" disabled={locked} onClick={() => void sendStep(trace.trace_id, retry.answer, retry.key)}>Retry</button>
              : <button className="btn" disabled={locked || !answer.trim()}>Check</button>}
            {demoBtn}
          </form>
        )}
        {active && check?.is_clarification && <p className="note warn">I could not read that answer. Write it as a single expression in x, e.g. 6(3x+1).</p>}
      </div>

      {trace && !active && (gap && trace.status === "stopped_gap_found" ? (
        <section className="verdict viewin">
          <div className="mono up text-pop">Candidate gap</div>
          <h2>{gap.concept_name}</h2>
          {trace.note && <p className="muted"><MathText text={trace.note} /></p>}
          <blockquote><MathText text={excerpt(gap.evidence.text)} /></blockquote>
          <div className="row flex-wrap">
            <button type="button" className="btn" disabled={busy || savedId === trace.trace_id} onClick={() => void saveGap(trace.trace_id)}>
              {savedId === trace.trace_id ? "Saved ✓" : "Save gap"}
            </button>
            <button type="button" className="btn ghost" onClick={() => app.openPage(gap.evidence.page_number, firstLine(gap.evidence.text))}>Evidence: page {gap.evidence.page_number}</button>
            <button type="button" className="btn ghost" onClick={() => app.highlightConcept(gap.concept_id)}>See it on the map</button>
            <button type="button" className="btn ghost" onClick={startOver}>Start over</button>
          </div>
        </section>
      ) : (
        <section className="verdict viewin">
          <p className="muted m-0"><MathText text={trace.note ?? "This check ended without a clear gap."} /></p>
          <button type="button" className="btn ghost mt-3" onClick={startOver}>Start over</button>
        </section>
      ))}

      {trace?.practice_problem && !active && (
        <button type="button" className="btn ghost self-start" onClick={() => onRoot(trace.practice_problem!)}>
          Practise: <ProblemText text={trace.practice_problem.prompt_text} />
        </button>
      )}

      {done.length > 0 && (
        <div className="hist">
          {done.map((h, i) => (
            <div key={i}>
              <span className="mono">{h.concept_name}</span>
              <span className="ans">{h.answer}</span>
              <span className={`tag ${h.grade === "pass" ? "working" : h.grade === "fail" ? "pop" : "planned"}`}>{h.grade === "pass" || h.grade === "fail" ? h.grade : "unclear"}</span>
            </div>
          ))}
        </div>
      )}

      {error && (
        <div role="alert" className="banner conf">
          {error.message}
          {error.conflict && <button type="button" className="btn ghost sm ml-3" onClick={startOver}>Start over</button>}
        </div>
      )}
    </div>
  );
}

const excerpt = (text: string) => (text.length > 400 ? `${text.slice(0, 400)}…` : text);
const firstLine = (text: string) => text.split("\n")[0];
