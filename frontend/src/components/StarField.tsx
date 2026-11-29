"use client";
// Resting background: pixel stars and nebula, drawn in the theme's line colour on its background.
// The nebula is a random one-device-pixel dither, dense where a slow fbm cloud is dense; a sparse layer of single
// device pixels twinkles; a few four-point stars sit on top. Three depths move at different rates with the camera.
// A quiet zone dims the stars behind the current screen's main text.
import { useEffect, useRef } from "react";
import { camera } from "@/lib/camera";

const VS = `attribute vec2 p; void main(){ gl_Position = vec4(p, 0., 1.); }`;
const FS = `precision highp float;
uniform vec2 uRes, uPan, uCam; uniform float uT, uDpr, uQs, uInk; uniform vec3 uPaper, uLine; uniform vec4 uQuiet;
float h21(vec2 p){ p = fract(p * vec2(123.34, 456.21)); p += dot(p, p + 45.32); return fract(p.x * p.y); }
// Per-pixel hash (Dave Hoskins' hash12): no visible pattern on whole-pixel coordinates, where h21 forms streaks.
float hp(vec2 p){ vec3 q = fract(vec3(p.xyx) * .1031); q += dot(q, q.yzx + 33.33); return fract((q.x + q.y) * q.z); }
float vn(vec2 p){ vec2 i = floor(p), f = fract(p); f = f*f*(3.-2.*f);
  return mix(mix(h21(i), h21(i+vec2(1,0)), f.x), mix(h21(i+vec2(0,1)), h21(i+vec2(1,1)), f.x), f.y); }
float fbm(vec2 p){ float a = .5, s = 0.; for (int i = 0; i < 4; i++){ s += a * vn(p); p *= 2.03; a *= .5; } return s; }
float star(vec2 d, float r){ vec2 a = abs(d);
  return exp(-dot(d,d)/(r*r*.02)) + .55*(exp(-a.y/(r*.012)) * exp(-a.x/r) + exp(-a.x/(r*.012)) * exp(-a.y/r)); }
void main(){
  vec2 uv = vec2(gl_FragCoord.x, uRes.y - gl_FragCoord.y) / uRes;
  float asp = uRes.x / uRes.y;
  vec2 pan = vec2(uPan.x, -uPan.y) * uDpr + uCam * vec2(-1., 1.) * 6. * uDpr;
  // Nebula as a random dither: each device pixel lights with a chance that rises with the cloud's density, so
  // there is no grid for the eye to find. The cloud is sampled in CSS pixels, so its shapes keep their size.
  vec2 px = floor(gl_FragCoord.xy + pan * .6);
  float cloud = smoothstep(.42, .8, fbm(px / uDpr * .01125 + vec2(uT * .01, 0.)));
  float lit = step(hp(px), .003 + .8 * cloud * cloud);
  float sky = lit * (.6 + .4 * hp(px + 517.)) * (.65 + .35 * cloud);
  // Twinkle: one device pixel per cell.
  vec2 gc = floor(gl_FragCoord.xy + pan);
  sky += step(.9985 - .004 * cloud, hp(gc + 1777.)) * (.5 + .5 * sin(uT * 3. + hp(gc + 91.) * 30.)) * .8;
  for (int i = 0; i < 9; i++){ float fi = float(i);
    vec2 sp = vec2(h21(vec2(fi, 1.3)), h21(vec2(fi, 7.1))) * vec2(asp, 1.);
    sp.x = mod(sp.x - uPan.x * 1.4 * uDpr / uRes.y + .3, asp + .6) - .3;
    sp.y = mod(sp.y - uPan.y * 1.4 * uDpr / uRes.y + .3, 1.6) - .3;
    sky += .97 * star(uv * vec2(asp, 1.) - sp, .03 + .05 * h21(vec2(fi, 3.))) * (.7 + .3 * sin(uT * (1. + fi * .37) + fi * 2.)); }
  float light = clamp(sky, 0., 1.) * uInk;
  vec2 qz = (uv - uQuiet.xy) / uQuiet.zw;
  light *= 1. - uQs * (1. - smoothstep(.75, 1.15, length(qz)));
  gl_FragColor = vec4(mix(uPaper, uLine, light), 1.);
}`;

