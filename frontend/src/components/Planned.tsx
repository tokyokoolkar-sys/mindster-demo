"use client";
// The two "Later" tabs from the mockup: what is planned, clearly marked as not built.

export function PlannedPack() {
  const cards: [string, string][] = [
    ["Summary", "Key ideas of a chapter, every line cited to a page."],
    ["Flashcards", "Flip, mark known or again."],
    ["Quiz", "A wrong pick saves a gap, the same as a failed trace check."],
  ];
  return (
    <div className="doc">
      <span className="tag planned">Planned</span>
      <h1>Study <i>packs</i></h1>
      <div className="muted">Not in the first build. This is how it would work.</div>
      <div className="cards3 mt-5">{cards.map(([a, b]) => <div key={a} className="glass pcard"><b>{a}</b><p>{b}</p></div>)}</div>
    </div>
  );
}

export function PlannedLms() {
  return (
    <div className="doc">
      <span className="tag planned">Planned</span>
      <h1>LMS <i>sync</i></h1>
      <div className="muted">Not in the first build. Today you upload up to 3 PDFs per course yourself.</div>
      <div className="glass pcard mt-5">
        <b>How it would work</b>
        <p>Connect your campus LMS once. New slides arrive every hour, land in the right course, and go through the same formula check as an upload.</p>
      </div>
    </div>
  );
}
