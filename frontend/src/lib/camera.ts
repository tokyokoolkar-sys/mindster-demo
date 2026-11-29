// Camera move between screens. Every screen is a place in one sky: sign-in sits above the library and
// each course sits to the right of it. The old screen, the new screen and three depths of stars move
// with one easing at different rates, so a screen change reads as one shot rather than a cut.
//
// Elements opt in with data-cam="<depth>": 1 moves with the camera, >1 nearer (faster), <1 further.
// Untagged elements of the old screen go with the screen; the header is never tagged, it is the frame.
import { flushSync } from "react-dom";

/** Camera position in CSS px; the star field reads it every frame. */
export const camera = { x: 0, y: 0 };

/** The element the camera move replaces. Shell sets it with a callback ref. */
export const stage: { el: HTMLDivElement | null } = { el: null };

const D = 1150;
const EASE = "cubic-bezier(.7,0,.2,1)";
const reduced = () => typeof matchMedia !== "undefined" && matchMedia("(prefers-reduced-motion: reduce)").matches;

/**
 * Move the camera by one screen. `dir` is [1,0] right, [-1,0] left, [0,1] down, [0,-1] up.
 * `stage` is the element whose content is replaced; `change` performs the state change (run inside flushSync).
 */
export async function cameraMove(stage: HTMLElement | null, dir: [number, number], change: () => void) {
  if (!stage || reduced()) { change(); return; }
  const L = dir[0] ? innerWidth : innerHeight;
  const sg = dir[0] || dir[1];
  const tr = (k: number) => (dir[0] ? `translateX(${k * L * sg}px)` : `translateY(${k * L * sg}px)`);
  const go = (el: Element, from: number, to: number) =>
    el.animate([{ transform: tr(from) }, { transform: tr(to) }], { duration: D, easing: EASE, fill: "both" });

  // Freeze the old screen as a ghost on top of the stage, then render the new screen underneath.
  const r = stage.getBoundingClientRect();
  const ghost = stage.cloneNode(true) as HTMLElement;
  Object.assign(ghost.style, { position: "fixed", left: `${r.left}px`, top: `${r.top}px`, width: `${r.width}px`, height: `${r.height}px`, margin: "0", zIndex: "2", pointerEvents: "none" });
  ghost.setAttribute("aria-hidden", "true");
  document.body.appendChild(ghost);
  flushSync(change);

  const depth = (el: Element) => parseFloat((el as HTMLElement).dataset.cam ?? "1");
  const oldParts = [...ghost.querySelectorAll("[data-cam]")];
  if (!oldParts.length) go(ghost, 0, -1); else oldParts.forEach(el => go(el, 0, -depth(el)));
  const anims = [...stage.querySelectorAll("[data-cam]")].map(el => go(el, depth(el), 0));

  const x0 = camera.x, y0 = camera.y, t0 = performance.now();
  await new Promise<void>(done => {
    const f = (now: number) => {
      const k = Math.min(1, (now - t0) / D), e = k < 0.5 ? 4 * k * k * k : 1 - (-2 * k + 2) ** 3 / 2;
      camera.x = x0 + dir[0] * L * e; camera.y = y0 + dir[1] * L * e;
      if (k < 1) requestAnimationFrame(f); else done();
    };
    requestAnimationFrame(f);
  });
  ghost.remove();
  anims.forEach(a => a.cancel());
}
