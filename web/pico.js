// The only file that knows how to talk to the Pico. What it sends and gets back is written down in docs/pico-protocol.md.
const PICO = {filters: [{usbVendorId: 0x2E8A}]};        // Raspberry Pi
const sleep = ms => new Promise(done => setTimeout(done, ms));

class PicoProblem extends Error {}                      // its message can be shown to people
// This page lets go of the port before it says this, so the command can use it straight away
const COPY = "On a computer with Python and the Laser Link folder, open the folder software in a terminal and run: python put_program.py \u2013 then choose this Pico again.", REPLUG = "Unplug it, plug it back in, and choose it again.";

class PicoBusy extends PicoProblem {}
class NoProgram extends PicoProblem {}

class Pico {
  static able = "serial" in navigator;
  static async allowed() {                              // the Picos this page has been let use before, and that are plugged in
    return (await navigator.serial.getPorts()).filter(p => p.getInfo().usbVendorId === PICO.filters[0].usbVendorId);
  }
  static choose() { return navigator.serial.requestPort(PICO); }      // the browser asks. Only works right after a click

  constructor(port) { Object.assign(this, {port, text: "", waiting: null, hear: null, heard: 0, gone: false, before: Promise.resolve(), restarting: false, restarted: false, writer: null, reader: null}); }

  async open() {
    const {port} = this;
    for (let n = 0; ; n++) {                            // just after it is plugged in, the computer may need a moment
      try { await port.open({baudRate: 115200, bufferSize: 1 << 16}); break; } catch {
        if (!this.port) throw new Error("closed");
        if (n === 5) throw new PicoBusy("Another program or tab is using this Pico. Close it, then choose the Pico again." +
          (/Linux/.test(navigator.userAgent) && !/Android/.test(navigator.userAgent) ? " On Linux, your user may also need to join the dialout group." : ""));
        await sleep(300);
      }
    }
    if (!this.port) { await port.close(); throw new Error("closed"); }       // close() was called meanwhile
    await port.setSignals({dataTerminalReady: true}).catch(() => {});      // the Pico says nothing until it knows somebody listens
    this.writer = this.port.writable.getWriter();
    this.reading = this.read();
    try {
      await this.wake();
      this.version = +await this.ask("N\n", "N", 3000).catch(e => { if (e instanceof PicoProblem) return 0; throw e; });
      if (!(this.version >= 3)) throw new PicoProblem("This Pico has old Laser Link files. " + COPY);
    } catch (e) {
      await this.close();
      throw e;
    }
    return this;
  }

  async close() {
    const {port} = this;
    if (!port) return;
    this.port = null;
    try { if (this.hear && !this.gone) await this.hush(); } catch {}
    this.gone = true;
    this.line("");                                      // whoever waits for an answer gets none
    try { await this.reader.cancel(); } catch {}
    await this.reading;
    try { await Promise.race([this.writer.abort(), sleep(500)]); } catch {}        // a Pico that does not read would keep the port busy
    try { this.writer.releaseLock(); } catch {}
    try { await port.close(); } catch {}
  }

  // ---- lines
  async read() {
    const decoder = new TextDecoder("latin1");
    try {
      while (!this.gone && this.port && this.port.readable) {
        this.reader = this.port.readable.getReader();
        try {
          for (;;) {
            const {value, done} = await this.reader.read();
            if (done) return;
            this.text += decoder.decode(value, {stream: true});
            const lines = this.text.split("\n");
            this.text = lines.pop();
            for (const line of lines) this.line(line.trim());
          }
        } catch (e) {
          if (e.name === "NetworkError" || !this.port) throw e;       // unplugged. Anything else, such as a full buffer, can be read on from
          this.text = "";
          if (this.hear) this.hear("lost");
        } finally {
          this.reader.releaseLock();
        }
      }
    } catch {} finally {
      this.gone = true;
      this.line("");
    }
  }

  line(line) {
    const w = this.waiting;
    if (line.includes("soft reboot")) this.restarted = true;
    if (w && w.start === "READY" && line.startsWith(">>>") && (this.restarted || !this.restarting)) {        // MicroPython's own prompt: no program is running
      this.waiting = null;
      w.done(new NoProgram("This Pico has no Laser Link program on it. " + COPY));
      return;
    }
    if (w && (this.gone || line.startsWith(w.start))) { this.waiting = null; w.done(this.gone ? null : line.slice(w.start.length)); return; }
    if (w && line[0] === "E" && w.start !== "READY") { this.waiting = null; w.done(new PicoProblem("The Pico could not do that (" + line.slice(1).trim() + "). " + REPLUG)); return; }
    if (this.hear && !this.gone) this.item(line);
  }

