// Two Picos: one sends, one listens. A port of the code in software/oneway.py, which explains how it works.
// edge: what edgecodeModule() returns
function onewayModule(edge) {
  "use strict";
  const SETTINGS = {safe: 5, quick: 2, fast: 0, faster: -1, fastest: -2}, NAMES = Object.keys(SETTINGS), KINDS = ["text", "file", "picture"];
  const ROUNDS = 3, PER_BURST = 3, REPAIR = 24, HEAD = 8, TRAINING = 8, PAUSE = 5000;
  const WIDEST = 2e-4, CYCLE_US = 1 / 125, LONG = 0x7FFF, MOST_RUNS = 6000, FORGET = 64, MOST_BLOCKS = (1 << 14) - 1;
  const MOST_FLASHES = 850, VARIED = 5, PATIENCE = 6, MOST_US = 250000;              // no burst is that long
  const code = setting => edge.get(SETTINGS[setting], REPAIR), room = setting => code(setting).payload - HEAD;
  const join = list => { const out = new Uint8Array(list.reduce((n, a) => n + a.length, 0)); let at = 0; for (const a of list) { out.set(a, at); at += a.length; } return out; };
  const count = (a, test) => a.reduce((n, x) => n + (test(x) ? 1 : 0), 0);

  // ---- sending
  const randomBytes = n => crypto.getRandomValues(new Uint8Array(n));
  const perBurst = setting => Math.max(PER_BURST, code(setting).group), trained = k => k.fine || k.step < 4;
  function howMany(size, setting = "safe", rounds = ROUNDS) {       // bursts that a message of this many bytes takes
    return (trained(code(setting)) ? TRAINING : 0) + rounds * Math.ceil(Math.max(1, Math.ceil(size / room(setting))) / perBurst(setting));
  }
  // gives {what, pulses, us} for every burst. what: "training" or "message"
  function* plan(message, number, setting = "safe", rounds = ROUNDS, kind = "text", random = randomBytes) {
    const k = code(setting), size = room(setting), per = perBurst(setting);
    const burst = (what, codec, some) => {
      const steps = codec.burst(some), pulses = codec.pulses(steps), last = pulses[pulses.length - 1];
      last[1] = last[0] + PAUSE;
      return {what, pulses, us: codec.airUs(steps) + PAUSE * edge.TICK_US};
    };
    if (trained(k)) {
      const slow = code("safe");
      for (let i = 0; i < TRAINING; i++) {
        const data = new Uint8Array(slow.payload);
        data[4] = NAMES.indexOf(setting);                           // "a message of 0 blocks", and the setting to expect
        data.set(random(slow.payload - HEAD), HEAD);
        yield burst("training", slow, [slow.blocks.make(i, true, data)]);
      }
    }
    const total = Math.max(1, Math.ceil(message.length / size)), head = new DataView(new ArrayBuffer(HEAD)), made = [];
    if (total > MOST_BLOCKS) throw new RangeError("too long for one message");
    head.setUint16(0, number); head.setUint16(2, KINDS.indexOf(kind) << 14 | total); head.setUint32(4, edge.crc32(message));
    for (let r = 0; r < rounds; r++) for (let i = 0; i < total; i += per) {
      for (let j = i; j < Math.min(i + per, total); j++) made[j] ||= k.blocks.make(j, j === total - 1, [...new Uint8Array(head.buffer), ...message.subarray(j * size, (j + 1) * size)]);
      yield burst("message", k, made.slice(i, i + per));
    }
  }

  // ---- receiving
  // -> [by how much the sender's clock looks slow, how well the edges line up, 0 to 1]. before: what it was for the last burst
  function clockRatio(on, off, stepUs, before = null) {
    const t0 = on[0], span = off[off.length - 1] - t0, most = WIDEST * span / stepUs;
    if (most < 0.25) return [0, 1];
    const n = 2 * Math.ceil(4 * most) + 1, by = 2 * most / (n - 1);
    const sizes = (first, by, n) => {
      const [a, b] = [on, off].map(t => edge.sweep(t.map(x => (x - t0) / stepUs), t.map(x => (x - t0) / span), first, by, n));
      return Array.from({length: n}, (_, k) => Math.hypot(a[0][k], a[1][k]) + Math.hypot(b[0][k], b[1][k]));
    };
    const [from, apart, many] = before === null ? [-most, by, n] : [before * span / stepUs - 1, 0.25, 9];
    const first = from + apart * edge.argmax(sizes(from, apart, many)) - 0.25, near = sizes(first, 0.025, 21), k = edge.argmax(near);
    const together = near[k] / (on.length + off.length);
    if (before !== null && together < 0.75) return clockRatio(on, off, stepUs);        // above that, no other ratio can be as good
    return [(first + 0.025 * k) * stepUs / span, together];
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
      Object.assign(this, {onMessage, onBlock, runs: [], open: new Map(), done: [], known: [], new: 0, taught: false, failed: 0, told: null, like: "safe", clock: null});
      this.fix = new edge.EdgeFix();
      this.stats = {bursts: 0, unread: 0, blocks: 0, flashes: 0};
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
      if (this.failed >= PATIENCE) return false;
      let others = NAMES.slice(1);
      others = [...others.filter(s => s === this.like), ...others.filter(s => s !== this.like)];
      if (this.told && this.failed < 2) others = [this.told];       // the training said what was coming. Trying everything takes long
      if (!this.taught && this.new >= 4) this.learn();
      if (others.some(s => this.attempt(s, on, off))) return true;
      if (this.new < 4) return false;
      this.learn();                                                 // the laser may have been moved since, and then it switches differently
      return others.some(s => this.attempt(s, on, off));
    }
    learn() {
      this.fix = new edge.EdgeFix().learn(this.known.slice(-Math.min(this.new, 12)));
      this.taught = true;
      this.new = 0;
    }
    attempt(setting, on, off) {
      const k = code(setting), [a, b] = setting === "safe" ? [on, off] : this.fix.apply(on, off);
      const [clock, together] = clockRatio(a, b, k.stepUs, this.clock);
      if (k.step > 1 && together < 0.25) return false;
      const right = t => a[0] + (t - a[0]) * (1 - clock);
      const got = [...k.decode(a.map(right), b.map(right), true).blocks.values()].filter(v => v.data.length >= HEAD).sort((x, y) => x.index - y.index);
      if (!got.length) return false;
      this.clock = clock;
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
      if (run && run[0].length > 0.9 * burst.length) { this.known = [...this.known, run].slice(-12); this.new++; }
    }
    block(index, last, data) {
      const head = new DataView(data.buffer, data.byteOffset), number = head.getUint16(0), total = head.getUint16(2) & MOST_BLOCKS, kind = KINDS[head.getUint16(2) >> 14], check = head.getUint32(4);
      if (!total && data[4] > 0 && data[4] < NAMES.length) this.told = this.like = NAMES[data[4]];
      if (!total || !kind || index >= total || last !== (index === total - 1)) return;        // training, or not one of ours
      this.stats.blocks++;
      const key = [number, total, check, kind].join();
      if (this.done.includes(key)) return;
      if (!this.open.has(key)) this.open.set(key, {parts: new Map(), since: performance.now()});
      const m = this.open.get(key);
      if (m.parts.has(index)) return;
      m.parts.set(index, data.slice(HEAD));
      if (m.parts.size === total) {
        const whole = join(Array.from({length: total}, (_, i) => m.parts.get(i)));
        this.open.delete(key);
        if (edge.crc32(whole) !== check) return;
        this.done = [...this.done, key].slice(-FORGET);
        this.onBlock(number, total, m.parts, kind);
        this.onMessage(whole, {number, kind, blocks: total, clock: this.clock, seconds: (performance.now() - m.since) / 1000});
      } else {
        this.onBlock(number, total, m.parts, kind);
        while (this.open.size > 4) this.open.delete(this.open.keys().next().value);
      }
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
  return {SETTINGS, KINDS, ROUNDS, code, room, howMany, plan, clockRatio, edges, Listener, textSoFar};
}
if (typeof module !== "undefined") module.exports = onewayModule;
