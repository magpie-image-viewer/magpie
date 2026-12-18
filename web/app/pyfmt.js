// SPDX-License-Identifier: GPL-3.0-or-later
// web/app/pyfmt.js - Python's float formatting for the texts the browser version builds the way field/*.py does
// (f-strings: '.2f', '+.3f', '.3g', 'g'): the exact decimal value of the double, rounded half to even, as CPython's
// float.__format__ does. JavaScript's toFixed rounds a tie away from zero and has no 'g'.

// the exact decimal of a finite double: {neg, d (BigInt digits), k (the value is d / 10^k)}
function exact(x) {
  const b = new DataView(new ArrayBuffer(8));
  b.setFloat64(0, x);
  const hi = b.getUint32(0), lo = b.getUint32(4);
  const neg = hi >>> 31 === 1, e = (hi >>> 20) & 0x7ff;
  let m = (BigInt(hi & 0xfffff) << 32n) | BigInt(lo);
  let p;
  if (e === 0) p = -1074; // subnormal
  else (m |= 1n << 52n), (p = e - 1075);
  if (p >= 0) return { neg, d: m << BigInt(p), k: 0 };
  return { neg, d: m * 5n ** BigInt(-p), k: -p }; // m / 2^-p = m 5^-p / 10^-p
}
// d / 10^s rounded half to even (s >= 0)
function rdiv(d, s) {
  if (s <= 0) return d * 10n ** BigInt(-s);
  const t = 10n ** BigInt(s), q = d / t, r = d % t;
  const c = 2n * r;
  return c > t || (c === t && q % 2n === 1n) ? q + 1n : q;
}
const special = x => (Number.isNaN(x) ? 'nan' : x > 0 ? 'inf' : '-inf');

// format(x, '.Nf') (sign '+': format(x, '+.Nf'))
export function f(x, n, sign = '') {
  if (!Number.isFinite(x)) return (sign === '+' && x > 0 ? '+' : '') + special(x);
  const { neg, d, k } = exact(x);
  let s = rdiv(d, k - n).toString();
  if (n > 0) {
    s = s.padStart(n + 1, '0');
    s = s.slice(0, -n) + '.' + s.slice(-n);
  }
  return (neg ? '-' : sign === '+' ? '+' : '') + s;
}

// format(x, '.Pg') (P 0 is 1; format(x, 'g') is P 6): P significant digits, fixed notation for exponents -4 .. P - 1,
// trailing zeros removed
export function g(x, p = 6) {
  if (!Number.isFinite(x)) return special(x);
  if (p === 0) p = 1;
  const { neg, d, k } = exact(x);
  if (d === 0n) return (neg ? '-' : '') + '0';
  const n = d.toString().length;
  let e = n - 1 - k;
  let r = rdiv(d, n - p);
  if (r.toString().length > p) (r = r / 10n), (e += 1);
  let ds = r.toString();
  let out;
  if (e >= -4 && e < p) {
    if (e >= 0) out = ds.length > e + 1 ? ds.slice(0, e + 1) + '.' + ds.slice(e + 1) : ds.padEnd(e + 1, '0');
    else out = '0.' + '0'.repeat(-e - 1) + ds;
    if (out.includes('.')) out = out.replace(/0+$/, '').replace(/\.$/, '');
  } else {
    ds = ds.replace(/0+$/, '');
    out = ds[0] + (ds.length > 1 ? '.' + ds.slice(1) : '') + 'e' + (e < 0 ? '-' : '+') + String(Math.abs(e)).padStart(2, '0');
  }
  return (neg ? '-' : '') + out;
}
