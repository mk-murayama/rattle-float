"use strict";

// The browser replays LiteSVM output. Only the SVG positions use Number.
function createOrbit(el, label, displayBits, legend) {
  function svg(parent, tag, attrs) {
    const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
    el(parent).appendChild(node);
    return node;
  }

  const tail = Array.from({length: 26}, (_, i) =>
    svg("tail", "line", {opacity: (1 - i / 26) ** 1.5})
  );
  const start = {sx: 620, sy: 192}; // projected (1, 0)
  const cache = new Map();
  let index = 29, frames, format, contact;
  let playing = false, started = false, request, last;

  function decodeTrace(name) {
    if (!cache.has(name)) {
      function decode(hex) {
        const bits = BigInt("0x" + hex);
        const {n, d, negative} = RattleFloat.unpack(bits, name);
        // The stored coordinates are near unity. Even for f128 their
        // numerators and denominators fit within the binary64 exponent range.
        const pixel = Number(negative ? -n : n) / Number(d);
        return {bits, hex, pixel, value: RattleFloat.decode(bits, name)};
      }
      const result = traces[name].frames.map(([px, py, hit, cu]) => {
        const x = decode(px), y = decode(py);
        return {x, y, hit, cu, sx: 360 + x.pixel * 260, sy: 192 - y.pixel * 260};
      });
      cache.set(name, result);
    }
    return cache.get(name);
  }

  function path(points) {
    // Low precision traces can drift or stall. Never close the path artificially.
    return "M" + [start, ...points].map(p => [p.sx, p.sy]).join("L");
  }

  function setPrecision(name) {
    format = RattleFloat.formats[name];
    frames = decodeTrace(name);
    el("precision").value = name;
    el("track").setAttribute("d", path(frames));
    el("guide").hidden = format.width > 16;
    el("baseline").setAttribute("d", format.width > 16 ? "" : path(decodeTrace("f64")));
    el("marks").replaceChildren();
    for (let i = 9; i < frames.length; i += 10) {
      svg("marks", "circle", {cx: frames[i].sx, cy: frames[i].sy, r: 2.6});
    }
    el("drift").textContent = traces[name].drift;
    contact = frames.findIndex(p => p.hit);
    el("hit-count").textContent = frames.filter(p => p.hit).length + " / " + frames.length;
    el("jump").disabled = contact === -1;
    translate();
  }

  function draw(frame) {
    const count = frames.length;
    index = (frame + count) % count;
    const p = frames[index];
    el("point").setAttribute("transform", "translate(" + p.sx + " " + p.sy + ")");
    tail.forEach((line, i) => {
      const a = frames[index - i];
      line.setAttribute("visibility", a ? "visible" : "hidden");
      if (!a) return;
      const b = frames[index - i - 1] || start;
      line.setAttribute("x1", a.sx);
      line.setAttribute("y1", a.sy);
      line.setAttribute("x2", b.sx);
      line.setAttribute("y2", b.sy);
    });
    for (const axis of ["x", "y"]) {
      el(axis).textContent = p[axis].value;
      el(axis + "hex").textContent = "0x" + p[axis].hex;
      displayBits(el(axis + "bits"), format, p[axis].bits);
    }
    el("cost").textContent = p.cu.toLocaleString("en-US") + " CU";
    el("seek").value = index + 1;
    el("frame").textContent = String(index + 1).padStart(3, "0");
    el("hit").textContent = p.hit ? label("衝突", "Contact") : label("円の外", "Outside");
    el("orbit-panel").classList.toggle("contact", !!p.hit);
  }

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
    if (on && !document.hidden && !el("orbit-panel").hidden) {
      last = performance.now();
      request = requestAnimationFrame(tick);
    }
  }

  function seek(frame) {
    play(false);
    draw(frame);
  }

  function translate() {
    legend("orbit-panel", format);
    el("seek").setAttribute("aria-label", label("フレーム", "Frame"));
    el("speed").setAttribute("aria-label", label("再生速度", "Playback speed"));
    el("precision").setAttribute("aria-label", label("形式", "Format"));
    el("prev").setAttribute("aria-label", label("前のフレーム", "Previous frame"));
    el("next").setAttribute("aria-label", label("次のフレーム", "Next frame"));
    el("jump-label").textContent = contact >= 0
      ? label("最初の衝突へ移動", "Jump to first contact")
      : label("この精度では衝突なし", "No contact at this precision");
    draw(index);
    play(playing);
  }

  function refresh() {
    if (!started && !el("orbit-panel").hidden) {
      started = true;
      playing = !matchMedia("(prefers-reduced-motion: reduce)").matches;
    }
    translate();
  }

  for (const name of Object.keys(RattleFloat.formats)) el("precision").add(new Option(name, name));
  el("precision").onchange = event => setPrecision(event.target.value);
  el("play").onclick = () => play(!playing);
  el("prev").onclick = () => seek(index - 1);
  el("next").onclick = () => seek(index + 1);
  el("seek").oninput = event => seek(Number(event.target.value) - 1);
  el("jump").onclick = () => seek(contact);
  document.addEventListener("visibilitychange", () => play(playing));
  setPrecision("f64");
  return refresh;
}
