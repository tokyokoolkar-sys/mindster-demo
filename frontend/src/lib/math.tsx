"use client";
// KaTeX rendering. <Tex> renders one formula; <MathText> renders text with $...$ (inline) and $$...$$
// (display) spans, leaving the rest as plain text. Bad TeX shows the raw source, never throws.
import katex from "katex";
import { Fragment, useMemo } from "react";

export function Tex({ tex, display = false }: { tex: string; display?: boolean }) {
  const html = useMemo(() => katex.renderToString(tex, { displayMode: display, throwOnError: false, output: "html" }), [tex, display]);
  return <span className={display ? "block my-2" : undefined} dangerouslySetInnerHTML={{ __html: html }} />;
}

export function MathText({ text }: { text: string }) {
  const parts = useMemo(() => text.split(/(\$\$[\s\S]+?\$\$|\$[^$\n]+?\$)/g), [text]);
  return (
    <>
      {parts.map((p, i) =>
        p.startsWith("$$") ? <Tex key={i} tex={p.slice(2, -2)} display /> :
        p.startsWith("$") && p.length > 2 ? <Tex key={i} tex={p.slice(1, -1)} /> :
        <Fragment key={i}>{p}</Fragment>)}
    </>
  );
}

const SUP: Record<string, string> = { "0": "⁰", "1": "¹", "2": "²", "3": "³", "4": "⁴", "5": "⁵", "6": "⁶", "7": "⁷", "8": "⁸", "9": "⁹", "-": "⁻", n: "ⁿ", x: "ˣ" };

/** Problem text from the backend is plain ASCII maths ("(3x + 1)^2", "2x - 1"). Shown as typeset text:
 *  ^n becomes a superscript and a spaced minus becomes a real minus sign. $...$ spans still go to KaTeX. */
export function prettyMath(text: string) {
  return text
    .replace(/\^\(?(-?[0-9nx]+)\)?/g, (_, e: string) => [...e].map(c => SUP[c] ?? c).join(""))
    .replace(/ - /g, " − ")
    .replace(/(\d)\*(?=[a-z(])/g, "$1·");
}

export function ProblemText({ text }: { text: string }) {
  return <MathText text={text.includes("$") ? text : prettyMath(text)} />;
}
