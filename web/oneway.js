// Two Picos: one sends, one listens. A port of the code in software/oneway.py and spare.py, which explain how it works.
// edge: what edgecodeModule() returns
function onewayModule(edge) {
  "use strict";
  const SETTINGS = {safe: 5, quick: 2, fast: 0, faster: -1, fastest: -2}, NAMES = Object.keys(SETTINGS), AUTO = "auto", FIRST = "faster", SHORT = 30, KINDS = ["text", "file", "picture"];
  const ROUNDS = 3, PER_BURST = 3, REPAIR = 24, HEAD = 8, TRAINING = 8, AFRESH = 250, PAUSE = 5000, GROUP = 85, SPARES = 2 * GROUP;
  const WIDEST = 2e-4, CYCLE_US = 1 / 125, LONG = 0x7FFF, MOST_RUNS = 6000, FORGET = 64, MOST_BLOCKS = (1 << 14) - 1;
  const MOST_FLASHES = 850, VARIED = 5, PATIENCE = 6, MOST_US = 250000;              // no burst is that long
  const code = setting => edge.get(SETTINGS[setting], REPAIR), room = setting => code(setting === AUTO ? "safe" : setting).payload - HEAD;
  const join = list => { const out = new Uint8Array(list.reduce((n, a) => n + a.length, 0)); let at = 0; for (const a of list) { out.set(a, at); at += a.length; } return out; };
  const count = (a, test) => a.reduce((n, x) => n + (test(x) ? 1 : 0), 0);

  // ---- spare parts: any of them can stand in for any part of its group that went missing
  const groups = total => Math.ceil(total / GROUP), mostSpares = total => groups(total) * SPARES;
  const weight = (r, c) => edge.EXP[255 - edge.LOG[GROUP + r ^ c]];     // how much of part c of a group goes into its spare r
  function mix(into, much, data) {                                  // into += much * data, in GF(256)
    if (!much) return;
    const l = edge.LOG[much];
    for (let i = 0; i < data.length; i++) if (data[i]) into[i] ^= edge.EXP[edge.LOG[data[i]] + l];
  }
  function spare(parts, number) {                                   // parts: all of them, the last one may be shorter
    const n = groups(parts.length), r = Math.floor(number / n), out = new Uint8Array(parts[0].length);
    for (let i = number % n, c = 0; i < parts.length; i += n, c++) mix(out, weight(r, c), parts[i]);
    return out;
  }
  class Holes {                                                     // collects the spares of one message, and fills holes as soon as it can
    constructor(total) {
      this.total = total; this.n = groups(total);
      this.spares = Array.from({length: this.n}, () => new Map());
      this.left = this.spares.map((_, g) => Math.ceil((total - g) / this.n));                 // parts still missing in each group
    }
    have(part) { this.left[part % this.n]--; }
    add(number, data) {
      const g = number % this.n, r = Math.floor(number / this.n);
      if (this.left[g] && !this.spares[g].has(r)) this.spares[g].set(r, data);
    }
    share() { return 1 - this.left.reduce((t, left, g) => t + Math.max(0, left - this.spares[g].size), 0) / this.total; }
    fill(g, parts) {                                                // -> [number, data] of every part that was missing in this group, padded with zeros
      const rows = [...this.spares[g].keys()].sort((a, b) => a - b).slice(0, this.left[g]), gone = [];
      if (!rows.length || rows.length < this.left[g]) return [];
      const right = rows.map(r => this.spares[g].get(r).slice());
      for (let i = g, c = 0; i < this.total; i += this.n, c++) {
        if (parts.has(i)) rows.forEach((r, k) => mix(right[k], weight(r, c), parts.get(i))); else gone.push(c);
      }
      const table = rows.map(r => Uint8Array.from(gone, c => weight(r, c)));
      for (let k = 0; k < rows.length; k++) {                       // no step can be 0 in a table like this
        const by = edge.EXP[255 - edge.LOG[table[k][k]]];
        for (const side of [table, right]) side[k] = side[k].map(x => edge.mul(x, by));
        for (let j = 0; j < rows.length; j++) if (j !== k) { const much = table[j][k]; mix(table[j], much, table[k]); mix(right[j], much, right[k]); }
      }
      this.spares[g] = new Map();
      this.left[g] = 0;
      return gone.map((c, k) => [g + c * this.n, right[k]]);
    }
  }

  // ---- sending
  const randomBytes = n => crypto.getRandomValues(new Uint8Array(n));
  const perBurst = setting => Math.max(PER_BURST, code(setting).group), trained = k => k.fine || k.step < 4;
  function turns(total, times) {                                    // -> [number of the first block, blocks] of each round: the message itself, then as many spares, and when those run out the message again
    const all = Math.min(total + mostSpares(total), 1 << 15), out = [];
    for (let left = times * total, at = 0; left > 0;) {
      const n = Math.min(left, total, all - at);
      out.push([at, n]);
      left -= n; at = (at + n) % all;
    }
    return out;
  }
  // -> [setting, number of the first block, blocks] of each round, for a message of this many blocks
  function rounds(total, setting, times) {
    const auto = setting === AUTO, out = turns(total, times).map(([first, n], i) =>
      [auto ? i === 0 && total >= SHORT && times > 1 ? FIRST : "safe" : setting, total === 1 ? 0 : first, n]);       // the spares of a single part would all be the same, so it is sent again
    if (out[0][0] !== out[out.length - 1][0]) out.push(["safe", 0, Math.max(0, Math.floor(0.42 * total) - 10)]);      // light that the fast try saved
    return out;
  }
  function howMany(size, setting = "safe", times = ROUNDS) {        // bursts that a message of this many bytes takes
    const many = {};
    for (const [s, , n] of rounds(Math.max(1, Math.ceil(size / room(setting))), setting, times)) many[s] = (many[s] || 0) + Math.ceil(n / perBurst(s));
    return Object.entries(many).reduce((t, [s, n]) => t + n + (trained(code(s)) ? TRAINING * Math.ceil(n / AFRESH) : 0), 0);
  }
  // gives {what, pulses, us} for every burst. what: "training" or "message"
  function* plan(message, number, setting = "safe", times = ROUNDS, kind = "text", random = randomBytes) {
    const size = room(setting);
    const burst = (what, codec, some) => {
      const steps = codec.burst(some), pulses = codec.pulses(steps), last = pulses[pulses.length - 1];
      last[1] = last[0] + PAUSE;
      return {what, pulses, us: codec.airUs(steps) + PAUSE * edge.TICK_US};
    };
    function* training(s) {
      const slow = code("safe");
      for (let i = 0; i < TRAINING; i++) {
        const data = new Uint8Array(slow.payload);
        data[4] = NAMES.indexOf(s);                           // "a message of 0 blocks", and the setting to expect
        data.set(random(slow.payload - HEAD), HEAD);
        yield burst("training", slow, [slow.blocks.make(i, true, data)]);
      }
    }
    const total = Math.max(1, Math.ceil(message.length / size)), head = new DataView(new ArrayBuffer(HEAD));
    if (total > MOST_BLOCKS) throw new RangeError("too long for one message");
    head.setUint16(0, number); head.setUint16(2, KINDS.indexOf(kind) << 14 | total); head.setUint32(4, edge.crc32(message));
    const parts = Array.from({length: total}, (_, i) => message.subarray(i * size, (i + 1) * size));
    const sent = {};
    for (const [s, first, n] of rounds(total, setting, times)) {
      const k = code(s), per = perBurst(s);
      for (let i = first; i < first + n; i += per) {
        sent[s] = (sent[s] || 0) + 1;
        if (sent[s] % AFRESH === 1 && trained(k)) yield* training(s);       // somebody may have bumped the laser
        const some = Array.from({length: Math.min(per, first + n - i)}, (_, j) => i + j);
        yield burst("message", k, some.map(j => k.blocks.make(j, j === total - 1, [...new Uint8Array(head.buffer), ...j < total ? parts[j] : spare(parts, j - total)])));
      }
    }
  }

  // ---- receiving
  // -> [by how much the sender's clock looks slow, how well the edges line up, 0 to 1]
  function clockRatio(on, off, stepUs) {
    const t0 = on[0], span = off[off.length - 1] - t0, most = WIDEST * span / stepUs;
    if (most < 0.25) return [0, 1];
    const steps = [on, off].map(t => t.map(x => (x - t0) / stepUs)), shares = [on, off].map(t => t.map(x => (x - t0) / span));
    const best = (shares, first, by, n) => {                        // -> [which of n ratios lines the edges up best, how well]
      const [a, b] = steps.map((t, i) => edge.sweep(t, shares[i], first, by, n));
      let k = 0, most = -1;
      for (let i = 0; i < n; i++) { const size = Math.hypot(a[0][i], a[1][i]) + Math.hypot(b[0][i], b[1][i]); if (size > most) { most = size; k = i; } }
      return [k, most];
    };
    const n = 2 ** Math.ceil(Math.log2(16 * most + 16)), k = Math.floor(4 * most) + 1;
    const first = (best(shares.map(s => s.map(x => edge.round(x * n) / n)), -k / 4, 0.25, 2 * k + 1)[0] - k) / 4 - 0.25;
    const [near, size] = best(shares, first, 0.025, 21);
    return [(first + 0.025 * near) * stepUs / span, size / (on.length + off.length)];
  }

  // light and dark times of one burst, light first -> [times the light came on, times it went off] in us
  function edges(runs) {
    const lit = runs.map(r => r >> 15 === 1), us = runs.map((r, i) => (2 * (r & LONG) + (lit[i] ? 3 : 4)) * CYCLE_US), t = [0];
    for (const u of us) t.push(t[t.length - 1] + u);
    if (us.every(u => u > 2) && lit.every((l, i) => l === (i % 2 === 0))) return [t.slice(0, -1).filter((_, i) => lit[i]), t.slice(1).filter((_, i) => lit[i])];
    // the light flickers near the threshold: look at the recording as a whole, as with one Pico
    const rate = 25, at = t.map(x => edge.round(x * rate)), x = new Uint8Array(at[at.length - 1]);
    lit.forEach((l, i) => { if (l) x.fill(1, at[i], at[i + 1]); });
    return edge.findEdges(x, rate);
  }

  function percentile(sorted, p) {
    const at = (sorted.length - 1) * p / 100, i = Math.floor(at);
    return sorted[i] + (at - i) * ((sorted[i + 1] ?? sorted[i]) - sorted[i]);
  }

  class Listener {
    // onBlock(number, total, blocks so far as a Map, kind). onMessage(bytes, stats), once for every message that arrived whole
    constructor(onMessage, onBlock = () => {}) {
      Object.assign(this, {onMessage, onBlock, runs: [], open: new Map(), done: [], known: [], new: 0, since: 0, lesson: TRAINING, taught: false, failed: 0, told: null, like: "safe", clock: null, share: 0});      // share: how much of what the whole message takes is there, 0 to 1
      this.fix = new edge.EdgeFix();
      this.stats = {bursts: 0, unread: 0, blocks: 0, flashes: 0, messages: 0};
    }
    take(kind, value) {
      if (kind === "runs") this.add(value);
      else if (kind === "quiet") this.burst();
      else if (kind === "lost") this.runs = [];
    }
    add(more) {
      for (const r of more) {                                       // cut the stream at every long dark or long light
        if ((r & LONG) * 2 * CYCLE_US >= 500) this.burst(); else this.runs.push(r);
      }
      if (this.runs.length > MOST_RUNS) this.burst();
    }
    burst() {
      let runs = this.runs;
      this.runs = [];
      if (runs.length && !(runs[0] >> 15)) runs = runs.slice(1);
      if (runs.length && !(runs[runs.length - 1] >> 15)) runs = runs.slice(0, -1);
      if (runs.length < 20 || runs.reduce((t, r) => t + 2 * (r & LONG), 0) * CYCLE_US > MOST_US) return;
      const [on, off] = edges(runs), lit = on.map((t, i) => off[i] - t), dark = on.slice(1).map((t, i) => t - off[i]);
      const sorted = Float64Array.from(lit).sort();
      if (on.length < 10 || on.length > MOST_FLASHES || percentile(sorted, 98.5) - percentile(sorted, 1.5) < VARIED || count(lit, x => x > 8 && x < 33) / lit.length < 0.6 || count(dark, x => x > 8) / dark.length < 0.6) return;
      this.stats.bursts++;
      this.stats.flashes += on.length;
      this.failed = this.read(on, off, lit) ? 0 : this.failed + 1;
      if (this.failed) this.stats.unread++;
    }
    read(on, off, lit) {
      if (count(lit, x => x > 26.5 && x < 32) >= 3) return this.attempt("safe", on, off);       // only the safe setting has flashes this long
      let others = NAMES.slice(1);
      others = [...others.filter(s => s === this.like), ...others.filter(s => s !== this.like)];
      if (this.failed >= PATIENCE) {                                // a lamp, or a laser that was bumped for a moment: only the likely setting is tried, and every 3rd time another one
        const n = this.failed - PATIENCE, likely = this.told || others[0];
        return this.attempt(likely, on, off) || n % 3 === 2 && this.attempt(others.filter(s => s !== likely)[Math.floor(n / 3) % 3], on, off);
      }
      if (this.told && this.failed < 2) others = [this.told];       // the training said what was coming. Trying everything takes long
      if (!this.taught && this.new >= 4) this.learn();
      if (others.some(s => this.attempt(s, on, off))) return true;
      if (this.new < 4) return false;
      this.learn();                                                 // the laser may have been moved since, and then it switches differently
      return others.some(s => this.attempt(s, on, off));
    }
    learn() {
      const some = this.since >= 4 ? this.since : this.new;          // since the last training began. Older ones only if most of that was lost
      this.fix = new edge.EdgeFix().learn(this.known.slice(-Math.min(some, 12)));
      this.taught = true;
      this.new = 0;
    }
    attempt(setting, on, off) {
      const k = code(setting), [a, b] = setting === "safe" ? [on, off] : this.fix.apply(on, off);
      const [clock, together] = clockRatio(a, b, k.stepUs);
      if (k.step > 1 && together < 0.25) return false;
      const right = t => a[0] + (t - a[0]) * (1 - clock);
      const got = [...k.decode(a.map(right), b.map(right), true).blocks.values()].filter(v => v.data.length >= HEAD).sort((x, y) => x.index - y.index);
      if (!got.length) return false;
      this.clock = clock;
      const which = (got[0].data[2] << 8 | got[0].data[3]) & MOST_BLOCKS ? TRAINING : got[0].index;
      if (which < TRAINING && which <= this.lesson) this.since = 0; // a new training. The laser may have been moved since the last one
      this.lesson = which;
      if (setting !== "safe") {
        this.like = setting;
        this.told = this.told && setting;                           // its training may have been missed
      } else if (got.length === 1 || this.known.length < 12) this.teach(k, got, on, off, clock);
      for (const v of got) this.block(v.index, v.last, v.data);
      return true;
    }
    teach(k, got, on, off, clock) {                                 // a burst that has been read shows how the laser switches
      const burst = k.burst(got.map(v => k.blocks.make(v.index, v.last, v.data))), sent = k.times(burst).map(t => t.map(x => x * (1 + clock)));
      const run = edge.match(on, off, ...sent);
      if (run && run[0].length > 0.9 * burst.length) { this.known = [...this.known, run].slice(-12); this.new++; this.since++; }
    }
    block(index, last, data) {
      const head = new DataView(data.buffer, data.byteOffset), number = head.getUint16(0), total = head.getUint16(2) & MOST_BLOCKS, kind = KINDS[head.getUint16(2) >> 14], check = head.getUint32(4);
      if (!total && data[4] > 0 && data[4] < NAMES.length) this.told = this.like = NAMES[data[4]];
      if (!total || !kind || index >= total + mostSpares(total) || last !== (index === total - 1)) return;        // training, or not one of ours
      this.stats.blocks++;
      const key = [number, total, check, kind].join();
      if (this.done.includes(key)) return;
      data = data.slice(HEAD);
      let m = this.open.get(key);
      const size = index === total - 1 ? null : data.length;        // parts are as long as each other, only the last may be shorter
      if (m && ((m.size || size) !== (size || m.size) || Math.max(m.most, data.length) > (m.size || size || data.length + m.most))) m = null;      // sent again with another setting, so the old parts do not fit
      if (!m) this.open.set(key, m = {parts: new Map(), holes: new Holes(total), end: null, since: performance.now(), size: null, most: 0});
      m.size ||= size; m.most = Math.max(m.most, data.length);
      const {parts, holes} = m;
      let filled = [];
      if (parts.has(index)) return;
      if (index === total - 1 && m.end) { parts.set(index, data); m.end = null; }       // worked out from spares before, but this one shows its length
      else {
        if (index < total) { parts.set(index, data); holes.have(index); } else holes.add(index - total, data);
        filled = holes.fill((index < total ? index : index - total) % holes.n, parts);
      }
      this.share = holes.share();
      for (const [i, part] of filled) if (i === total - 1) m.end = part; else parts.set(i, part);       // the length of the last one is only known once everything is there
      const ends = m.end && parts.size === total - 1 ? this.ends(parts, m.end, check) : [parts.get(total - 1)];
      if (parts.size + (m.end ? 1 : 0) === total && ends.length < 2) {      // if more than one length fits, it waits for the last part itself
        this.open.delete(key);
        const whole = join([...Array.from({length: total - 1}, (_, i) => parts.get(i)), ...ends]);
        if (edge.crc32(whole) !== check) return;
        parts.set(total - 1, ends[0]);
        this.done = [...this.done, key].slice(-FORGET);
        this.stats.messages++;
        this.onBlock(number, total, parts, kind);
        this.onMessage(whole, {number, kind, blocks: total, clock: this.clock, seconds: (performance.now() - m.since) / 1000});
      } else {
        this.onBlock(number, total, parts, kind);
        while (this.open.size > 4) this.open.delete(this.open.keys().next().value);
      }
    }
    ends(parts, end, check) {                                       // a last part that came out of spares has zeros after it -> what it can be without them. The check of the whole message tells
      const before = edge.crc32(join(Array.from({length: parts.size}, (_, i) => parts.get(i)))), out = [];
      for (let size = end.findLastIndex(x => x) + 1; size <= end.length; size++) if (edge.crc32(end.subarray(0, size), before) === check) out.push(end.slice(0, size));
      return out;
    }
  }

  // ---- what to show of a message that is still arriving: text, with null wherever something is missing
  function readable(data) {                                         // a letter or emoji cut in half at either end waits for its other half
    let a = 0, z = data.length;
    while (a < z && (data[a] & 0xC0) === 0x80) a++;
    for (let n = 1; n <= Math.min(3, z - a); n++) {
      const first = data[data.length - n];
      if ((first & 0xC0) === 0x80) continue;
      if (n < (first < 0x80 ? 1 : first < 0xE0 ? 2 : first < 0xF0 ? 3 : 4)) z -= n;
      break;
    }
    return new TextDecoder("utf-8", {ignoreBOM: true}).decode(data.subarray(a, z));
  }
  function textSoFar(parts, total, over) {                          // over: nothing more is coming, so show that the end is missing too
    const out = [];
    let bytes = [];
    const close = () => { if (bytes.length) out.push(readable(Uint8Array.from(bytes))); bytes = []; };
    for (let i = 0; i < total; i++) {
      if (parts.has(i)) bytes.push(...parts.get(i));
      else { close(); if (out[out.length - 1] !== null) out.push(null); }
    }
    close();
    if (!over && out[out.length - 1] === null) out.pop();
    return out;
  }
  return {SETTINGS, AUTO, KINDS, ROUNDS, code, room, howMany, plan, clockRatio, edges, Listener, textSoFar};
}
if (typeof module !== "undefined") module.exports = onewayModule;
