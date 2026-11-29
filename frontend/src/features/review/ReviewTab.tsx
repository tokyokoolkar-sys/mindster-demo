"use client";
import { EdgeReview } from "./EdgeReview";
import { FormulaReview } from "./FormulaReview";
import { PlannedCard } from "./PlannedCard";
import { SourcesSection } from "./SourcesSection";

export function ReviewTab() {
  return (
    <div className="p-8">
      <div className="mx-auto max-w-3xl space-y-12">
        <SourcesSection />
        <FormulaReview />
        <EdgeReview />
        <PlannedCard />
      </div>
    </div>
  );
}
