"use client";
// The round avatar that replaced the header bar. Clicking it opens Profile, Settings (the theme) and Sign out.
// `up` opens the menu above the avatar, for the sidebar footer.
import { useEffect, useRef, useState } from "react";
import { useApp, type Theme } from "@/lib/store";

const THEMES: [Theme, string][] = [["paper", "Graph paper"], ["chalk", "Chalk"], ["signal", "Signal"]];

// "Demo Account A" -> "A"; "Budi Santoso" -> "B".
const initial = (name: string) => (/\s([A-Z])$/.exec(name)?.[1] ?? name[0] ?? "?").toUpperCase();

export function ProfileMenu({ up = false }: { up?: boolean }) {
  const app = useApp();
  const [open, setOpen] = useState(false);
  const [panel, setPanel] = useState<"menu" | "profile" | "settings">("menu");
  const root = useRef<HTMLDivElement>(null);
  const name = app.user?.display_name || app.user?.email || "?";

  useEffect(() => {
    if (!open) return;
    const away = (e: PointerEvent) => { if (!root.current?.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("pointerdown", away);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("pointerdown", away); document.removeEventListener("keydown", esc); };
  }, [open]);

  const toggle = () => { setPanel("menu"); setOpen(o => !o); };

  return (
    <div ref={root} className={`pmenu ${up ? "up" : ""}`}>
      <button className="avatar" onClick={toggle} aria-haspopup="menu" aria-expanded={open} aria-label={`Account menu for ${name}`}>
        {initial(name)}
      </button>
      {open && (
        <div className="pdrop glass" role="menu">
          {panel === "menu" && <>
            <div className="who"><b>{name}</b><span className="mono">{app.user?.email}</span></div>
            <button role="menuitem" onClick={() => setPanel("profile")}>Profile</button>
            <button role="menuitem" onClick={() => setPanel("settings")}>Settings</button>
            <hr />
            <button role="menuitem" className="danger" onClick={() => { setOpen(false); void app.signOut(); }}>Sign out</button>
          </>}
          {panel === "profile" && <>
            <button className="back mono" onClick={() => setPanel("menu")}>‹ Profile</button>
            <div className="who"><b>{name}</b><span className="mono">{app.user?.email}</span></div>
            <div className="mono px-3 pb-2">{app.courses.length} course{app.courses.length === 1 ? "" : "s"}</div>
          </>}
          {panel === "settings" && <>
            <button className="back mono" onClick={() => setPanel("menu")}>‹ Settings</button>
            <div className="label px-3 pt-1">Theme</div>
            {THEMES.map(([t, l]) => (
              <button key={t} role="menuitemradio" aria-checked={app.theme === t} onClick={() => app.setTheme(t)}>
                <span className={`tick ${app.theme === t ? "on" : ""}`} aria-hidden />{l}
              </button>
            ))}
          </>}
        </div>
      )}
    </div>
  );
}
