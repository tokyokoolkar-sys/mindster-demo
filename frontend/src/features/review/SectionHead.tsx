"use client";
import type { ReactNode } from "react";

export function SectionHead({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="mb-4">
      <h2 className="font-serif text-3xl">{title}</h2>
      <p className="mt-1 text-soft">{children}</p>
    </div>
  );
}
