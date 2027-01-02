// Two Picos: one sends, one listens. A port of the code in software/oneway.py, which explains how it works.
// edge: what edgecodeModule() returns
function onewayModule(edge) {
  "use strict";
  const SETTINGS = {safe: 5, quick: 2, fast: 0}, ROUNDS = 3, PER_BURST = 3, REPAIR = 24, HEAD = 8, TRAINING = 8, PAUSE = 5000;
  const WIDEST = 2e-4, CYCLE_US = 1 / 125, LONG = 0x7FFF, MOST_RUNS = 6000, FORGET = 64, MOST_US = 250000;    // no burst is that long
  const code = setting => edge.get(SETTINGS[setting], REPAIR), room = setting => code(setting).payload - HEAD;
  const count = (a, test) => a.reduce((n, x) => n + (test(x) ? 1 : 0), 0);

  // ---- sending
  const randomBytes = n => crypto.getRandomValues(new Uint8Array(n));
  // -> list of {kind, pulses, us}. kind: "training" or "message"
  function bursts(message, number, setting = "safe", rounds = ROUNDS, random = randomBytes) {
    const k = code(setting), size = room(setting), out = [];
    const add = (kind, codec, some) => {
      const burst = codec.burst(some), pulses = codec.pulses(burst), last = pulses[pulses.length - 1];
      last[1] = last[0] + PAUSE;
      out.push({kind, pulses, us: codec.airUs(burst) + PAUSE * edge.TICK_US});
    };
    if (k.fine || k.step < 4) {
      const slow = code("safe");
      for (let i = 0; i < TRAINING; i++) {
        const data = new Uint8Array(slow.payload);
        data.set(random(slow.payload - HEAD), HEAD);
        add("training", slow, [slow.blocks.make(i, true, data)]);
      }
    }
    const total = Math.max(1, Math.ceil(message.length / size)), head = new DataView(new ArrayBuffer(HEAD)), made = [];
    head.setUint16(0, number); head.setUint16(2, total); head.setUint32(4, edge.crc32(message));
    for (let i = 0; i < total; i++) made.push(k.blocks.make(i, i === total - 1, [...new Uint8Array(head.buffer), ...message.subarray(i * size, (i + 1) * size)]));
    for (let r = 0; r < rounds; r++) for (let i = 0; i < made.length; i += PER_BURST) add("message", k, made.slice(i, i + PER_BURST));
    return out;
  }

  // ---- receiving
  // -> [by how much the sender's clock looks slow, how well the edges line up, 0 to 1]
  function clockRatio(on, off, stepUs) {
    const t0 = on[0], span = off[off.length - 1] - t0, most = WIDEST * span / stepUs;
    if (most < 0.25) return [0, 1];
    const n = 2 * Math.ceil(4 * most) + 1, by = 2 * most / (n - 1);
    const sizes = (first, by, n) => {
      const [a, b] = [on, off].map(t => edge.sweep(t.map(x => (x - t0) / stepUs), t.map(x => (x - t0) / span), first, by, n));
      return Array.from({length: n}, (_, k) => Math.hypot(a[0][k], a[1][k]) + Math.hypot(b[0][k], b[1][k]));
    };
    const first = -most + by * edge.argmax(sizes(-most, by, n)) - 0.25, near = sizes(first, 0.025, 21), k = edge.argmax(near);
    return [(first + 0.025 * k) * stepUs / span, near[k] / (on.length + off.length)];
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

  class Listener {
    // onBlock(number, total, blocks so far as a Map). onMessage(bytes, stats), once for every message that arrived whole
    constructor(onMessage, onBlock = () => {}) {
      Object.assign(this, {onMessage, onBlock, runs: [], open: new Map(), done: [], known: [], taught: false, like: "safe", clock: null});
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
      if (on.length < 10 || count(lit, x => x > 8 && x < 33) / lit.length < 0.6 || count(dark, x => x > 8) / dark.length < 0.6) return;
      this.stats.bursts++;
      this.stats.flashes += on.length;
      if (!this.read(on, off, lit)) this.stats.unread++;
    }
    read(on, off, lit) {
      if (count(lit, x => x > 26.5 && x < 32) >= 3) return this.attempt("safe", on, off);       // only the safe setting has flashes this long
      const others = this.like === "fast" ? ["fast", "quick"] : ["quick", "fast"];
      if (!this.taught && this.known.length >= 4) {
        this.fix = new edge.EdgeFix().learn(this.known.slice(-12));
        this.taught = true;
      }
      return others.some(s => this.attempt(s, on, off));
    }
    attempt(setting, on, off) {
      const k = code(setting), [a, b] = setting === "safe" ? [on, off] : this.fix.apply(on, off);
      const [clock, together] = clockRatio(a, b, k.stepUs);
      if (k.step > 1 && together < 0.25) return false;
      const right = t => a[0] + (t - a[0]) * (1 - clock);
      const got = [...k.decode(a.map(right), b.map(right)).blocks.values()].filter(v => v.data.length >= HEAD).sort((x, y) => x.index - y.index);
      if (!got.length) return false;
      this.clock = clock;
      if (setting !== "safe") this.like = setting;
      else if (this.known.length < 40) this.teach(k, got, on, off, clock);
      for (const v of got) this.block(v.index, v.last, v.data);
      return true;
    }
    teach(k, got, on, off, clock) {                                 // a burst that has been read shows how the laser switches
      const burst = k.burst(got.map(v => k.blocks.make(v.index, v.last, v.data))), sent = k.times(burst).map(t => t.map(x => x * (1 + clock)));
      const run = edge.match(on, off, ...sent);
      if (run && run[0].length > 0.9 * burst.length) this.known.push(run);
    }
    block(index, last, data) {
      const head = new DataView(data.buffer, data.byteOffset), number = head.getUint16(0), total = head.getUint16(2), check = head.getUint32(4);
      if (!total || index >= total || last !== (index === total - 1)) return;        // training, or not one of ours
      this.stats.blocks++;
      const key = [number, total, check].join();
      if (this.done.includes(key)) return;
      if (!this.open.has(key)) this.open.set(key, {parts: new Map(), since: performance.now()});
      const m = this.open.get(key);
      if (m.parts.has(index)) return;
      m.parts.set(index, data.slice(HEAD));
      if (m.parts.size === total) {
        const whole = Uint8Array.from(Array.from({length: total}, (_, i) => [...m.parts.get(i)]).flat());
        this.open.delete(key);
        if (edge.crc32(whole) !== check) return;
        this.done = [...this.done, key].slice(-FORGET);
        this.onBlock(number, total, m.parts);
        this.onMessage(whole, {number, blocks: total, clock: this.clock, seconds: (performance.now() - m.since) / 1000});
      } else {
        this.onBlock(number, total, m.parts);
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
  return {SETTINGS, ROUNDS, code, room, bursts, clockRatio, edges, Listener, textSoFar};
}
if (typeof module !== "undefined") module.exports = onewayModule;