/** Quiet zone: [centre x, centre y, half width, half height] in screen fractions, or null for none. */
export type Quiet = [number, number, number, number] | null;

/** ink: how strong the stars draw on this screen, 0-1. Quieter where there is more to read. */
export function StarField({ quiet, ink }: { quiet: Quiet; ink: number }) {
  const ref = useRef<HTMLCanvasElement>(null);
  const quietRef = useRef(quiet);
  const inkRef = useRef(ink);
  useEffect(() => { quietRef.current = quiet; inkRef.current = ink; }, [quiet, ink]);

  useEffect(() => {
    const cv = ref.current!;
    const gl = cv.getContext("webgl", { antialias: false });
    if (!gl) return;
    const sh = (t: number, src: string) => { const s = gl.createShader(t)!; gl.shaderSource(s, src); gl.compileShader(s);
      if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) console.error(gl.getShaderInfoLog(s)); return s; };
    const pr = gl.createProgram()!;
    gl.attachShader(pr, sh(gl.VERTEX_SHADER, VS)); gl.attachShader(pr, sh(gl.FRAGMENT_SHADER, FS)); gl.linkProgram(pr); gl.useProgram(pr);
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer()); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
    const loc = gl.getAttribLocation(pr, "p"); gl.enableVertexAttribArray(loc); gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0);
    const U = (n: string) => gl.getUniformLocation(pr, n);
    const hex = (h: string) => [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16) / 255);
    const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
    let dpr = 1, raf = 0, qs = 0, ink = inkRef.current;
    const ptr = { x: 0, y: 0, tx: 0, ty: 0 };
    const resize = () => { dpr = devicePixelRatio || 1; cv.width = Math.round(cv.clientWidth * dpr) || 1; cv.height = Math.round(cv.clientHeight * dpr) || 1; gl.viewport(0, 0, cv.width, cv.height); };
    const move = (e: PointerEvent) => { ptr.tx = e.clientX / innerWidth * 2 - 1; ptr.ty = e.clientY / innerHeight * 2 - 1; };
    addEventListener("resize", resize); addEventListener("pointermove", move); resize();
    const t0 = performance.now();
    const frame = (now: number) => {
      raf = requestAnimationFrame(frame);
      ptr.x += (ptr.tx - ptr.x) * .06; ptr.y += (ptr.ty - ptr.y) * .06;
      const cs = getComputedStyle(document.documentElement), q = quietRef.current;
      qs += ((q ? .92 : 0) - qs) * .08;
      ink += (inkRef.current - ink) * .06;
      gl.uniform2f(U("uRes"), cv.width, cv.height); gl.uniform1f(U("uDpr"), dpr);
      gl.uniform1f(U("uT"), reduced ? 0 : (now - t0) / 1000);
      gl.uniform2f(U("uPan"), camera.x, camera.y); gl.uniform2f(U("uCam"), reduced ? 0 : ptr.x, reduced ? 0 : ptr.y);
      gl.uniform3fv(U("uPaper"), hex(cs.getPropertyValue("--bg").trim())); gl.uniform3fv(U("uLine"), hex(cs.getPropertyValue("--f2").trim()));
      gl.uniform4f(U("uQuiet"), ...(q ?? [.5, .5, .1, .1])); gl.uniform1f(U("uQs"), qs); gl.uniform1f(U("uInk"), ink);
      gl.drawArrays(gl.TRIANGLES, 0, 3);
    };
    raf = requestAnimationFrame(frame);
    return () => { cancelAnimationFrame(raf); removeEventListener("resize", resize); removeEventListener("pointermove", move); };
  }, []);

  return <canvas ref={ref} aria-hidden className="fixed -left-[3vw] -top-[3vh] z-0 h-[106vh] w-[106vw]" />;
}
