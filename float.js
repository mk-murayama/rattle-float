// Standalone decimal and wire helpers. Decimal input stays a string until
// parsed into a ratio of BigInts. No conversion through a native float.
"use strict";
const RattleFloat = (() => {
  const formats = Object.create(null);
  function define(name, width, exponent, fraction, digits) {
    const bias = 2 ** (exponent - 1) - 1;
    const sign = 1n << BigInt(width - 1);
    const unit = 1n << BigInt(fraction);
    const explicit = name === "f80";
    const finiteOnly = name === "e4m3fn";
    const infinity = finiteOnly ? null : sign - unit;
    const max = finiteOnly ? 126n : infinity - 1n - (explicit ? unit : 0n);
    const nan = finiteOnly ? 127n : infinity + unit / 2n;
    formats[name] = Object.freeze({
      name, width, exponent, fraction, digits, sign, unit, bias, explicit, radix: 2,
      finiteOnly, infinity, max, nan, storage: explicit ? 128 : width
    });
  }
  define("f128", 128, 15, 112, 36);
  define("f80", 80, 15, 63, 21);
  define("f64", 64, 11, 52, 17);
  define("f32", 32, 8, 23, 9);
  define("f16", 16, 5, 10, 5);
  define("bf16", 16, 8, 7, 4);
  define("e4m3fn", 8, 4, 3, 3);
  define("e5m2", 8, 5, 2, 2);

  function defineDecimal(name, width, digits, top, k) {
    const sign = 1n << BigInt(width - 1);
    const bias = top + digits - 2;
    const p = {
      name, width, digits, bias, storage: width, sign, radix: 10, exponent: width - 1 - k,
      coefficientBits: k, low: -bias, high: top - digits + 1, limit: 10n ** BigInt(digits),
      infinity: sign - (sign >> 4n), nan: sign - (sign >> 5n), steering: sign - (sign >> 2n)
    };
    p.max = packBID(p, p.limit - 1n, p.high);
    formats[name] = Object.freeze(p);
  }
  defineDecimal("d128", 128, 34, 6144, 113);
  defineDecimal("d64", 64, 16, 384, 53);
  defineDecimal("d32", 32, 7, 96, 23);
  Object.freeze(formats);

  function spec(name) {
    if (!Object.hasOwn(formats, name)) throw new RangeError("Unknown format");
    return formats[name];
  }

  function parse(input, parts = false) {
    if (typeof input !== "string") throw new TypeError("Pass the decimal as a string");
    if (input.length > 20000) throw new RangeError("Literal too long");
    const text = input.trim();
    const negative = text.startsWith("-");
    const part = text.replace(/^[+-]/, "");
    if (/^inf(inity)?$/i.test(part)) return {negative, kind: "inf"};
    if (/^s?nan$/i.test(part)) return {negative, kind: part.toLowerCase()};
    const m = /^(\d+(?:\.\d*)?|\.\d+)(?:[eE]([+-]?\d+))?$/.exec(part);
    if (!m) throw new SyntaxError("Invalid decimal");
    const [integer, fraction = ""] = m[1].split(".");
    const digits = (integer + fraction).replace(/^0+/, "");
    // Number is only used for bounded exponent bookkeeping. An exponent
    // this far outside every format can only clamp, underflow or overflow.
    const e = Math.min(99999, Math.max(-99999, Number(m[2] || 0))) - fraction.length;
    if (parts) return {negative, coefficient: BigInt(digits || "0"), e};
    if (!digits) return {negative, n: 0n, d: 1n};
    if (e + digits.length > 7001) return {negative, n: 1n << 24000n, d: 1n, clipped: true};
    if (e + digits.length < -6999) return {negative, n: 1n, d: 1n << 24000n, clipped: true};
    return rational(negative, BigInt(digits), e);
  }

  function rational(negative, coefficient, e) {
    return e >= 0 ? {negative, n: coefficient * 10n ** BigInt(e), d: 1n}
      : {negative, n: coefficient, d: 10n ** BigInt(-e)};
  }

  function round(n, d, negative, mode) {
    const q = n / d, r = n % d;
    if (!r) return [q, false];
    const up = (mode === 2 && negative) || (mode === 3 && !negative)
      || (mode === 4 && 2n * r >= d)
      || (mode === 0 && (2n * r > d || (2n * r === d && (q & 1n) === 1n)));
    return [q + BigInt(up), true];
  }

  function packBID(p, c, e) {
    const k = BigInt(p.coefficientBits), q = BigInt(e + p.bias);
    if (c < 1n << k) return (q << k) | c;
    return p.steering | (q << (k - 2n)) | (c - (1n << k));
  }

  function encodeBID(p, input, mode, sign, overflow) {
    let {negative, coefficient: c, e} = input;
    if (!c) return {bits: sign | packBID(p, 0n, Math.min(p.high, Math.max(p.low, e))), flags: 0};
    const length = c.toString().length;
    if (length + e > p.digits + p.high) return overflow();
    const tiny = length + e < p.digits + p.low;
    let inexact = false;
    const cut = Math.max(length - p.digits, p.low - e);
    if (cut > 0) {
      [c, inexact] = cut > length ? round(1n, 10n, negative, mode)
        : round(c, 10n ** BigInt(cut), negative, mode);
      e += cut;
      if (c === p.limit) { c /= 10n; e++; }
      if (e > p.high) return overflow();
    } else if (e > p.high) {
      c *= 10n ** BigInt(e - p.high);
      e = p.high;
    }
    return {bits: sign | packBID(p, c, e), flags: inexact ? (tiny ? 3 : 1) : 0};
  }

  function unpackBID(p, negative, mag) {
    if (mag >= p.nan) return {negative, kind: "nan", signaling: !!(mag & (p.sign >> 6n))};
    if (mag >= p.infinity) return {negative, kind: "inf"};
    const k = BigInt(p.coefficientBits);
    const large = mag >= p.steering;
    const shift = large ? k - 2n : k;
    const e = Number((large ? mag ^ p.steering : mag) >> shift) - p.bias;
    let coefficient = (mag & ((1n << shift) - 1n)) | (large ? 1n << k : 0n);
    if (coefficient >= p.limit) coefficient = 0n;
    const tiny = e + coefficient.toString().length < p.digits + p.low;
    return {...rational(negative, coefficient, e), coefficient, e,
      kind: !coefficient ? "zero" : tiny ? "subnormal" : "normal"};
  }

  function showBID({coefficient, e}) {
    const digits = coefficient.toString(), adjusted = e + digits.length - 1;
    if (e === 0) return digits;
    if (e > 0 || adjusted < -6) {
      const mantissa = digits[0] + (digits.length > 1 ? "." + digits.slice(1) : "");
      return mantissa + "E" + (adjusted >= 0 ? "+" : "") + adjusted;
    }
    if (adjusted < 0) return "0." + "0".repeat(-adjusted - 1) + digits;
    return digits.slice(0, e) + "." + digits.slice(e);
  }

  function encode(text, name = "f64", mode = 0) {
    const p = spec(name);
    const input = parse(text, p.radix === 10);
    const {negative, n, d, kind} = input;
    const sign = negative ? p.sign : 0n;
    if (!Number.isInteger(mode) || mode < 0 || mode > 4) return {bits: p.nan, flags: 16};
    if (kind === "inf") return p.finiteOnly ? {bits: p.nan, flags: 16} : {bits: sign | p.infinity, flags: 0};
    if (kind) return {bits: p.nan, flags: kind === "snan" ? 16 : 0};
    if (p.radix === 10) return encodeBID(p, input, mode, sign, overflow);
    if (n === 0n) return {bits: sign, flags: 0};

    function overflow() {
      const inward = mode === 1 || (negative ? mode === 3 : mode === 2);
      if (p.finiteOnly && !inward) return {bits: p.nan, flags: 5};
      return {bits: sign | (inward ? p.max : p.infinity), flags: 5};
    }

    let e = n.toString(2).length - d.toString(2).length;
    if (e >= 0 ? n < (d << BigInt(e)) : (n << BigInt(-e)) < d) e--;
    const min = 1 - p.bias;
    const max = p.bias + Number(p.finiteOnly);
    if (e > max) return overflow();

    const shift = p.fraction - Math.max(min, e);
    const num = shift > 0 ? n << BigInt(shift) : n;
    const den = shift < 0 ? d << BigInt(-shift) : d;
    const tiny = e < min && round(num * 2n, den, negative, mode)[0] < 2n * p.unit;
    let [q, lost] = round(num, den, negative, mode);
    e = Math.max(min, e);
    if (q === p.unit * 2n) { e++; q = p.unit; }
    let raw = q;
    if (q >= p.unit) {
      raw = p.explicit ? (BigInt(e + p.bias) << 64n) | q
        : (BigInt(e + p.bias - 1) << BigInt(p.fraction)) + q;
    }
    if (raw > p.max) return overflow();
    return {bits: sign | raw, flags: lost ? (tiny ? 3 : 1) : 0};
  }

  function check(bits, p) {
    if (typeof bits !== "bigint" || bits < 0n || bits >= (1n << BigInt(p.storage))) {
      throw new RangeError("Pass an unsigned BigInt of the correct width");
    }
  }

  function unpack(bits, name) {
    const p = spec(name);
    check(bits, p);
    const negative = (bits & p.sign) !== 0n;
    const mag = bits & (p.sign - 1n);
    if (p.radix === 10) return unpackBID(p, negative, mag);
    if (p.explicit && bits >> 80n) return {kind: "nan", signaling: true};
    let field = Number(mag >> BigInt(p.fraction + Number(p.explicit)));
    const fraction = mag & (p.unit - 1n);
    if (p.explicit) {
      if (field && !(mag & p.unit)) return {kind: "nan", signaling: true};
      if (!field && (mag & p.unit)) field = 1;
    }
    if (mag === p.infinity) return {negative, kind: "inf"};
    if (mag > p.max) {
      return {negative, kind: "nan", signaling: !p.finiteOnly && !(fraction & (p.unit >> 1n))};
    }
    const m = fraction + (field ? p.unit : 0n);
    const e = Math.max(1, field) - p.bias - p.fraction;
    const n = e >= 0 ? m << BigInt(e) : m;
    const d = e < 0 ? 1n << BigInt(-e) : 1n;
    return {negative, n, d, kind: !n ? "zero" : field ? "normal" : "subnormal"};
  }

  function decimal(n, d, precision) {
    if (n === 0n) return "0";
    let e = n.toString().length - d.toString().length;
    if (e >= 0 ? n < d * 10n ** BigInt(e) : n * 10n ** BigInt(-e) < d) e--;
    const shift = precision - e - 1;
    const num = shift > 0 ? n * 10n ** BigInt(shift) : n;
    const den = shift < 0 ? d * 10n ** BigInt(-shift) : d;
    let digits = round(num, den, false, 0)[0].toString();
    if (digits.length > precision) e++;
    digits = digits.replace(/0+$/, "");
    if (e < -4 || e >= precision) {
      return digits[0] + (digits.length > 1 ? "." + digits.slice(1) : "") + "e" + (e >= 0 ? "+" : "") + e;
    }
    if (e < 0) return "0." + "0".repeat(-e - 1) + digits;
    if (digits.length <= e + 1) return digits.padEnd(e + 1, "0");
    return digits.slice(0, e + 1) + "." + digits.slice(e + 1);
  }

  function decode(bits, name = "f64") {
    const v = unpack(bits, name);
    const sign = v.negative ? "-" : "";
    if (v.kind === "nan") return v.signaling && spec(name).radix === 10 ? "sNaN" : "NaN";
    if (v.kind === "inf") return sign + "Infinity";
    if (spec(name).radix === 10) return sign + showBID(v);
    return sign + decimal(v.n, v.d, spec(name).digits);
  }

  // Render the full finite expansion using n / 2^k = n * 5^k / 10^k.
  function exact(bits, name = "f64") {
    const v = unpack(bits, name);
    if (spec(name).radix === 10 || !v.n) return decode(bits, name);
    const places = v.d.toString(2).length - 1;
    const sign = v.negative ? "-" : "";
    if (!places) return sign + v.n.toString();
    const digits = (v.n * 5n ** BigInt(places)).toString().padStart(places + 1, "0");
    const fraction = digits.slice(-places).replace(/0+$/, "");
    return sign + digits.slice(0, -places) + (fraction ? "." + fraction : "");
  }

  // Carry all digits across radix and width changes, including subnormals.
  function convert(bits, source, target, mode = 0) {
    const input = unpack(bits, source);
    const text = input.signaling ? "sNaN" : exact(bits, source);
    return encode(text, target, mode);
  }

  // Signed error (stored value minus input), displayed to 6 significant
  // digits. Subtract the exact rationals before formatting the result.
  function difference(text, bits, name = "f64") {
    const a = unpack(bits, name), b = parse(text);
    if (a.n === undefined || b.kind || b.clipped) return null;
    const delta = (a.negative ? -a.n : a.n) * b.d - (b.negative ? -b.n : b.n) * a.d;
    if (!delta) return "0";
    const sign = delta < 0n ? "-" : "+";
    return sign + decimal(delta < 0n ? -delta : delta, a.d * b.d, 6);
  }

  function literal(bits, name = "f64") {
    const p = spec(name);
    check(bits, p);
    return "0x" + bits.toString(16).padStart(p.storage / 4, "0") + "u" + p.storage;
  }

  function wire(bits, name = "f64") {
    const p = spec(name);
    check(bits, p);
    return Uint8Array.from({length: p.storage / 8}, (_, i) => Number((bits >> BigInt(8 * i)) & 255n));
  }

  function fromWire(bytes, name = "f64") {
    const p = spec(name);
    if (!(bytes instanceof Uint8Array) || bytes.length !== p.storage / 8) {
      throw new RangeError("Expected one little-endian field in a Uint8Array");
    }
    return bytes.reduceRight((v, b) => (v << 8n) | BigInt(b), 0n);
  }

  const rounding = Object.freeze({NEAREST_EVEN: 0, TO_ZERO: 1, DOWN: 2, UP: 3, NEAREST_AWAY: 4});
  const flags = Object.freeze({INEXACT: 1, UNDERFLOW: 2, OVERFLOW: 4, DIV_BY_ZERO: 8, INVALID: 16});
  return Object.freeze({
    formats, rounding, flags, encode, decode, exact, convert, difference, literal, wire, fromWire, unpack
  });
})();
if (typeof module === "object" && module.exports) module.exports = RattleFloat;
