"use client";
import { useApp } from "@/lib/store";
import { EdgeRow } from "./EdgeRow";
import { SectionHead } from "./SectionHead";

export function EdgeReview() {
  const app = useApp();
  const course = app.course!;
  const versionId = course.active_source_version_id;
  const names = new Map((app.graph?.concepts ?? []).map((c): [string, string] => [c.id, c.name]));
  const pending = (app.graph?.edges ?? []).filter(e => e.review_status !== "approved" && e.review_status !== "rejected");

  let body;
  if (!versionId) body = <p className="text-soft">Upload a PDF first.</p>;
  else if (pending.length === 0) body = <p className="text-ok">All prerequisite links are approved.</p>;
  else body = (
    <ul>
      {pending.map(edge => (
        <EdgeRow
          key={edge.id}
          edge={edge}
          versionId={versionId}
          // from_concept_id is the prerequisite; to_concept_id is the concept that needs it.
          fromName={names.get(edge.from_concept_id) ?? "Unknown concept"}
          toName={names.get(edge.to_concept_id) ?? "Unknown concept"}
        />
      ))}
    </ul>
  );

  return (
    <section>
      <SectionHead title="Prerequisite links to review">Links the graph inferred between concepts. Approve the ones that hold, reject the rest.</SectionHead>
      {body}
    </section>
  );
}
