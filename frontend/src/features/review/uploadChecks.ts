"use client";

const MAX_BYTES = 20 * 1024 * 1024;

/** Client-side checks run before upload. An empty list means the selection can be sent. */
export function checkFiles(files: File[]): string[] {
  const problems: string[] = [];
  if (files.length > 3) problems.push("You can upload up to 3 PDFs at once.");
  for (const f of files) {
    if (f.size > MAX_BYTES) problems.push(`${f.name} is larger than 20 MB.`);
    if (f.type !== "application/pdf" && !/\.pdf$/i.test(f.name)) problems.push(`${f.name} is not a PDF.`);
  }
  return problems;
}

export function formatMb(bytes: number): string {
  return (bytes / (1024 * 1024)).toFixed(1);
}
