"use strict";

const fs = require("node:fs");
const assert = require("node:assert/strict");
const rf = require("../float.js");

for (const invalid of [1.25, 42n, "", " ", ".", "1..2", "1_2", "0x1", "e10", "NaN9",
  "1e", "2e-1.1", "3e+2e1", "1".repeat(20001), "--3"]) {
  assert.throws(() => rf.encode(invalid));
}
assert.throws(() => rf.encode("1", "toString"));
assert.throws(() => rf.wire(1));
assert.throws(() => rf.decode(256n, "e5m2"));
assert.throws(() => rf.fromWire(new Uint8Array(2), "f32"));
assert.throws(() => rf.fromWire([0, 0], "f16"));
assert.equal(rf.decode(1n << 80n, "f80"), "NaN");
assert.equal(rf.decode(1n << 64n, "f80"), "NaN");
assert.equal(rf.decode(1n << 63n, "f80"), rf.decode(3n << 63n, "f80"));


assert.equal(rf.difference("0.1", rf.encode("0.1", "f128").bits, "f128"), "+4.81482e-36");
assert.equal(rf.difference("0.1", rf.encode("0.1", "d128").bits, "d128"), "0");
assert.equal(rf.difference("-0.1", rf.encode("-0.1").bits), "-5.55112e-18");
assert.equal(rf.difference("1e999999", rf.formats.f64.max), null);
assert.equal(rf.decode(0x31800078n, "d32"), "1.20");
assert.equal(rf.decode(0x7e000000n, "d32"), "sNaN");
assert.equal(rf.decode(0x77ffffffn, "d32"), "0E+90");

let count = 0;
for (const p of Object.values(rf.formats)) {
  for (const word of [1n, p.max, p.sign | 1n, rf.encode("-0", p.name).bits]) {
    assert.equal(rf.encode(rf.exact(word, p.name), p.name).bits, word);
  }
  if (p.width > 16) continue;
  for (let bits = 0n; bits < p.sign * 2n; bits++) {
    const decimal = rf.decode(bits, p.name);
    const expected = decimal === "NaN" ? p.nan : bits;
    assert.equal(rf.encode(decimal, p.name).bits, expected);
    assert.equal(rf.fromWire(rf.wire(bits, p.name), p.name), bits);
    count++;
  }
}
console.error("JavaScript decimal and byte round trips passed for " + count + " encodings");

const [cases, pairs] = JSON.parse(fs.readFileSync(0, "utf8"));
for (const [source, target, bits, m, word, flags] of pairs) {
  const out = rf.convert(BigInt(bits), source, target, m);
  assert.deepEqual(out, {bits: BigInt(word), flags}, [source, target, bits, m].join(" "));
}
const answers = cases.map(([name, text, mode, literal, le, status]) => {
  const {bits, flags} = rf.encode(text, name, mode);
  const bytes = rf.wire(bits, name);
  assert.equal(rf.literal(bits, name), literal, name + " " + text + " mode " + mode);
  assert.equal(Buffer.from(bytes).toString("hex"), le);
  assert.equal(rf.fromWire(bytes, name), bits);
  assert.equal(flags, status, name + " " + text + " mode " + mode);
  const out = rf.decode(bits, name);
  assert.equal(rf.encode(out, name).bits, bits);
  return out;
});
process.stdout.write(JSON.stringify(answers));
