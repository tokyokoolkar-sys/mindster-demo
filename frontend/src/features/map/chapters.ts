// Chapter colours, shared by the prerequisite map and the course-card preview. A concept belongs to the chapter
// whose page range holds the concept's page.
import type { Chapter, Concept, Outline } from "@/lib/types";

/** One muted hue per chapter, readable on paper and on the dark themes. */
export const HUES = ["#4f7cc9", "#3f9a6b", "#c98a2e", "#c0573f", "#8a63c4", "#2f9aa6", "#b85c94"];

export const hueOf = (ch: Chapter | undefined) => (ch ? HUES[(ch.number - 1) % HUES.length] : null);

export function chaptersOf(concepts: Concept[], outline: Outline | null): Map<string, Chapter> {
  const m = new Map<string, Chapter>();
  for (const c of concepts) {
    const ch = outline?.chapters.find(x => x.page_from != null && c.page != null && c.page >= x.page_from && c.page <= (x.page_to ?? x.page_from));
    if (ch) m.set(c.id, ch);
  }
  return m;
}
