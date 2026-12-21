"use strict";

(() => {
  const el = id => document.getElementById(id);
  const rf = RattleFloat;
  let english = !navigator.language.startsWith("ja");
  const label = (ja, en) => english ? en : ja;
  const rows = new Map();
  const copies = document.querySelectorAll("[data-copy]");
  let selected = "f128";

  function displayBits(node, format, bits) {
    const bid = format.radix === 10;
    const large = bid && bits !== null && (bits & format.steering) === format.steering;
    const exponent = format.exponent + (large ? 2 : 0);
    if (node.dataset.format !== format.name || node.dataset.exponent !== String(exponent)) {
      node.dataset.exponent = String(exponent);
      node.dataset.format = format.name;
      node.replaceChildren();
      for (let i = 0; i < format.width; i++) {
        const digit = document.createElement("span");
        digit.className = i === 0 ? "sign" : i <= exponent ? "exp"
          : format.explicit && i === format.exponent + 1 ? "integer" : "frac";
        node.appendChild(digit);
      }
    }
    const digits = bits === null ? "·".repeat(format.width)
      : bits.toString(2).padStart(format.width, "0");
    for (let i = 0; i < digits.length; i++) {
      const cell = node.children[i];
      if (cell.textContent !== digits[i]) cell.textContent = digits[i];
    }
  }

  function legend(panel, p) {
    const root = el(panel);
    const bid = p.radix === 10;
    root.dataset.format = p.name;
    root.querySelector(".explicit").hidden = !p.explicit;
    root.querySelector(".exp-key").textContent = bid ? label("指数・制御", "Exponent / steering") : label("指数部", "Exponent");
    root.querySelector(".frac-key").textContent = bid ? label("係数", "Coefficient") : label("仮数の小数部", "Fraction");
  }

  const refreshOrbit = createOrbit(el, label, displayBits, legend);

  function status(flags, kind) {
    if (flags & 16) return label("無効", "Invalid");
    if (flags & 4) return label("範囲超過", "Overflow");
    if (flags & 2) return label("過小", "Tiny");
    if (flags & 1) return label("丸め", "Rounded");
    if (kind === "nan" || kind === "inf") return label("特殊値", "Special");
    return label("正確", "Exact");
  }

  function describe(flags, kind) {
    if (flags & 16) return label("入力が無効なため、NaN を返しました。", "Invalid input for this format. The result is NaN.");
    if (flags & 4) return label("丸めた結果がこの形式の有限範囲を超えます。", "The rounded result exceeds this format’s finite range.");
    if (flags & 2) return label("非常に小さい値の丸めで精度を失いました。", "A tiny value lost precision when rounded.");
    if (flags & 1) return label("この形式で入力値を正確に表現できないため、丸めました。", "This format cannot represent the input exactly. The stored value is rounded.");
    if (kind === "nan" || kind === "inf") return label("特殊値を格納しました。", "The input is a special value.");
    return label("入力値を正確に表現できます。", "This format represents the input exactly.");
  }

  function inspect(text, result) {
    const p = rf.formats[selected];
    const bits = result?.bits ?? null;
    el("chosen").textContent = selected;
    legend("lab-panel", p);
    el("format-label").textContent = p.radix === 10 ? "decimal" + p.width + " · BID"
      : ({f80: "x87 extended", bf16: "bfloat16", e4m3fn: "FP8 E4M3FN", e5m2: "FP8 E5M2"})[selected] || "binary" + p.width;
    displayBits(el("lab-bits"), p, bits);
    for (const button of copies) button.disabled = !result;
    if (!result) {
      for (const id of ["literal", "wire", "exact", "kind", "status", "difference", "reason"]) {
        el(id).textContent = "—";
      }
      return;
    }
    const kinds = {normal: label("正規数", "Normal"), zero: label("ゼロ", "Zero"),
      subnormal: label("非正規数", "Subnormal"), inf: label("無限大", "Infinity"), nan: "NaN"};
    const {flags, kind} = result;
    el("kind").textContent = kinds[kind];
    el("literal").textContent = rf.literal(bits, selected);
    el("exact").textContent = rf.exact(bits, selected);
    const bytes = Array.from(rf.wire(bits, selected), b => b.toString(16).padStart(2, "0"));
    el("wire").textContent = bytes.slice(0, 8).join(" ") + (bytes.length > 8 ? "\n" + bytes.slice(8).join(" ") : "");
    el("difference").textContent = rf.difference(text, bits, selected) ?? "—";
    const names = ["INEXACT", "UNDERFLOW", "OVERFLOW", "DIV_BY_ZERO", "INVALID"];
    const raised = names.filter((_, i) => flags & (1 << i));
    el("status").textContent = raised.length ? raised.reverse().join(" | ") : label("なし", "None");
    el("reason").textContent = describe(flags, kind);
  }

  function update() {
    const text = el("decimal").value.replaceAll("−", "-");
    const mode = Number(el("rounding").value);
    let valid = true;
    for (const [name, row] of rows) {
      const p = rf.formats[name];
      row.button.children[1].textContent = p.radix === 10 ? p.digits + label(" 桁", " digits") : p.fraction + 1 + " bit";
      let result;
      if (valid) {
        try {
          result = rf.encode(text, name, mode);
        } catch (error) {
          if (!(error instanceof SyntaxError || error instanceof RangeError)) throw error;
          valid = false;
        }
      }
      if (result) result.kind = rf.unpack(result.bits, name).kind;
      row.button.setAttribute("aria-pressed", name === selected);
      row.value.textContent = valid ? rf.decode(result.bits, name) : "—";
      row.state.textContent = valid ? status(result.flags, result.kind) : "—";
      row.state.className = !valid ? "" : result.flags > 1 ? "warning" : result.flags ? "rounded" : "exact";
      if (name === selected) inspect(text, result);
    }
    el("decimal").setAttribute("aria-invalid", !valid);
    el("error").hidden = valid;
    for (const button of document.querySelectorAll(".examples button")) {
      button.classList.toggle("active", button.dataset.sample === text);
    }
  }

  const order = ["f128", "d128", "f80", "f64", "d64", "f32", "d32", "f16", "bf16", "e4m3fn", "e5m2"];
  for (const name of order) {
    const format = rf.formats[name];
    const button = document.createElement("button");
    button.className = "row";
    button.dataset.name = format.name;
    for (const caption of [format.name, "", "", ""]) {
      const node = document.createElement("span");
      node.textContent = caption;
      button.appendChild(node);
    }
    rows.set(format.name, {button, value: button.children[2], state: button.children[3]});
    button.onclick = () => {
      selected = format.name;
      update();
    };
    el("rows").appendChild(button);
  }

  function route() {
    const orbit = location.hash === "#orbit";
    for (const view of ["lab", "orbit"]) {
      const current = (view === "orbit") === orbit;
      el(view + "-panel").hidden = !current;
      if (current) el(view + "-link").setAttribute("aria-current", "page");
      else el(view + "-link").removeAttribute("aria-current");
    }
    document.title = "Rattle Float · " + el(orbit ? "orbit-link" : "lab-link").textContent.trim();
    refreshOrbit();
  }

  function language() {
    document.documentElement.lang = english ? "en" : "ja";
    for (const node of document.querySelectorAll("[data-en]")) {
      node.dataset.ja ??= node.textContent;
      node.textContent = label(node.dataset.ja, node.dataset.en);
    }
    el("lang").textContent = label("English", "日本語");
    for (const button of copies) {
      button.setAttribute("aria-label", button.dataset.copy === "literal"
        ? label("Rattle の定数をコピー", "Copy Rattle literal")
        : button.dataset.copy === "wire" ? label("バイト列をコピー", "Copy bytes")
          : label("十進表記をコピー", "Copy decimal expansion"));
    }
    update();
    route();
  }

  function fallbackCopy(text, button) {
    const field = document.createElement("textarea");
    field.value = text;
    field.className = "sr-only";
    document.body.appendChild(field);
    field.select();
    const copied = document.execCommand("copy");
    field.remove();
    button.focus({preventScroll: true});
    return copied;
  }

  for (const button of copies) {
    let reset;
    button.onclick = async () => {
      const text = el(button.dataset.copy).textContent.replace("\n", " ");
      let ok = false;
      try {
        await navigator.clipboard.writeText(text);
        ok = true;
      } catch {
        ok = fallbackCopy(text, button);
      }
      const reply = ok ? label("コピー済み", "Copied") : label("手動で選択", "Select text");
      el("message").textContent = reply;
      const caption = button.querySelector("span");
      caption.textContent = reply;
      clearTimeout(reset);
      reset = setTimeout(() => {
        caption.textContent = label("コピー", "Copy");
        el("message").textContent = "";
      }, 1500);
    };
  }

  for (const button of document.querySelectorAll(".examples button")) {
    const n = Number(button.dataset.step);
    if (n) button.dataset.sample = "1." + (5n ** BigInt(n)).toString().padStart(n, "0");
    button.onclick = () => {
      el("decimal").value = button.dataset.sample;
      el("decimal").scrollLeft = 0;
      update();
    };
  }
  el("decimal").oninput = update;
  el("rounding").onchange = update;
  el("lang").onclick = () => {
    english = !english;
    language();
  };
  addEventListener("hashchange", route);
  language();
})();
