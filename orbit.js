"use strict";

// The frame log contains raw bits. The browser only decodes and draws them.
const el = id => document.getElementById(id);
const view = new DataView(new ArrayBuffer(8));

function decode(hex) {
  if (hex.length === 8) {
    view.setUint32(0, parseInt(hex, 16));
    return view.getFloat32(0);
  }
  view.setBigUint64(0, BigInt("0x" + hex));
  return view.getFloat64(0);
}

function svg(parent, tag, attrs) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
  el(parent).appendChild(node);
  return node;
}

const tail = Array.from({length: 26}, (_, i) =>
  svg("tail", "line", {opacity: (1 - i / 26) ** 1.5})
);
let frames, index = 29, width, playing = false;
let english = false;
const label = (ja, en) => english ? en : ja;

function setPrecision(bits) {
  width = bits;
  el("f32").setAttribute("aria-pressed", bits === 32);
  el("f64").setAttribute("aria-pressed", bits === 64);
  frames = traces[bits].map(([x, y, hit, cu]) => ({
    x, y, hit, cu, sx: 360 + decode(x) * 260, sy: 192 - decode(y) * 260
  }));
  el("track").setAttribute("d", "M" + frames.map(p => [p.sx, p.sy]).join("L") + "Z");
  el("marks").replaceChildren();
  for (let i = 9; i < frames.length; i += 10) {
    svg("marks", "circle", {cx: frames[i].sx, cy: frames[i].sy, r: 2.6});
  }
  for (const axis of ["x", "y"]) {
    const row = el(axis + "bits");
    const exponent = bits === 32 ? 8 : 11;
    row.replaceChildren();
    for (let i = 0; i < bits; i++) {
      const digit = document.createElement("span");
      digit.className = i === 0 ? "sign" : i <= exponent ? "exp" : "frac";
      row.appendChild(digit);
    }
  }
  draw(index);
}

function showAxis(axis, hex) {
  const value = decode(hex);
  el(axis).textContent = value.toPrecision(width === 64 ? 17 : 9);
  el(axis + "hex").textContent = "0x" + hex;
  const digits = BigInt("0x" + hex).toString(2).padStart(width, "0");
  const cells = el(axis + "bits").children;
  for (let i = 0; i < digits.length; i++) {
    if (cells[i].textContent !== digits[i]) cells[i].textContent = digits[i];
  }
}

function draw(frame) {
  const count = frames.length;
  index = (frame + count) % count;
  const p = frames[index];
  el("point").setAttribute("transform", "translate(" + p.sx + " " + p.sy + ")");
  tail.forEach((line, i) => {
    const a = frames[(index - i + count) % count];
    const b = frames[(index - i - 1 + count) % count];
    line.setAttribute("x1", a.sx);
    line.setAttribute("y1", a.sy);
    line.setAttribute("x2", b.sx);
    line.setAttribute("y2", b.sy);
  });
  showAxis("x", p.x);
  showAxis("y", p.y);
  el("cost").textContent = p.cu.toLocaleString("en-US") + " CU";
  el("seek").value = index + 1;
  el("frame").textContent = String(index + 1).padStart(3, "0");
  el("hit").textContent = p.hit ? label("衝突", "Contact") : label("円の外", "Outside");
  document.body.classList.toggle("contact", !!p.hit);
}

let request, last;
function tick(now) {
  const ms = 1000 / (30 * Number(el("speed").value));
  const steps = Math.floor((now - last) / ms);
  if (steps > 0) {
    draw(index + steps);
    last += steps * ms;
  }
  request = requestAnimationFrame(tick);
}

function play(on) {
  playing = on;
  cancelAnimationFrame(request);
  el("play").setAttribute("aria-label", on ? label("一時停止", "Pause") : label("再生", "Play"));
  el("play").querySelector("path").setAttribute("d",
    on ? "M5 4h5v16H5zM14 4h5v16h-5z" : "M7 4v16l13-8z");
  if (on) {
    last = performance.now();
    request = requestAnimationFrame(tick);
  }
}

function seek(frame) {
  play(false);
  draw(frame);
}

function language(en) {
  english = en;
  document.documentElement.lang = en ? "en" : "ja";
  for (const node of document.querySelectorAll("[data-en]")) {
    node.dataset.ja ??= node.textContent;
    node.textContent = label(node.dataset.ja, node.dataset.en);
  }
  el("lang").textContent = label("English", "日本語");
  el("seek").setAttribute("aria-label", label("フレーム", "Frame"));
  el("speed").setAttribute("aria-label", label("再生速度", "Playback speed"));
  el("prev").setAttribute("aria-label", label("前のフレーム", "Previous frame"));
  el("next").setAttribute("aria-label", label("次のフレーム", "Next frame"));
  draw(index);
  play(playing);
}

el("f32").onclick = () => setPrecision(32);
el("f64").onclick = () => setPrecision(64);
el("lang").onclick = () => language(!english);
el("play").onclick = () => play(!playing);
el("prev").onclick = () => seek(index - 1);
el("next").onclick = () => seek(index + 1);
el("seek").oninput = event => seek(Number(event.target.value) - 1);
el("jump").onclick = () => seek(frames.findIndex(p => p.hit));
document.addEventListener("visibilitychange", () => {
  if (playing) play(true);
});
setPrecision(64);
language(!navigator.language.startsWith("ja"));
play(!matchMedia("(prefers-reduced-motion: reduce)").matches);
