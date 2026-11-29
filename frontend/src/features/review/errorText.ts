"use client";
import { ApiError } from "@/lib/api";

/** Backend errors are shown as-is; anything else means the request never got an answer. */
export function errorText(err: unknown): string {
  return err instanceof ApiError ? err.message : "Could not reach the server.";
}
