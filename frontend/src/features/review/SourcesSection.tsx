"use client";
import { useRef, useState, type DragEvent } from "react";
import { api } from "@/lib/api";
import { useApp } from "@/lib/store";
import { errorText } from "./errorText";
import { SectionHead } from "./SectionHead";
import { checkFiles, formatMb } from "./uploadChecks";

export function SourcesSection() {
  const app = useApp();
  const course = app.course!;
  const versionId = course.active_source_version_id;
  const version = course.versions.find(v => v.id === versionId);
  const [files, setFiles] = useState<File[]>([]);
  const [dragging, setDragging] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [summary, setSummary] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const problems = checkFiles(files);

  // Same file picked twice is ignored; the name and size identify it.
  function addFiles(incoming: File[]) {
    setFiles(prev => {
      const next = [...prev];
      for (const f of incoming) {
        if (!next.some(x => x.name === f.name && x.size === f.size)) next.push(f);
      }
      return next;
    });
  }

  function onDragOver(e: DragEvent<HTMLDivElement>) {
    e.preventDefault();
    setDragging(!busy);
  }

  function onDrop(e: DragEvent<HTMLDivElement>) {
    e.preventDefault();
    setDragging(false);
    if (!busy) addFiles(Array.from(e.dataTransfer.files));
  }

  async function upload() {
    setBusy(true);
    setError(null);
    setSummary(null);
    try {
      const r = await api.upload(course.id, files);
      setSummary(`${r.total_pages} pages · ${r.passage_count} passages · ${r.flagged_passage_ids.length} formulas to check`);
      setFiles([]);
      await app.reloadCourse();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section>
      <SectionHead title="Sources">The PDFs this course is studied from, and how the active version looks.</SectionHead>

      <table className="w-full text-sm">
        <thead className="label text-left">
          <tr>
            <th className="py-1 font-normal">File</th>
            <th className="font-normal">Pages</th>
            <th className="font-normal">Status</th>
          </tr>
        </thead>
        <tbody>
          {course.files.map(f => (
            <tr key={f.id} className="border-t border-line">
              <td className="py-2">
                <button type="button" className="text-left hover:text-pop" onClick={() => app.openPage(1)}>{f.filename}</button>
              </td>
              <td>{f.page_count}</td>
              <td className="label">{version ? `v${version.version_number} · ${version.status}` : "—"}</td>
            </tr>
          ))}
          {course.files.length === 0 && (
            <tr><td colSpan={3} className="py-3 text-soft">No PDFs yet.</td></tr>
          )}
        </tbody>
      </table>

      <div
        onDragOver={onDragOver}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
        className={`mt-8 rounded-2xl border-2 border-dashed p-8 text-center ${dragging ? "border-pop" : "border-line"}`}
      >
        <p className="text-soft">Drop up to 3 PDFs here, or choose them.</p>
        <button type="button" className="btn ghost mt-3" disabled={busy} onClick={() => inputRef.current?.click()}>
          Choose PDFs
        </button>
        <input
          ref={inputRef}
          type="file"
          accept="application/pdf"
          multiple
          className="hidden"
          disabled={busy}
          onChange={e => {
            addFiles(Array.from(e.target.files ?? []));
            e.target.value = "";
          }}
        />
      </div>
      <p className="mt-2 text-sm text-soft">A new upload replaces the course&apos;s sources with a new version.</p>

      {files.length > 0 && (
        <ul className="mt-4">
          {files.map(f => (
            <li key={f.name + f.size} className="flex items-center justify-between border-t border-line py-2 text-sm">
              <span>
                {f.name} <span className="label">{formatMb(f.size)} MB</span>
              </span>
              <button
                type="button"
                className="btn ghost"
                disabled={busy}
                aria-label={`Remove ${f.name}`}
                onClick={() => setFiles(prev => prev.filter(x => x !== f))}
              >
                Remove
              </button>
            </li>
          ))}
        </ul>
      )}

      {problems.map((p, i) => (
        <p key={i} role="alert" className="mt-2 text-sm text-pop">{p}</p>
      ))}

      <div className="mt-4 flex flex-wrap items-center gap-3">
        <button
          type="button"
          className="btn"
          disabled={busy || files.length === 0 || problems.length > 0}
          onClick={upload}
        >
          Upload
        </button>
        {busy && <p role="status" className="text-sm text-soft">Reading your PDFs… this can take a minute.</p>}
      </div>
      {summary && <p className="label mt-3">{summary}</p>}
      {error && <p role="alert" className="mt-2 text-sm text-pop">{error}</p>}
    </section>
  );
}
