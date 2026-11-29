"use client";
import { useEffect } from "react";
import { api } from "@/lib/api";
import { AppProvider, useApp } from "@/lib/store";
import { stage } from "@/lib/camera";
import { ScrollThumbs } from "./ScrollThumbs";
import { StarField, type Quiet } from "./StarField";
import { SignIn } from "./SignIn";
import { Library } from "./Library";
import { Workspace } from "./Workspace";

// Where the stars dim behind each screen's main text: [centre x, centre y, half width, half height].
const QUIET: Record<string, Quiet> = { signin: [.25, .64, .3, .33], library: [.33, .2, .4, .2], workspace: null };
// Star strength per screen, as in the mockup (.45 / .26 / .14 of its ink), scaled so sign-in is full strength.
const INK: Record<string, number> = { signin: 1, library: .7, workspace: .6 };

function Screens() {
  const app = useApp();
  const { resume } = app;

  // A still-valid session cookie skips sign-in.
  useEffect(() => {
    let live = true;
    (async () => {
      try { const user = await api.me(); const courses = await api.courses(); if (live) resume(user, courses); } catch { /* not signed in */ }
    })();
    return () => { live = false; };
  }, [resume]);

  return (
    <>
      <ScrollThumbs />
      <StarField quiet={QUIET[app.view]} ink={INK[app.view]} />
      <div className="relative z-[1] flex h-screen flex-col">
        <div ref={el => { stage.el = el; }} className="relative min-h-0 flex-1">
          {app.view === "signin" && <SignIn />}
          {app.view === "library" && <Library />}
          {app.view === "workspace" && <Workspace />}
        </div>
      </div>
    </>
  );
}

export function Shell() {
  return <AppProvider><Screens /></AppProvider>;
}
