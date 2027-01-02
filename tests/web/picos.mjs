// Two Picos for the page to talk to, without hardware: pretend ones, or the emulated ones of tests/emulator/two.ts.
// Either way the page gets them through a stand-in for the browser's Web Serial, and everything after that is the page's own code.
import http from "http";
import net from "net";

const LONG = 0x7FFF, gauss = () => Math.sqrt(-2 * Math.log(1 - Math.random())) * Math.cos(2 * Math.PI * Math.random());

// Pretend Picos. They answer as software/pico/main.py does, and the light between them can lose flashes or be blocked
class Air {
  constructor() { Object.assign(this, {loss: 0, wobble: 0.03, ppm: 60, card: () => false, free: 0, edge: 0, lit: 0, sent: 0, runs: [], listening: null}); }
  volts() { return performance.now() < this.lit && !this.card(0) ? 3280 : 10; }
  shine(words, tick) {                                        // one burst, in real time. -> when the one before it ends
    const now = performance.now(), start = Math.max(now, this.free), n = this.sent++;
    let t = start * 1000;
    const edges = [];
    for (const w of words) {
      const on = (w & 0xFFFF) + 3, period = (w >>> 16) + on + 4;
      if (Math.random() >= this.loss && !this.card(n)) edges.push(t, t + on * tick);
      t += period * tick;
    }
    this.free = t / 1000;
    setTimeout(() => this.arrive(edges), this.free - now);
    return start - now;
  }
  arrive(edges) {
    edges.forEach((t, i) => {                           // it looks every 2 cycles, counted from the edge before
      const at = (t * (1 + this.ppm * 1e-6) + this.wobble * gauss()) * 125, least = i % 2 ? 3 : 4, k = Math.max(0, Math.ceil((at - this.edge - least) / 2));
      this.edge += 2 * k + least;
      this.runs.push(Math.min(k, LONG) | (i % 2 ? 0x8000 : 0));
    });
    if (!this.listening) { this.runs = []; return; }
    while (this.runs.length) this.listening("F" + Buffer.from(Uint16Array.from(this.runs.splice(0, 510)).buffer).toString("base64"));
    this.listening("Q");
  }
}
// mode: "" works, "silent" says nothing, "bare" is MicroPython with no program on it
function pretend(air, say, w) {
  let text = "", timer = null, held = null;
  const stop = () => { if (timer) { clearInterval(timer); timer = air.listening = null; say("L"); } };
  return function take(data) {
    const left = (w.blinking || 0) - performance.now();          // it reads nothing while it blinks
    if (held !== null) { held += data; return; }
    if (left > 0) { held = data + ""; setTimeout(() => { const all = held; held = null; take(all); }, left + 1); return; }
    text += data;
    const lines = text.split("\n");
    text = lines.pop();
    for (const line of lines.map(l => l.trim())) {
      if (w.mode === "silent") continue;
      if (w.mode === "bare") { if (line.includes("\x04")) say("MPY: soft reboot"); say(">>> " + line); continue; }
      stop();
      if (line === "?") say("READY");
      else if (line === "N") { if (w.version !== 1) say("N" + (w.version || 4)); }
      else if (line === "B") { w.blinks = (w.blinks || 0) + 1; say("B"); w.blinking = performance.now() + 1440; }
      else if (line[0] === "T") {
        const b = Buffer.from(line.slice(5), "base64");
        if (!(w.version === 3 ? "0" : "012").includes(line[1]) || b.length !== 4 * parseInt(line.slice(2, 5), 16)) { say("E part of the burst is missing"); continue; }
        setTimeout(() => say("T"), air.shine(Array.from({length: b.length / 4}, (_, i) => b.readUInt32LE(4 * i)), 0.2 / 2 ** line[1]));
      } else if (line[0] === "S") {           // 12 flashes of 13 ms, and the answer comes after them
        const from = Math.max(performance.now(), w.busy || 0);
        air.lit = w.busy = from + 157;
        setTimeout(() => say("RAAAAAA=="), w.busy - performance.now());
      }
      else if (line === "L") {
        air.listening = say; air.runs = [];
        timer = setInterval(() => { if (w.mode !== "silent") say("V" + air.volts()); }, 100);
      }
    }
  };
}

