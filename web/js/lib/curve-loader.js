/**
 * A small animated curve that says "something is still running" - used next to the file counts in Settings -> Files while files are being saved.
 *
 * The shape is the "Original Thinking" loader from https://paidax01.github.io/math-curve-loaders/
 * (a seven-petal rose-like curve with a comet trail that slowly breathes and turns).
 * Its author publishes the set for free use without attribution; the credit is kept here anyway, for whoever reads this file.
 * The maths below is that loader's, trimmed for a 32px mark: fewer particles and path points, because nobody can see 64 dots on a 32px icon.
 *
 * How it works:
 *   curveLoaderMarkup() returns an empty <svg data-curve-loader>; startCurveLoaders(root) finds those under `root` and animates them.
 *   Pages that redraw their HTML (Settings does, as a whole) just call startCurveLoaders() again after each draw.
 *   ONE requestAnimationFrame loop drives all of them and stops by itself when none is on the page any more.
 *   The animation clock is the page's own clock (performance.now), not "time since this element was created",
 *   so a loader that is redrawn mid-turn carries on from where it was instead of jumping back to the start.
 *
 * Accessibility: the <svg> is a labelled image (role="img"); with "reduce motion" on, one still frame is drawn and nothing moves.
 * Nothing here touches the network or the page's data.
 */

const SVG_NS = "http://www.w3.org/2000/svg";

// The curve's own numbers (viewBox 0..100).
// Same as the original loader except where noted.
const BASE_RADIUS = 7;
const DETAIL_AMPLITUDE = 3;
const PETALS = 7;
const CURVE_SCALE = 3.9;
const TRAIL_SPAN = 0.38;
const LOOP_MS = 4600; // one lap of the comet
const ROTATION_MS = 28000; // the whole picture turns once
const PULSE_MS = 4200; // the petals breathe in and out
const STROKE_WIDTH = 5.5;
// Trimmed for the small size (the original uses 64 and 480).
const PARTICLES = 32;
const PATH_STEPS = 160;

/** A point of the curve.
 *  `progress` 0..1 is the position along it, `detail` (about 0.5..1) how pronounced the petals are. */
function curvePoint(progress, detail) {
  const t = progress * Math.PI * 2;
  const x =
    BASE_RADIUS * Math.cos(t) -
    DETAIL_AMPLITUDE * detail * Math.cos(PETALS * t);
  const y =
    BASE_RADIUS * Math.sin(t) -
    DETAIL_AMPLITUDE * detail * Math.sin(PETALS * t);
  return { x: 50 + x * CURVE_SCALE, y: 50 + y * CURVE_SCALE };
}

/** The breathing: `detail` moves smoothly between 0.52 and 1 once per PULSE_MS. */
function detailAt(time) {
  const angle = ((time % PULSE_MS) / PULSE_MS) * Math.PI * 2;
  return 0.52 + ((Math.sin(angle + 0.55) + 1) / 2) * 0.48;
}

function pathData(detail) {
  let d = "";
  for (let i = 0; i <= PATH_STEPS; i += 1) {
    const p = curvePoint(i / PATH_STEPS, detail);
    d += `${i === 0 ? "M" : "L"}${p.x.toFixed(1)} ${p.y.toFixed(1)}`;
  }
  return d;
}

/** @typedef {{svg: SVGElement, group: SVGGElement, path: SVGPathElement, dots: SVGCircleElement[]}} Loader */

/** Fill an empty <svg> with the curve and its comet. @param {SVGElement} svg @returns {Loader} */
function build(svg) {
  const group = document.createElementNS(SVG_NS, "g");
  const path = document.createElementNS(SVG_NS, "path");
  path.setAttribute("stroke", "currentColor");
  path.setAttribute("stroke-width", String(STROKE_WIDTH));
  path.setAttribute("stroke-linecap", "round");
  path.setAttribute("stroke-linejoin", "round");
  path.setAttribute("fill", "none");
  path.setAttribute("opacity", "0.1");
  group.appendChild(path);
  const dots = [];
  for (let i = 0; i < PARTICLES; i += 1) {
    const dot = document.createElementNS(SVG_NS, "circle");
    dot.setAttribute("fill", "currentColor");
    group.appendChild(dot);
    dots.push(dot);
  }
  svg.appendChild(group);
  svg.dataset.curveReady = "1";
  return { svg, group, path, dots };
}

/** Draw the frame for time `time` (ms). */
function draw(loader, time) {
  const detail = detailAt(time);
  const lap = (time % LOOP_MS) / LOOP_MS;
  loader.group.setAttribute(
    "transform",
    `rotate(${(-((time % ROTATION_MS) / ROTATION_MS) * 360).toFixed(1)} 50 50)`,
  );
  loader.path.setAttribute("d", pathData(detail));
  loader.dots.forEach((dot, i) => {
    const tail = i / (PARTICLES - 1);
    const p = curvePoint((((lap - tail * TRAIL_SPAN) % 1) + 1) % 1, detail);
    const fade = Math.pow(1 - tail, 0.56);
    dot.setAttribute("cx", p.x.toFixed(1));
    dot.setAttribute("cy", p.y.toFixed(1));
    dot.setAttribute("r", (0.9 + fade * 2.7).toFixed(2));
    dot.setAttribute("opacity", (0.04 + fade * 0.96).toFixed(3));
  });
}

/** @type {Set<Loader>} */
const running = new Set();
let frame = 0;

function tick(now) {
  for (const loader of running) {
    // The page redrew its HTML and this element went with it: forget it.
    if (!loader.svg.isConnected) running.delete(loader);
    else draw(loader, now);
  }
  frame = running.size ? requestAnimationFrame(tick) : 0;
}

function prefersReducedMotion() {
  return !!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
}

/**
 * The markup of one loader.
 * `label` is what a screen reader says (already translated by the caller).
 * @param {string} label
 */
function curveLoaderMarkup(label) {
  const safe = String(label)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
  return `<svg class="curve-loader" viewBox="0 0 100 100" role="img" aria-label="${safe}" data-curve-loader></svg>`;
}

/**
 * Start animating every curve loader under `root` that is not animated yet.
 * @param {ParentNode} [root]
 */
function startCurveLoaders(root = document) {
  const reduce = prefersReducedMotion();
  root
    .querySelectorAll("svg[data-curve-loader]:not([data-curve-ready])")
    .forEach((svg) => {
      const loader = build(/** @type {SVGElement} */ (svg));
      if (reduce) {
        draw(loader, LOOP_MS * 0.7); // one still frame, trail and all
        return;
      }
      draw(loader, performance.now());
      running.add(loader);
    });
  if (running.size && !frame) frame = requestAnimationFrame(tick);
}

export { curveLoaderMarkup, startCurveLoaders, curvePoint, detailAt };