  // Send something and wait for the line that starts with what we expect. One at a time: the next waits until the one before has its answer
  ask(text, start, wait) {
    const mine = this.before.then(() => this.exchange(text, start, wait));
    this.before = mine.catch(() => {});
    return mine;
  }
  async exchange(text, start, wait) {
    const answer = new Promise(done => { this.waiting = {start, done}; });
    const timer = setTimeout(() => { const w = this.waiting; this.waiting = null; if (w) w.done(new PicoProblem("The Pico does not answer. " + REPLUG)); }, wait);
    try {
      if (this.gone) throw new Error("unplugged");
      const sent = this.writer.write(new TextEncoder().encode(text));
      const got = await Promise.race([answer, sent.then(() => answer)]);        // a Pico that stopped reading never lets the writing end
      if (got === null) throw new Error("unplugged");
      if (got instanceof Error) throw got;
      return got;
    } finally {
      clearTimeout(timer);
      this.waiting = null;
    }
  }

  // Get its attention, whatever the last program left behind: half a command, or a Pico that is still listening
  async wake() {
    for (const first of ["", "\x03\x03\x02\x04"]) {     // the second time, start the Pico's program again
      this.restarting = first !== "";
      for (let n = 0; n < 6; n++) {
        try {
          await this.ask((n ? "" : first) + "\n?\r\n", "READY", 1000);          // MicroPython's own prompt only answers to \r
          await sleep(100);                             // answers to asking twice
          return;
        } catch (e) {
          if (e instanceof NoProgram && !this.restarted) break;
          if (e instanceof NoProgram || !(e instanceof PicoProblem)) throw e;
        }
      }
    }
    throw new PicoProblem("This Pico does not answer. " + REPLUG + " If that does not help, it may not have the Laser Link files.");
  }

  // Blink the green light on it for 1.5 seconds, to show which Pico this is
  async blink() {
    const {hear} = this;
    if (hear) await this.hush();
    await this.ask("B\n", "B", 3000);
    if (hear) await this.listen(hear);
  }

  // ---- sending
  // pulses: [on, period] in ticks, also halves and quarters. Returns when the burst is on its way
  transmit(pulses) {
    const halvings = [0, 1, 2].find(h => pulses.every(p => p.every(x => Number.isInteger(x * 2 ** h))));
    if (halvings && this.version < 4) throw new PicoProblem("The files on this Pico are too old for this speed setting. Open this page without ?setting= in its address, or put the newest ones on it with: python put_program.py");
    pulses = pulses.map(p => p.map(x => x * 2 ** halvings));          // the Pico's own ticks, halved that often
    const words = new Uint8Array(4 * pulses.length), view = new DataView(words.buffer);
    pulses.forEach(([on, period], i) => view.setUint32(4 * i, (period - on - 4) * 65536 + on - 3, true));       // as pulse_words() in link.py
    return this.ask("T" + halvings + pulses.length.toString(16).padStart(3, "0") + btoa(String.fromCharCode(...words)) + "\n", "T", 5000);
  }

  // Laser on, or kept on. Without the next call it goes off by itself after 0.22 s, as in link.py
  hold() { return this.ask("S000a000001" + "0000ffff".repeat(12) + "\n", "R", 3000); }

  // ---- listening
  // hear(kind, value): "runs" with light and dark times, "quiet", "lost", or "volts". See main.py
  async listen(hear) {
    this.hear = hear;
    this.heard = performance.now();
    await this.writer.write(new TextEncoder().encode("L\n"));
  }
  item(line) {
    const kind = line[0], rest = line.slice(1);
    this.heard = performance.now();
    if (kind === "F") {
      try {
        const b = atob(rest);
        if (b.length % 2) throw 0;
        this.hear("runs", Uint16Array.from({length: b.length / 2}, (_, i) => b.charCodeAt(2 * i) | b.charCodeAt(2 * i + 1) << 8));
      } catch { this.hear("lost"); }                    // a piece went missing on the cable
    } else if (kind === "Q") this.hear("quiet");
    else if (kind === "O") this.hear("lost");
    else if (kind === "V") this.hear("volts", +rest / 1000);
  }
  async hush() {
    await this.ask("\n", "L", 3000);
    this.hear = null;
  }
}