// tcp: {sender: port, listener: port} for emulated Picos. -> {url, air, wires, close}
export async function picos(tcp) {
  const air = new Air(), wires = {};
  for (const name of ["sender", "listener"]) {
    const w = wires[name] = {page: null, mode: ""};
    const out = b => { if (w.page) w.page.write(b); };
    if (tcp) {
      const s = net.connect(tcp[name], "127.0.0.1").on("data", out).on("error", e => { console.error(name, e.message); process.exit(1); });
      w.type = b => s.write(b);
    } else w.type = pretend(air, line => out(line + "\r\n"), w);
  }
  const server = http.createServer(async (q, r) => {
    r.setHeader("Access-Control-Allow-Origin", "*");
    const [name, id] = q.url.slice(1).split("?"), w = wires[name];
    if (!w) { r.statusCode = 404; r.end(); } else if (q.method === "POST" && id) {
      if (w.page && w.id === id) { w.page.end(); w.page = null; }       // closed. The browser can take 5 s to let go of the connection by itself
      r.end();
    } else if (q.method === "POST") {
      const all = [];
      for await (const b of q) all.push(b);
      w.type(Buffer.concat(all).toString("latin1"));
      r.end();
    } else if (w.page) {
      r.statusCode = 409; r.end();                      // one program at a time, as on a real port
    } else {
      w.page = r; w.id = id;
      r.flushHeaders();
      q.on("close", () => { if (w.page === r) w.page = null; });
    }
  });
  await new Promise(done => server.listen(0, "127.0.0.1", done));
  return {url: `http://127.0.0.1:${server.address().port}/`, air, wires, close: () => { server.closeAllConnections(); server.close(); }};
}

// Runs in the page before anything else: Web Serial with Picos to choose from.
// own: the one the person picks. known: those the browser was allowed to use before. Each is a name at the other end of `url`.
// slow: how many times slower than real ones the Picos run. The page's clock and waits are slowed down as much
export function webSerial(url, own, known, slow) {
  if (slow > 1) {
    const now = performance.now.bind(performance), wait = setTimeout;
    performance.now = () => now() / slow;
    window.setTimeout = (f, ms, ...more) => wait(f, ms * slow, ...more);
  }
  window.realSerial = "serial" in navigator;
  const lost = () => new DOMException("The device has been lost.", "NetworkError");
  function make(name) {
    let cut = null;
    const port = {
      name, plugged: true, readable: null, writable: null,
      getInfo: () => ({usbVendorId: 0x2E8A, usbProductId: 5}),
      setSignals: async () => {},
      async open({baudRate}) {
        if (!baudRate || port.readable) throw new DOMException("open", "InvalidStateError");
        const stop = new AbortController(), mine = url + name + "?" + Math.random(), r = await fetch(mine, {signal: stop.signal});
        const shut = () => { stop.abort(); fetch(mine, {method: "POST"}).catch(() => {}); };
        if (!r.ok || !port.plugged) throw new DOMException("Failed to open serial port.", "NetworkError");
        const body = r.body.getReader();
        port.readable = new ReadableStream({
          start(c) { cut = () => { port.readable = port.writable = null; shut(); c.error(lost()); }; },
          async pull(c) { try { const {value, done} = await body.read(); if (done) c.close(); else c.enqueue(value); } catch {} },
          cancel() { shut(); },
        });
        port.writable = new WritableStream({async write(b) { if (!port.plugged) throw lost(); if (window.stuck) await new Promise(() => {}); await fetch(url + name, {method: "POST", body: b}); }});
      },
      async close() {
        if (port.readable?.locked || port.writable?.locked) throw new TypeError("still locked");
        port.readable = port.writable = null;
      },
      pull() { port.plugged = false; cut?.(); cut = null; },
    };
    return port;
  }
  const ports = {[own]: make(own)}, allowed = new Set(known);
  for (const name of known) ports[name] ||= make(name);
  const serial = Object.assign(new EventTarget(), {
    getPorts: async () => Object.values(ports).filter(p => p.plugged && allowed.has(p.name)),
    requestPort: async () => { if (window.nothingToChoose) throw new DOMException("No port selected by the user.", "NotFoundError"); window.asked = (window.asked || 0) + 1; allowed.add(own); return ports[own]; },
  });
  const tell = (kind, port) => { const e = new Event(kind); Object.defineProperty(e, "target", {value: port}); serial.dispatchEvent(e); };
  window.unplug = (name = own) => { const p = ports[name]; p.pull(); tell("disconnect", p); };
  window.plug = (name = own, other) => { if (other) ports[name] = make(name); ports[name].plugged = true; tell("connect", ports[name]); };      // other: the browser sees a new port
  Object.defineProperty(navigator, "serial", {value: serial});
}
