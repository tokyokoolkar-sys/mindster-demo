"use client";
import { ApiError } from "@/lib/api";

/** The text to show for a failed request: the backend's message for an ApiError, otherwise a fixed line. */
export function errorText(e: unknown): string {
  return e instanceof ApiError ? e.message : "Could not reach the server.";
}
