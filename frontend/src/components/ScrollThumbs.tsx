"use client";
// The app's scrollbar. Native scrollbars are hidden in CSS; this draws a thin thumb on the right edge of
// whatever element is scrolling, and fades it out shortly after scrolling stops. Nothing shows at rest.
import { useEffect } from "react";

const HIDE_AFTER_MS = 700;
const MIN_THUMB = 24;

export function ScrollThumbs() {
  useEffect(() => {
    const thumbs = new Map<Element, { el: HTMLDivElement; timer: number }>();

    const onScroll = (e: Event) => {
      const box = e.target === document ? document.scrollingElement : e.target as Element;
      if (!(box instanceof HTMLElement) || box.scrollHeight <= box.clientHeight) return;
      let t = thumbs.get(box);
      if (!t) {
        const el = document.createElement("div");
        el.className = "sthumb";
        el.setAttribute("aria-hidden", "true");
        document.body.appendChild(el);
        t = { el, timer: 0 };
        thumbs.set(box, t);
      }
      const r = box.getBoundingClientRect();
      const h = Math.max(MIN_THUMB, r.height * box.clientHeight / box.scrollHeight);
      const y = r.top + (r.height - h) * box.scrollTop / (box.scrollHeight - box.clientHeight);
      Object.assign(t.el.style, { left: `${r.right - 7}px`, top: `${y}px`, height: `${h}px` });
      t.el.classList.add("on");
      window.clearTimeout(t.timer);
      const done = t;
      t.timer = window.setTimeout(() => {
        done.el.classList.remove("on");
        // Drop thumbs of elements that have left the page (a closed tab, another view).
        if (!box.isConnected) { done.el.remove(); thumbs.delete(box); }
      }, HIDE_AFTER_MS);
    };

    document.addEventListener("scroll", onScroll, { capture: true, passive: true });
    return () => {
      document.removeEventListener("scroll", onScroll, { capture: true });
      thumbs.forEach(t => { window.clearTimeout(t.timer); t.el.remove(); });
    };
  }, []);
  return null;
}
