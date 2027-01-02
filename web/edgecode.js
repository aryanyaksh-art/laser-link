// The edge code in JavaScript: a port of software/blocks.py, finebit.py, edgecode.py and finer.py.
// The Python files are the reference and explain how it works. tests/web/test_web.py checks that both give the same answers.
// It is one function with nothing outside it, so that the page can also run it in a background thread.
function edgecodeModule() {
  "use strict";
  const TICK_US = 0.2;
  const mod = (a, n) => ((a % n) + n) % n;
  const round = x => { const r = Math.round(x); return Math.abs(x % 1) === 0.5 && r % 2 ? r - 1 : r; };    // a half goes to the even side, as in Python
  const argmin = a => { let k = 0; for (let i = 1; i < a.length; i++) if (a[i] < a[k]) k = i; return k; };
  const argmax = a => { let k = 0; for (let i = 1; i < a.length; i++) if (a[i] > a[k]) k = i; return k; };
  const sum = a => { let s = 0; for (const x of a) s += x; return s; };
  const mean = a => sum(a) / a.length;
  const median = a => { const s = Float64Array.from(a).sort(), h = s.length >> 1; return s.length % 2 ? s[h] : (s[h - 1] + s[h]) / 2; };
  const range = n => Array.from({length: n}, (_, i) => i);

  // ---- checks
  const table = Array.from({length: 256}, (_, n) => { for (let k = 0; k < 8; k++) n = n & 1 ? n >>> 1 ^ 0xEDB88320 : n >>> 1; return n >>> 0; });
  function crc32(data, before = 0) {                               // before: that of the bytes in front of these
    let c = ~before;
    for (const b of data) c = table[(c ^ b) & 255] ^ c >>> 8;
    return (c ^ 0xFFFFFFFF) >>> 0;
  }
  function crc16(data) {                                            // binascii.crc_hqx(data, 0xFFFF)
    let c = 0xFFFF;
    for (const b of data) {
      c ^= b << 8;
      for (let k = 0; k < 8; k++) c = (c & 0x8000 ? c << 1 ^ 0x1021 : c << 1) & 0xFFFF;
    }
    return c;
  }

  // ---- blocks.py
  const HEADER = 5, SPARE = 2, DOUBTS = 6;
  const EXP = new Int32Array(1024), LOG = new Int32Array(256);
  for (let i = 0, x = 1; i < 255; i++) {
    for (let j = i; j < 1024; j += 255) EXP[j] = x;
    LOG[x] = i;
    x = x << 1 ^ (x & 128 ? 0x11D : 0);
  }
  const mul = (a, b) => a && b ? EXP[LOG[a] + LOG[b]] : 0;
  function polymul(p, q) {                                          // lowest power first
    const r = new Array(p.length + q.length - 1).fill(0);
    p.forEach((a, i) => q.forEach((b, j) => { r[i + j] ^= mul(a, b); }));
    return r;
  }
  const evaluate = (p, x) => { let y = 0; for (let i = p.length - 1; i >= 0; i--) y = mul(y, x) ^ p[i]; return y; };

  function* combinations(list, n, from = 0) {
    if (!n) { yield []; return; }
    for (let i = from; i <= list.length - n; i++) for (const rest of combinations(list, n - 1, i + 1)) yield [list[i], ...rest];
  }

  class Blocks {
    constructor(parity, size) {
      Object.assign(this, {parity, size, payload: size - HEADER - parity});
      let gen = [1];
      for (let i = 0; i < parity; i++) gen = polymul(gen, [EXP[i], 1]);
      this.gen = gen.slice(0, -1).reverse().map(g => LOG[g]);
    }
    make(index, last, data) {
      const n = this.size - this.parity, body = new Uint8Array(this.size), first = index << 1 | (last ? 1 : 0);
      body[0] = first >> 8; body[1] = first; body[2] = data.length;
      body.set(data, 3);
      const check = crc16(body.subarray(0, n - 2));
      body[n - 2] = check >> 8; body[n - 1] = check;
      const rem = body.slice();
      for (let i = 0; i < n; i++) if (rem[i]) for (let j = 0, l = LOG[rem[i]]; j < this.parity; j++) rem[i + 1 + j] ^= EXP[this.gen[j] + l];
      body.set(rem.subarray(n), n);
      return body;
    }
    syndromes(word) {
      const out = new Array(this.parity).fill(0);
      for (let k = 0; k < this.size; k++) {
        if (!word[k]) continue;
        const l = LOG[word[k]], power = this.size - 1 - k;
        for (let i = 0, up = 0; i < this.parity; i++) { out[i] ^= EXP[l + up]; up = (up + power) % 255; }
      }
      return out;
    }
    repair(word, missing) {
      const e = missing.length, {parity, size} = this;
      if (e > parity) return null;
      word = word.slice();
      for (const i of missing) word[i] = 0;
      const synd = this.syndromes(word);
      if (!synd.some(s => s)) return word;
      let gamma = [1];
      for (const i of missing) gamma = polymul(gamma, [1, EXP[size - 1 - i]]);
      // Berlekamp-Massey, started from the missing bytes
      let loc = gamma.slice(), prev = gamma.slice(), length = e;
      for (let r = e; r < parity; r++) {
        let d = 0;
        for (let j = 0; j < loc.length && j <= r; j++) d ^= mul(loc[j], synd[r - j]);
        prev = [0, ...prev];
        if (d) {
          const next = range(Math.max(loc.length, prev.length)).map(j => (loc[j] || 0) ^ mul(d, prev[j] || 0));
          if (2 * length <= r + e) {
            length = r + 1 + e - length;
            prev = loc.map(c => c ? EXP[LOG[c] + 255 - LOG[d]] : 0);
          }
          loc = next;
        }
      }
      while (loc.length && !loc[loc.length - 1]) loc.pop();
      const wrong = loc.length - 1 - e;
      if (wrong < 0 || 2 * wrong + e > parity) return null;
      const where = range(size).filter(i => {
        const power = size - 1 - i;
        let y = 0;
        for (let j = 0; j < loc.length; j++) if (loc[j]) y ^= EXP[LOG[loc[j]] + mod(-j * power, 255)];
        return !y;
      });
      if (where.length !== loc.length - 1) return null;
      const omega = polymul(synd, loc).slice(0, parity), slope = loc.slice(1).map((c, j) => j % 2 ? 0 : c);
      for (const i of where) {
        const x = size - 1 - i, inv = EXP[255 - x], den = evaluate(slope, inv);
        if (!den) return null;
        word[i] ^= mul(EXP[x], mul(evaluate(omega, inv), EXP[255 - LOG[den]]));
      }
      return this.syndromes(word).some(s => s) ? null : word;
    }
    attempt(word, missing, spare) {
      const fixed = this.repair(word, missing);
      if (!fixed) return null;
      if (missing.length) {
        const gone = new Set(missing);
        let changed = 0;
        for (let i = 0; i < this.size; i++) if (fixed[i] !== word[i] && !gone.has(i)) changed++;
        if (missing.length + 2 * changed > this.parity - spare) return null;
      }
      const n = this.size - this.parity;
      if (fixed[2] > this.payload || crc16(fixed.subarray(0, n - 2)) !== (fixed[n - 2] << 8 | fixed[n - 1])) return null;
      const first = fixed[0] << 8 | fixed[1];
      return {index: first >> 1, last: !!(first & 1), data: fixed.slice(3, 3 + fixed[2])};
    }
    // doubts: other ways to read it, as [byte number, other value], the most doubtful first
    open(word, missing, doubts) {
      let got = this.attempt(word, missing, 1);
      if (got || !doubts.length) return got;
      const gone = new Set(missing), sorted = s => [...s].sort((a, b) => a - b);
      let tried = missing.length;
      for (const [i] of doubts) {
        gone.add(i);
        if (gone.size > this.parity - SPARE) break;
        if (gone.size >= tried + 2) {
          tried = gone.size;
          if ((got = this.attempt(word, sorted(gone), SPARE))) return got;
        }
      }
      for (let n = 1; n <= DOUBTS; n++) {
        for (const some of combinations(doubts.slice(0, DOUBTS), n)) {
          const other = word.slice(), gaps = new Set(missing);
          for (const [i, v] of some) { other[i] = v; gaps.delete(i); }
          if ((got = this.attempt(other, sorted(gaps), SPARE))) return got;
        }
      }
      return null;
    }
  }

  // ---- finebit.py
  // Python's random numbers (Mersenne Twister), because the repair code for the finest bit was drawn with them
  function pythonRandom(seed) {
    const mt = new Uint32Array(624);
    let at = 624;
    mt[0] = 19650218;
    for (let i = 1; i < 624; i++) mt[i] = Math.imul(1812433253, mt[i - 1] ^ mt[i - 1] >>> 30) + i;
    let i = 1;
    for (let k = 624; k; k--) {
      mt[i] = (mt[i] ^ Math.imul(mt[i - 1] ^ mt[i - 1] >>> 30, 1664525)) + seed;
      if (++i >= 624) { mt[0] = mt[623]; i = 1; }
    }
    for (let k = 623; k; k--) {
      mt[i] = (mt[i] ^ Math.imul(mt[i - 1] ^ mt[i - 1] >>> 30, 1566083941)) - i;
      if (++i >= 624) { mt[0] = mt[623]; i = 1; }
    }
    mt[0] = 0x80000000;
    function next() {
      if (at >= 624) {
        for (let k = 0; k < 624; k++) {
          const y = mt[k] & 0x80000000 | mt[(k + 1) % 624] & 0x7FFFFFFF;
          mt[k] = mt[(k + 397) % 624] ^ y >>> 1 ^ (y & 1 ? 0x9908B0DF : 0);
        }
        at = 0;
      }
      let y = mt[at++];
      y ^= y >>> 11; y ^= y << 7 & 0x9D2C5680; y ^= y << 15 & 0xEFC60000;
      return (y ^ y >>> 18) >>> 0;
    }
    return list => {                                                // random.choice
      const bits = 32 - Math.clz32(list.length);
      let r;
      do r = next() >>> 32 - bits; while (r >= list.length);
      return list[r];
    };
  }

  const clip = (x, a, b) => x < a ? a : x > b ? b : x;

  class FineCode {
    constructor(bits, data) {
      Object.assign(this, {bits, data});
      const checks = bits - data, choice = pythonRandom(1);
      const rows = range(checks).map(() => []), cols = range(bits).map(() => []);
      const join = (c, v) => { if (!rows[c].includes(v)) { rows[c].push(v); cols[v].push(c); } };
      for (let c = 0; c < checks; c++) {
        join(c, data + c);
        if (c) join(c, data + c - 1);
      }
      const many = round(0.75 * data);
      for (let v = 0; v < data; v++) {
        for (let t = v >= many ? 8 : 3; t; t--) {
          const seen = new Uint8Array(checks);
          let near = cols[v].slice(), count = near.length;
          for (const c of near) seen[c] = 1;
          while (near.length) {
            const found = new Uint8Array(checks), next = [];
            for (const r of near) for (const w of rows[r]) for (const c of cols[w]) if (!seen[c] && !found[c]) { found[c] = 1; next.push(c); }
            near = next;
            if (count + near.length === checks) break;
            for (const c of near) seen[c] = 1;
            count += near.length;
          }
          const far = range(checks).filter(c => !seen[c]), least = Math.min(...far.map(c => rows[c].length));
          join(choice(far.filter(c => rows[c].length === least)), v);
        }
      }
      this.rows = rows.map(r => r.sort((a, b) => a - b));
      this.at = Int32Array.from(this.rows.flat());                  // all checks in one list, and where each one starts
      this.starts = this.rows.reduce((s, r) => [...s, s[s.length - 1] + r.length], [0]);
    }
    encode(data) {
      const out = new Uint8Array(this.bits);
      out.set(data);
      let acc = 0;
      this.rows.forEach((row, c) => { for (const v of row) if (v < this.data) acc ^= data[v]; out[this.data + c] = acc; });
      return out;
    }
    decode(belief) {                                                // as in finebit.py, which also gives up early on what cannot be repaired
      const f = Math.fround, SURE = f(1 - 2e-7), HOPELESS = {5: 0.3, 12: 0.25, 30: 0.2};
      const {at, starts} = this, news = new Float32Array(at.length), half = new Float32Array(at.length), total = Float32Array.from(belief), checks = starts.length - 1;
      let least = checks;
      for (let done = 1; done <= 60; done++) {
        const next = Float64Array.from(belief, Math.fround);
        for (let c = 0; c < checks; c++) {
          let all = 1;
          for (let k = starts[c]; k < starts[c + 1]; k++) {
            let h = f(Math.tanh(clip(f(total[at[k]] - news[k]) / 2, -8, 8)));
            if (Math.abs(h) < 1e-9) h = 1e-9;
            all = f(all * (half[k] = h));
          }
          for (let k = starts[c]; k < starts[c + 1]; k++) {
            const t = clip(f(all / half[k]), -SURE, SURE);
            next[at[k]] += news[k] = f(Math.log(f(f(1 + t) / f(1 - t))));
          }
        }
        total.set(next);
        let wrong = 0;
        for (let c = 0; c < checks; c++) { let odd = 0; for (let k = starts[c]; k < starts[c + 1]; k++) odd ^= total[at[k]] < 0 ? 1 : 0; wrong += odd; }
        if (!wrong) return Uint8Array.from(total, x => x < 0 ? 1 : 0);
        least = Math.min(least, wrong);
        if (least > (HOPELESS[done] || 1) * checks) return null;
      }
      return null;
    }
  }
  function belief(place, spread) {
    const x = mod(place, 2), near = l => Math.exp(-((x - l) ** 2) / (2 * spread ** 2));
    return Math.log((near(0) + near(2) + 1e-12) / (near(-1) + near(1) + near(3) + 1e-12));
  }

  // ---- edgecode.py
  const SHORTEST_US = 10, LEVELS = 16, PARTS = 95, FLASHES = 48, FRAMES = 4, PAIRS = 47, MARGIN = 4, MOVES = 40, MOST = 7, FEW = 5, FAR = 12, SIZE = 190;
  const LOSS = -Math.log(0.02), FALSE = 5, JUMP = 45, ODD = 7;
  const FINE = {0: 1008, 0.5: 816, 1: 312}, FINE_BLOCKS = 3;
  const GRAY = range(LEVELS).map(i => i ^ i >> 1), UNGRAY = range(LEVELS).map(i => GRAY.indexOf(i));

  // 0/1 samples -> [times the light came on, times it went off] in us
  function findEdges(x, rate) {
    const half = Math.max(1, Math.trunc(2 * rate)), pad = 4 * half, n = x.length + 2 * pad;
    const total = new Int32Array(n + 1);
    for (let i = 0; i < n; i++) total[i + 1] = total[i] + (i >= pad && i < n - pad && x[i - pad] ? 1 : -1);
    const on = [], off = [], reach = Math.trunc(1.5 * half);
    let was = 0, from = 0;
    for (let i = 0; i + 2 * half <= n; i++) {
      const near = total[i + 2 * half] - total[i], lit = near > 0.4 * half ? 1 : near < -0.4 * half ? -1 : 0;
      if (!lit) continue;
      if (was && lit !== was) {
        const rough = Math.floor((from + i) / 2) + half, side = lit === 1 ? -1 : 1, around = [];
        for (let r = -reach; r <= reach; r++) around.push(side * total[clip(rough + r, 0, n)]);
        const top = around.reduce((a, b) => Math.max(a, b)) - 1.5;
        let all = 0, count = 0;
        around.forEach((a, k) => { if (a >= top) { all += k - reach; count++; } });
        (lit === 1 ? on : off).push((rough + all / count - pad) / rate);
      }
      was = lit; from = i;
    }
    const m = Math.min(on.length, off.length);
    return [on.slice(0, m), off.slice(0, m)];
  }

  function delay(since, level, now, before) {
    let d = Math.min(since, -now * Math.log(level));
    for (let k = 0; k < 30; k++) {
      const a = level * Math.exp(d / now), b = (1 - level) * Math.exp((d - since) / before), step = (a + b - 1) / (a / now + b / before);
      d -= step;
      if (Math.abs(step) < 1e-7) break;
    }
    return Math.max(d, 0);
  }

  function solve(a, b) {                                            // a x = b, for a small a
    const n = b.length, m = a.map((r, i) => [...r, b[i]]);
    for (let i = 0; i < n; i++) {
      let p = i;
      for (let r = i + 1; r < n; r++) if (Math.abs(m[r][i]) > Math.abs(m[p][i])) p = r;
      [m[i], m[p]] = [m[p], m[i]];
      for (let r = i + 1; r < n; r++) { const f = m[r][i] / m[i][i]; for (let c = i; c <= n; c++) m[r][c] -= f * m[i][c]; }
    }
    const x = new Array(n).fill(0);
    for (let i = n - 1; i >= 0; i--) { let s = m[i][n]; for (let c = i + 1; c < n; c++) s -= m[i][c] * x[c]; x[i] = s / m[i][i]; }
    return x;
  }
  // (rows^T rows + damp) x = rows^T y
  function leastSquares(rows, y, damp) {
    const n = rows[0].length, a = range(n).map(i => range(n).map(j => i === j ? damp : 0)), b = new Array(n).fill(0);
    rows.forEach((r, k) => { for (let i = 0; i < n; i++) { b[i] += r[i] * y[k]; for (let j = 0; j < n; j++) a[i][j] += r[i] * r[j]; } });
    return solve(a, b);
  }

  class EdgeFix {
    constructor(slow = null) { this.slow = slow; this.line = null; this.longer = 0; }
    static look(on, off) {
      const n = on.length, lit = on.map((t, i) => Math.min(off[i] - t, 100)), dark = on.map((t, i) => i ? Math.min(t - off[i - 1], 100) : 100);
      const see = (a, b) => [Math.exp(-a / 10), a / 100, Math.exp(-b / 10), b / 100];
      return [range(n).map(i => see(dark[i], i ? lit[i - 1] : 100)), range(n).map(i => see(lit[i], dark[i]))];
    }
    apply(on, off) {
      if (!on.length) return [on, off];
      let a = on, b = off;
      if (this.slow) {
        const [rise, fall, level] = this.slow;
        a = on.map((t, i) => t - delay(Math.max(i ? Math.min(t - off[i - 1], 500) : 500, 0), 1 - level, rise, fall));
        b = off.map((t, i) => t - delay(Math.min(t - on[i], 500), level, fall, rise));
      }
      if (this.line) {
        const looks = EdgeFix.look(on, off);
        [a, b] = [a, b].map((t, k) => t.map((x, i) => x - sum(this.line[k].w.map((w, c) => w * (looks[k][i][c] - this.line[k].mean[c])))));
      }
      return [a, b.map(t => t - this.longer)];
    }
    errors(runs) {
      let out = [[], []];
      for (const [on, off, sentOn, sentOff] of runs) {
        const [a, b] = this.apply(on, off), e = [a.map((t, i) => t - sentOn[i]), b.map((t, i) => t - sentOff[i])];
        const shift = median(e[0].concat(e[1]));
        e.forEach((x, k) => out[k].push(x.map(v => v - shift)));
      }
      return out.map(o => { const m = median(o.flat()); return o.map(e => e.map(v => v - m)); });
    }
    clipped(runs) { return this.errors(runs).flat(2).map(e => clip(e, -2, 2)); }
    spread(runs) { const e = this.clipped(runs); return Math.sqrt(sum(e.map(v => v * v)) / e.length); }
    static fit(runs, start) {
      let best = start;
      if (!best) {
        let least = Infinity;
        for (const t of [0.3, 1, 2, 3, 4, 5, 7, 9]) for (const h of [0.1, 0.2, 0.35, 0.5, 0.65, 0.8, 0.9]) {
          const s = new EdgeFix([t, t, h]).spread(runs);
          if (s < least) { least = s; best = [t, t, h]; }
        }
      }
      const real = v => [Math.exp(v[0]), Math.exp(v[1]), 1 / (1 + Math.exp(-v[2]))], away = v => new EdgeFix(real(v)).clipped(runs);
      const low = [-3, -3, -3.5], high = [3, 3, 3.5], square = a => sum(a.map(x => x * x));
      let v = [Math.log(best[0]), Math.log(best[1]), Math.log(best[2] / (1 - best[2]))], e = away(v), damp = 0.01;
      for (let k = 0; k < 25; k++) {
        const moved = range(3).map(i => away(v.map((x, j) => i === j ? x + 1e-3 : x)));
        const step = leastSquares(e.map((x, r) => moved.map(m => (m[r] - x) / 1e-3)), e.map(x => -x), damp);
        const next = v.map((x, i) => clip(x + clip(step[i], -0.5, 0.5), low[i], high[i])), got = away(next);
        if (square(got) < square(e)) {
          const small = Math.max(...next.map((x, i) => Math.abs(x - v[i]))) < 1e-4;
          v = next; e = got; damp /= 5;
          if (small) break;
        } else damp *= 10;
      }
      return real(v);
    }
    learn(runs) {
      if (runs.length < 4) return this;
      const train = runs.filter((_, i) => i % 2 === 0), test = runs.filter((_, i) => i % 2), slow = EdgeFix.fit(train);
      if (new EdgeFix(slow).spread(test) < 0.95 * this.spread(test)) this.slow = EdgeFix.fit(runs, slow);
      const now = this.spread(test), errors = this.errors(train), line = [];
      for (const k of [0, 1]) {
        const x = train.flatMap(([on, off]) => EdgeFix.look(on, off)[k]), y = errors[k].flat();
        const middle = range(4).map(c => mean(x.map(r => r[c]))), limit = 4 * median(y.map(Math.abs)) + 0.05;
        const ok = range(y.length).filter(i => Math.abs(y[i]) < limit);
        line.push({w: leastSquares(ok.map(i => x[i].map((v, c) => v - middle[c])), ok.map(i => y[i]), 0.01), mean: middle});
      }
      this.line = line;
      if (this.spread(test) >= 0.95 * now) this.line = null;
      this.longer = median(runs.flatMap(([on, off, sentOn, sentOff]) => {
        const [a, b] = this.apply(on, off);
        return a.map((t, i) => b[i] - t - (sentOff[i] - sentOn[i]));
      }));
      return this;
    }
  }

  function match(on, off, sentOn, sentOff) {
    if (on.length < sentOn.length / 2) return null;
    let best = null;
    for (let first = 0; first < Math.min(6, sentOn.length); first++) {
      const late = on[0] - sentOn[first], k = [];
      let wrong = 0, ok = true, j = 0;
      for (let i = 0; i < on.length && ok; i++) {
        const t = on[i] - late;
        while (j + 1 < sentOn.length && Math.abs(t - sentOn[j + 1]) < Math.abs(t - sentOn[j])) j++;      // both lists go up
        ok = Math.abs(t - sentOn[j]) < 6 && (!i || j > k[i - 1]) && Math.abs(off[i] - late - sentOff[j]) < 25;
        wrong += Math.abs(t - sentOn[j]);
        k.push(j);
      }
      if (ok && (!best || wrong < best.wrong)) best = {wrong, k};
    }
    return best && [on, off, best.k.map(j => sentOn[j]), best.k.map(j => sentOff[j])];
  }

  // How well times line up on a grid of 1, for clocks that make first, first + by, ... extra steps over the whole burst.
  // share: where each time is in the burst, 0 to 1. -> [real parts, imaginary parts]. It turns each time a little further for
  // the next clock, which is much quicker than working out its angle again.
  function sweep(t, share, first, by, count) {
    const re = new Float64Array(count), im = new Float64Array(count), turn = 2 * Math.PI;
    for (let i = 0; i < t.length; i++) {
      const a = turn * (t[i] - first * share[i]), b = -turn * by * share[i], c = Math.cos(b), s = Math.sin(b);
      let x = Math.cos(a), y = Math.sin(a);
      for (let k = 0; k < count; k++) { re[k] += x; im[k] += y; const z = x * c - y * s; y = x * s + y * c; x = z; }
    }
    return [re, im];
  }

  function snap(on, off, sure, level) {
    const t0 = on[0], span = Math.max(off[off.length - 1] - t0, 1), shares = [on, off].map(t => t.map(x => (x - t0) / span));
    const turning = span > 2500 && !level, first = turning ? -1e-4 * span - 0.25 : 0, n = turning ? Math.ceil((1e-4 * span + 0.5 - first) / 0.25) : 1;
    const sums = [on, off].map((t, i) => sweep(t, shares[i], first, 0.25, n)), still = [on, off].map((t, i) => sweep(t, shares[i], 0, 0, 1));
    const size = ([a, b], k) => (Math.hypot(a[0][k], a[1][k]) + Math.hypot(b[0][k], b[1][k])) / on.length;
    const sizes = range(n).map(k => size(sums, k)), plain = size(still, 0);
    let k = argmax(sizes), turn = first + 0.25 * k, best = sizes[k], chosen = sums;
    if (best < plain + sure) { k = turn = 0; best = plain; chosen = still; }
    const late = chosen.map(([re, im]) => Math.atan2(im[k], re[k]) / (2 * Math.PI));
    late[1] = late[0] + mod(late[1] - late[0] + 0.5, 1) - 0.5;
    const line = [on, off].map((t, i) => t.map((x, j) => x - turn * shares[i][j] - late[i])), whole = line.map(l => l.map(round));
    const spread = Math.sqrt(-Math.log(clip(best / 2, 1e-3, 0.999)) / 2) / Math.PI;
    return {whole, away: line.map((l, i) => l.map((x, j) => x - whole[i][j])), spread};
  }

  function convolve(a, kernel) {                                    // the first a.length values
    const out = new Float64Array(a.length);
    kernel.forEach((k, j) => { if (k) for (let i = 0; i + j < a.length; i++) out[i + j] += a[i] * k; });
    return out;
  }

  const fineCodes = new Map();
  function fineCode(bits, data) {
    const key = bits + "/" + data;
    if (!fineCodes.has(key)) fineCodes.set(key, new FineCode(bits, data));
    return fineCodes.get(key);
  }

  class EdgeCodec {
    constructor(step, parity) {
      if (step === undefined) return;                               // Finer has its own sizes
      this.each = FRAMES;                                           // frames per block
      const fine = FINE[step];
      this.fine = fine ? fineCode(FINE_BLOCKS * FRAMES * PARTS, fine) : null;
      this.group = fine ? FINE_BLOCKS : 1;
      this.step = fine ? 1 : step;
      this.levels = fine ? 2 * LEVELS : LEVELS;
      [this.margin, this.slack] = fine ? [5, 3] : [MARGIN, 1];
      this.blocks = new Blocks(parity, SIZE + (fine ? Math.floor(fine / (8 * FINE_BLOCKS)) : 0));
      this.payload = this.blocks.payload;
      this.base = Math.ceil(round(SHORTEST_US / TICK_US) / this.step);
      this.sync = this.base + this.levels - 1 + this.margin;
      this.stepUs = this.step * TICK_US;
      this.costs();
    }

    // --- sending
    burst(some) {                                                   // blocks -> list of [flash, gap] in steps
      some = range(Math.ceil(some.length / this.group) * this.group).map(i => some[i % some.length]);
      const n = some.length, frames = FRAMES * n, stream = new Uint8Array(n * some[0].length);
      some.forEach((b, c) => b.forEach((v, i) => { stream[i * n + c] = v; }));
      const half = [];
      for (const v of stream) half.push(UNGRAY[v >> 4], UNGRAY[v & 15]);
      let turn = [];
      for (let f = 0; f < frames; f++) turn.push(...half.slice(2 * PAIRS * f, 2 * PAIRS * (f + 1)), half[2 * PAIRS * frames + f]);
      if (this.fine) {
        const extra = [], rest = [];
        for (const v of stream.subarray(PAIRS * frames + frames / 2)) for (let k = 7; k >= 0; k--) extra.push(v >> k & 1);
        for (let i = 0; i < extra.length; i += this.fine.data) rest.push(...this.fine.encode(extra.slice(i, i + this.fine.data)));
        turn = turn.map((t, i) => 2 * t + rest[i]);
      }
      const size = turn.map((t, i) => this.base + mod(t - (i ? turn[i - 1] : 0), this.levels)), out = [];
      for (let f = 0; f < frames; f++) {
        const all = [this.sync, ...size.slice(f * PARTS, (f + 1) * PARTS)];
        for (let i = 0; i < all.length; i += 2) out.push([all[i], all[i + 1]]);
      }
      return [...out, [this.sync, this.base]];
    }
    pulses(burst) { return burst.map(([a, b]) => [a * this.step, (a + b) * this.step]); }
    times(burst) {
      const on = [], off = [];
      let t = 0;
      for (const [a, b] of burst) { on.push(t * this.stepUs); off.push((t + a) * this.stepUs); t += a + b; }
      return [on, off];
    }
    airUs(burst) { return (sum(burst.map(([a, b]) => a + b)) - this.base) * this.stepUs; }

    // --- receiving
    costs() {
      const {base, levels, sync} = this, top = this.top = (2 * MOST + 1) * (base + levels) + 3 * sync + 2 * levels;
      let one = new Float64Array(top), long = new Float64Array(top);
      one.fill(1 / levels, base, base + levels);
      long[sync] = 1;
      if (this.fine) {
        const k = [0.02, 0.16, 0.64, 0.16, 0.02];
        [one, long] = [one, long].map(x => x.map((_, i) => sum(k.map((w, j) => w * (x[i + 2 - j] || 0)))));
      }
      const kinds = [null, one];
      for (let d = 2; d <= 2 * MOST + 1; d++) kinds.push(convolve(kinds[d - 1], one));
      // [flashes lost][was the long flash among them?][dark time]
      this.cost = range(MOST + 1).map(n => [0, 1].map(s => {
        if (s && !n) return null;
        const d = 2 * n + 1 - s, kind = s ? convolve(kinds[d], long) : kinds[d], out = Float32Array.from(kind, p => LOSS * n - Math.log(p + 1e-6));
        return out.fill(2 * JUMP, d * (base + levels) + s * sync + levels);
      }));
    }
    costAt(n, p, t) { return this.cost[n][p > 0 && p <= n ? 1 : 0][t]; }

    // What place() does, but quick, for frames that kept both their long flashes, lost at most FEW others, and show nothing that
    // could be a false flash. -> the long flash before each: [places, flashes lost before each]
    frames([on, off]) {
      const {base, sync, levels, margin, slack, top} = this, F = FLASHES, W = FEW + 1, out = new Map(), row = new Float64Array((F + 1) * W), way = new Int8Array(F * W);
      for (let e = 0, a = -1, odd = false; e < on.length; e++) {
        const lit = off[e] - on[e], long = lit > sync - Math.floor(margin / 2);
        odd ||= long ? lit > sync + slack : lit < base - slack || lit > base + levels - 1 + slack;
        if (!long) continue;
        const first = a, m = e - a, lost = F - m, good = a >= 0 && !odd && lost >= 0 && lost <= FEW;       // flashes first + 1 to first + m
        a = e;
        odd = lit > sync + slack;
        if (!good) continue;
        row.fill(Infinity);
        row[0] = 0;
        for (let i = 0; i < m; i++) {
          const t = clip(on[first + i + 1] - off[first + i], 0, top - 1);
          for (let k = 0; k <= lost; k++) {                         // k: flashes lost in this frame so far. j: just before this one
            const place = i + 1 + k;
            if (i === m - 1 ? place !== F : place >= F) continue;
            for (let j = 0; j <= k; j++) {
              const c = this.costAt(j, place % F, t), x = row[i * W + k - j] + c;
              if (c <= LOSS * j + FAR && x < row[(i + 1) * W + k]) { row[(i + 1) * W + k] = x; way[i * W + k] = j; }      // beyond that, something may be false here
            }
          }
        }
        if (row[m * W + lost] === Infinity) continue;
        const gone = new Array(m).fill(0);
        for (let i = m - 1, k = lost; i >= 0; i--) { gone[i] = way[i * W + k]; k -= gone[i]; }
        let so = 0;
        out.set(first, [gone.map((g, i) => (i + 1 + (so += g)) % F), gone]);
      }
      return out;
    }
    place([on, off]) {
      const n = on.length, {base, sync, levels, margin, slack, top, cost} = this, F = FLASHES;
      const best = new Float64Array(n * F), lost = new Int8Array(n * F), came = new Int8Array(n * F), skip = new Uint8Array(n * F);
      // most bursts lose nothing. Then the long flashes are 48 apart, no wait is too long, and there is nothing to work out
      let whole = n % F === 1;
      for (let e = 0; e < n && whole; e++) {
        const lit = off[e] - on[e], long = lit > sync - Math.floor(margin / 2);
        whole = long === (e % F === 0) && (long || lit >= base - slack && lit <= base + levels - 1 + slack)
          && (!e || on[e] - off[e - 1] >= base && on[e] - off[e - 1] <= base + levels - 1);
      }
      if (whole) return [range(n).map(e => e % F), new Array(n).fill(0)];
      const kind = e => {
        const lit = off[e] - on[e], long = lit > sync - Math.floor(margin / 2), odd = !long && (lit < base - slack || lit > base + levels - 1 + slack) ? ODD : 0;
        return p => (long === (p === 0) ? 0 : p === 0 ? ODD : 2 * ODD) + odd;
      };
      const opening = p => Math.min(LOSS * p, JUMP);
      let k = kind(0);
      for (let p = 0; p < F; p++) best[p] = opening(p) + k(p);
      // the cheapest way to reach each place from an earlier flash, and how many flashes that loses
      const least = [new Float64Array(F), new Float64Array(F)], gap = [new Int8Array(F), new Int8Array(F)];
      const reach = (which, e, back) => {
        const from = (e - back) * F, t = clip(on[e] - off[e - back], 0, top - 1), c = least[which], g = gap[which];
        c.fill(Infinity);
        for (let m = 0; m <= MOST; m++) {
          const plain = cost[m][0][t], long = m ? cost[m][1][t] : 0;
          for (let p = 0; p < F; p++) {
            const x = best[from + (p > m ? p - 1 - m : p - 1 - m + F)] + (p > 0 && p <= m ? long : plain);
            if (x < c[p]) { c[p] = x; g[p] = m; }
          }
        }
      };
      const frames = this.frames([on, off]), solved = new Map(), at = e => best.subarray(e * F, e * F + F);
      for (let e = 0; e < n - 1;) {
        // the long flash itself must be a sure one: the right place, after a wait that makes sense
        if (frames.has(e) && argmin(at(e)) === 0 && (e === 0 || solved.has(e) || best[e * F] < Math.min(...at(e - 1)) + FAR)) {
          const done = e + frames.get(e)[0].length;
          best.fill(Infinity, (done - 1) * F, (done + 1) * F);
          best[done * F] = best[e * F];
          solved.set(done, e);
          e = done;
          continue;
        }
        e++;
        const row = e * F, before = best.subarray(row - F, row), q = argmin(before), jump = before[q] + JUMP;
        k = kind(e);
        reach(0, e, 1);
        if (e > 1) reach(1, e, 2);
        for (let p = 0; p < F; p++) {
          const at = row + p, other = (e > 1 ? least[1][p] : opening(p)) + FALSE;       // if the flash before is false
          let c = least[0][p], j = gap[0][p], s = 0, from;
          if (other < c) { c = other; j = e > 1 ? gap[1][p] : 0; s = 1; }
          from = mod(p - 1 - j, F);
          if (c > jump) { c = jump; j = -1; from = q; s = 0; }
          lost[at] = j; came[at] = from; skip[at] = s;
          best[at] = c + k(p);
        }
      }
      let p = argmin(best.slice((n - 1) * F).map((c, i) => c + Math.min(LOSS * mod(-i, F), JUMP)));
      const places = new Array(n).fill(-1), gone = new Array(n).fill(0);
      for (let e = n - 1; e >= 0;) {
        if (p === 0 && solved.has(e)) {
          const a = solved.get(e);
          frames.get(a).forEach((list, i) => list.forEach((x, k) => { (i ? gone : places)[a + 1 + k] = x; }));
          e = a;
          continue;
        }
        const at = e * F + p;
        places[e] = p; gone[e] = lost[at];
        p = came[at]; e -= 1 + skip[at];
      }
      return [places, gone];
    }

    number([on], places, gone) {
      const flash = 2 * this.base + this.levels - 1, frame = flash * FLASHES + this.sync - this.base - (this.levels - 1) / 2;
      const n = places.length, out = new Array(n).fill(0), starts = range(n).filter(i => gone[i] < 0);
      [0, ...starts].forEach((a, i) => {
        const b = i < starts.length ? starts[i] : n, f = a ? round((on[a] - on[0] + places[0] * flash - places[a] * flash) / frame) : 0;
        for (let k = a, steps = 0; k < b; k++) {
          if (k > a) steps += gone[k] + 1;
          out[k] = b - a > 2 || n < 4 ? Math.max(f, 0) * FLASHES + places[a] + steps : -1;
        }
      });
      return out;
    }

    *moves([on, off], number, gone) {
      const n = number.length, dark = range(n).map(i => i ? on[i] - off[i - 1] : 0), found = [];
      for (let e = 0; e < n; e++) {
        if (gone[e] !== 1 || dark[e] >= this.base + this.levels) continue;
        for (const way of [-1, 1]) {
          let f = e;
          while (mod(number[way > 0 ? f : f - 1], FLASHES) !== 0) {
            f += way;
            if (!(f > 0 && f < n) || gone[f] < 0) break;
            if (gone[f] === 0 && 3 * this.base <= dark[f]) found.push([this.costAt(1, FLASHES / 2, dark[f]), Math.min(e, f), Math.max(e, f), -way]);
          }
        }
      }
      found.sort((x, y) => x[0] - y[0] || x[1] - y[1] || x[2] - y[2] || x[3] - y[3]);
      for (const [, a, b, by] of found.slice(0, MOVES)) yield number.map((v, i) => i >= a && i < b ? v + by : v);
    }

    // where each edge fell, in steps after the count started, or NaN. first: was the first flash seen. null if there is nothing
    seen(number, place, frames) {
      const {base, sync} = this, end = frames * FLASHES, extra = sync - base, parts = [], first = [];
      number.forEach((v, e) => {
        if (v < 0 || v > end) return;
        const frame = Math.floor(v / FLASHES), flash = v % FLASHES, start = 2 * base * v + extra * (frame + (flash > 0 ? 1 : 0));
        const a = place[0][e] - start, b = place[1][e] - (start + base + extra * (flash === 0 ? 1 : 0));
        if (!v) first.push(a, b);
        const part = flash ? frame * PARTS + 2 * flash - 2 : frame * PARTS - 1;
        parts.push([part, a], [flash ? part + 1 : part, b]);
      });
      if (!parts.length) return null;
      const zero = first.length ? round(mean(first)) : 0, seen = new Float64Array(frames * PARTS).fill(NaN);
      for (const [part, x] of parts.reverse()) if (part >= 0) seen[part] = x - zero;
      return {seen, first: first.length > 0};
    }

    openBurst(number, place, frames, guesses = [false, true]) {
      const all = this.seen(number, place, frames);
      let found = new Map();
      if (!all) return found;
      const {seen, first} = all;
      for (let way = 0; way < (this.fine ? 2 : 1); way++) {
        let fine = null, at = seen.map(x => x - way);
        if (this.fine) {
          const bits = [], {bits: size, data} = this.fine, beliefs = Array.from(at, x => isNaN(x) ? 0 : belief(x, this.spread));
          for (let i = 0; i < beliefs.length; i += size) bits.push(this.fine.decode(beliefs.slice(i, i + size)));
          if (bits.some(b => !b)) continue;
          fine = bits.flatMap(b => [...b.subarray(0, data)]);
          at = at.map((x, i) => (x - bits[Math.floor(i / size)][i % size]) / 2);
        }
        const tries = first ? (this.fine ? [0, 1, -1] : [0]) : range(LEVELS);
        for (const by of tries) {
          const got = this.read(at.map(x => x - by), fine, frames, tries.length < LEVELS ? guesses : [false]);
          if (got.size > found.size) found = got;
          if (found.size) return found;
        }
      }
      return found;
    }

    read(at, fine, frames, guesses) {
      const n = frames / this.each, order = [];                      // the order that burst() wrote the half bytes in
      for (let f = 0; f < frames; f++) for (let i = 0; i < PARTS - 1; i++) order.push(f * PARTS + i);
      for (let f = 0; f < frames; f++) order.push(f * PARTS + PARTS - 1);
      const value = [], sure = [], doubts = [];
      for (let k = 0; k < order.length / 2; k++) {
        const pair = [at[order[2 * k]], at[order[2 * k + 1]]], ok = !pair.some(isNaN), near = pair.map(x => round(isNaN(x) ? 0 : x));
        const away = pair.map((x, h) => isNaN(x) ? 0 : x - near[h]), gray = near.map(x => GRAY[mod(x, LEVELS)]);
        const other = near.map((x, h) => GRAY[mod(x + (away[h] > 0 ? 1 : -1), LEVELS)]);
        value.push(gray[0] << 4 | gray[1]); sure.push(ok);
        if (ok) [other[0] << 4 | gray[1], gray[0] << 4 | other[1]].forEach((v, h) => { if (Math.abs(away[h]) > 0.2) doubts.push({k, v, far: Math.abs(away[h])}); });
      }
      if (fine) for (let i = 0; i < fine.length; i += 8) { value.push(fine.slice(i, i + 8).reduce((v, b) => v << 1 | b, 0)); sure.push(true); }
      value.length = sure.length = n * this.blocks.size;
      doubts.sort((a, b) => b.far - a.far);
      const out = new Map();
      for (const guess of guesses) for (let c = 0; c < n; c++) {
        if (out.has(c)) continue;
        const others = guess ? doubts.filter(d => d.k % n === c).slice(0, 2 * this.blocks.parity).map(d => [Math.floor(d.k / n), d.v]) : [];
        const mine = value.filter((_, i) => i % n === c), missing = range(mine.length).filter(i => !sure[i * n + c]);
        const got = this.blocks.open(Uint8Array.from(mine), missing, others);
        if (got) out.set(c, got);
      }
      return out;
    }

    // edge times in us -> {blocks: Map of index -> {index, last, data}, rebuilt: flashes rebuilt}
    // level: the sender's clock was taken care of already
    decode(on, off, level = false) {
      const out = new Map(), {base, levels, margin} = this;
      let rebuilt = 0;
      const real = range(on.length).filter(i => off[i] - on[i] > 0.75 * SHORTEST_US);
      if (real.length < 2) return {blocks: out, rebuilt};
      const s = snap(real.map(i => on[i] / this.stepUs), real.map(i => off[i] / this.stepUs), this.fine ? 0.03 : 0.1, level);
      let {whole, away} = s;
      this.spread = s.spread;
      const lit = whole[0].map((a, i) => whole[1][i] - a - base), dark = whole[0].slice(1).map((a, i) => a - whole[1][i] - base);
      const fits = by => {
        let score = 0;
        for (const x of lit) score += (x - by >= 0 && x - by < levels ? 1 : 0) + (x - by === levels - 1 + margin ? 3 : 0);
        for (const x of dark) score += x + by >= 0 && x + by < levels ? 1 : 0;
        return score;
      };
      let shift = 0, most = fits(0);
      for (let r = 1; r <= Math.trunc(2 / this.stepUs); r++) for (const by of [-r, r]) { const f = fits(by); if (f > most) { most = f; shift = by; } }
      whole[1] = whole[1].map(x => x - shift);
      let [places, gone] = this.place(whole);
      const kept = range(places.length).filter(i => places[i] >= 0), only = a => kept.map(i => a[i]);
      whole = whole.map(only); away = away.map(only); places = only(places); gone = only(gone);
      let number = this.number(whole, places, gone);
      if (this.fine) {
        const long = range(places.length).filter(i => places[i] === 0).map(i => whole[1][i] + away[1][i] - whole[0][i] - away[0][i]);
        if (long.length > 3) { const by = round(mean(long) - this.sync); whole[1] = whole[1].map(x => x - by); }
      }
      const last = Math.max(...number);
      if (last < 1) return {blocks: out, rebuilt};
      const unit = this.each * this.group, seen = Math.ceil(last / FLASHES), frames = Math.ceil(seen / unit) * unit, n = frames / this.each;
      const place = whole.map((w, i) => w.map((x, j) => x + away[i][j]));
      let best = new Map();
      for (let early = 0; early <= frames - seen && !best.size; early++) best = this.openBurst(number.map(v => v >= 0 ? v + early * FLASHES : -1), place, frames);
      if (best.size < n && !this.fine) {
        for (const other of this.moves(whole, number, gone)) {
          if (this.openBurst(other, place, frames, [false]).size > best.size) {
            best = this.openBurst(other, place, frames);
            number = other;
            break;
          }
        }
      }
      for (const b of best.values()) out.set(b.index, b);
      if (best.size === n) {
        const good = number.filter(v => v >= 0);
        for (let i = 1; i < good.length; i++) rebuilt += Math.max(good[i] - good[i - 1] - 1, 0);
      }
      return {blocks: out, rebuilt};
    }
  }

  // ---- finer.py
  const DATA = 1008, GROUP = 4, EACH = 3, LEAST = 0.06;

  class Finer extends EdgeCodec {
    constructor(halvings, parity) {
      super();
      const scale = 1 << halvings;
      Object.assign(this, {scale, each: EACH, group: GROUP, coarse: get(0, parity), fine: fineCode(GROUP * EACH * PARTS, DATA), bits: halvings + 1});
      this.step = 1 / scale;
      this.levels = 2 * LEVELS * scale;
      this.margin = 5 * scale;
      this.slack = 3 * scale;
      this.room = GROUP * EACH * PAIRS + GROUP * EACH / 2 + this.bits * DATA / 8;
      this.blocks = new Blocks(parity, Math.floor(this.room / GROUP));
      this.payload = this.blocks.payload;
      this.base = round(SHORTEST_US / TICK_US) * scale;
      this.sync = this.base + this.levels - 1 + this.margin;
      this.stepUs = this.step * TICK_US;
    }
    burst(some) {
      some = range(Math.ceil(some.length / GROUP) * GROUP).map(i => some[i % some.length]);
      const groups = some.length / GROUP, frames = EACH * some.length, stream = new Uint8Array(groups * this.room);
      some.forEach((b, c) => b.forEach((v, i) => { stream[i * some.length + c] = v; }));
      const half = new Uint8Array(frames * PARTS);
      for (let i = 0; i < half.length; i++) { const v = stream[i >> 1]; half[i] = UNGRAY[i % 2 ? v & 15 : v >> 4]; }
      const turn = new Int32Array(frames * PARTS), safe = PARTS - 1;
      for (let f = 0; f < frames; f++) {
        turn.set(half.subarray(f * safe, (f + 1) * safe), f * PARTS);
        turn[f * PARTS + safe] = half[frames * safe + f];
      }
      for (let bit = this.bits - 1; bit >= 0; bit--) {              // the finest one is the first in the stream, and the last here
        for (let g = 0; g < groups; g++) {
          const from = frames * PARTS / 2 + (bit * groups + g) * DATA / 8, data = Uint8Array.from({length: DATA}, (_, i) => stream[from + (i >> 3)] >> 7 - i % 8 & 1);
          this.fine.encode(data).forEach((b, i) => { const k = g * this.fine.bits + i; turn[k] = 2 * turn[k] + b; });
        }
      }
      const out = [];
      for (let f = 0, k = 0; f < frames; f++) {
        let was = this.sync;
        for (let i = 0; i < PARTS; i++, k++) {
          const size = this.base + mod(turn[k] - (k ? turn[k - 1] : 0), this.levels);
          if (i % 2) was = size; else out.push([was, size]);
        }
      }
      return [...out, [this.sync, this.base]];
    }
    toCoarse(whole) { return whole.map(w => w.map(x => round(x / this.scale))); }       // working out what is missing does not need fine steps
    place(whole) {
      const [on, off] = whole, n = on.length, {base, levels, margin, slack} = this, low = Math.floor(-slack / 2), top = levels - 1 + Math.floor(slack / 2);
      let fine = n % FLASHES === 1;
      for (let e = 0; e < n && fine; e++) {
        const lit = off[e] - on[e] - base, long = lit > levels - 1 + Math.floor(margin / 2), dark = e ? on[e] - off[e - 1] - base : 0;
        fine = long === (e % FLASHES === 0) && lit >= low && (long || lit <= top) && dark >= low && dark <= top;
      }
      return fine ? [range(n).map(e => e % FLASHES), new Array(n).fill(0)] : this.coarse.place(this.toCoarse(whole));
    }
    number(whole, places, gone) { return this.coarse.number(this.toCoarse(whole), places, gone); }
    openBurst(number, place, frames) {
      const all = this.seen(number, place, frames), {scale, bits: many} = this, {bits: size, data} = this.fine, none = new Map();
      if (!all) return none;
      const ways = range(2 * scale).map(i => i % 2 ? -(i + 1) / 2 : i / 2);           // the count may start a few steps off
      next: for (const way of ways) {
        const known = [];
        let at = all.seen.map(x => x - way), spread = Math.max(this.spread, LEAST);
        for (let b = 0; b < many; b++) {
          const beliefs = Float64Array.from(at, x => isNaN(x) ? 0 : belief(x, spread));
          for (let i = 0; i < beliefs.length; i += size) {
            const got = this.fine.decode(beliefs.subarray(i, i + size));
            if (!got) continue next;
            known.push(...got.subarray(0, data));
            for (let k = 0; k < size; k++) at[i + k] = (at[i + k] - got[k]) / 2;
          }
          spread = Math.max(spread / 2, LEAST);
        }
        for (const by of all.first ? [0, 1, -1] : range(LEVELS)) {
          const got = this.read(at.map(x => x - by), known, frames, [false]);
          if (got.size) return got;
        }
      }
      return none;
    }
  }

  const made = new Map();
  // step: in ticks of 0.2 us. Below 0: how often Finer halves it
  function get(step, parity) {
    const key = step + "/" + parity;
    if (!made.has(key)) made.set(key, step < 0 ? new Finer(-step, parity) : new EdgeCodec(step, parity));
    return made.get(key);
  }
  return {TICK_US, get, findEdges, match, EdgeFix, FineCode, sweep, crc32, argmax, round, EXP, LOG, mul};
}
if (typeof module !== "undefined") module.exports = edgecodeModule;
