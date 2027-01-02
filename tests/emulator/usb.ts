// The Pico's USB serial on a network port, behaving as it does on a laptop.
// Opening the port raises DTR. When the program closes it, or is killed, DTR drops, what it was still sending is lost,
// and nobody collects what the Pico had ready: those bytes wait for the next program.
import net from 'net';
import * as rp from 'rp2040js';
const { USBCDC } = rp as any;
const AVAILABLE = 1 << 10, IN_CONTROL = 0x80;

export class Port {
  cdc: any; onText: (t: string) => void = () => {};
  private queue: number[] = []; private client: net.Socket | null = null; private held: [number, number] | null = null;
  private booting = true;
  constructor(private mcu: any, port: number, log = false) {
    const { usbCtrl } = mcu;
    this.cdc = new USBCDC(usbCtrl);
    const updated = usbCtrl.DPRAMUpdated.bind(usbCtrl);
    usbCtrl.DPRAMUpdated = (offset: number, value: number) => {
      const mine = this.cdc.inEndpoint > 0 && offset === IN_CONTROL + 8 * this.cdc.inEndpoint && value & AVAILABLE;
      if (mine && !this.booting && !this.client) this.held = [offset, value];
      else updated(offset, value);
    };
    this.cdc.onDeviceConnected = () => this.cdc.sendSerialByte(13);
    this.cdc.onSerialData = (v: Uint8Array) => { this.client?.write(Buffer.from(v)); this.onText(Buffer.from(v).toString('latin1')); };
    if (port) net.createServer(c => {
      this.client?.destroy();
      this.client = c;
      if (log) console.log('[usb] opened');
      this.cdc.cdcSetControlLineState(3);
      if (this.held) { const h = this.held; this.held = null; updated(...h); }
      c.on('data', d => this.type(d));
      c.on('error', () => {});
      c.on('close', () => {
        if (this.client !== c) return;
        if (log) console.log('[usb] closed,', this.queue.length, 'bytes never sent');
        this.client = null; this.queue.length = 0;
        while (!this.cdc.txFIFO.empty) this.cdc.txFIFO.pull();
        this.cdc.cdcSetControlLineState(0);
      });
    }).listen(port, '127.0.0.1');
  }
  booted() { this.booting = false; if (!this.client) this.cdc.cdcSetControlLineState(0); }
  type(d: Uint8Array) { const idle = !this.queue.length; for (const b of d) this.queue.push(b); if (idle) this.pump(); }
  private pump() {
    for (let i = 0; i < 64 && this.queue.length && this.cdc.txFIFO.itemCount < 400; i++) this.cdc.sendSerialByte(this.queue.shift()!);
    if (this.queue.length) setTimeout(() => this.pump(), 1);
  }
}

// Lets MicroPython write its own flash, so files can be saved as on a real Pico. Call the result before every instruction.
export function flashWriter(mcu: any): () => void {
  const rom = (a: number) => mcu.readUint16(a), start = 0x10000000;
  const find = (name: string) => {
    const want = name.charCodeAt(0) | name.charCodeAt(1) << 8;
    for (let at = rom(0x14); rom(at); at += 4) if (rom(at) === want) return rom(at + 2) & ~1;
    throw new Error('not in the boot ROM: ' + name);
  };
  const erase = find('RE'), program = find('RP'), { core } = mcu;
  return () => {
    const pc = core.PC;
    if (pc !== erase && pc !== program) return;
    const [at, b, c] = core.registers;
    if (pc === erase) mcu.flash.fill(0xff, at, at + b);
    else for (let i = 0; i < c; i++) mcu.flash[at + i] &= mcu.readUint8((b + i) >>> 0);
    core.PC = core.LR & ~1;
  };
}

// What to type so that the files are saved on the Pico and main.py starts, as after plugging it in
export function saving(files: { name: string, text: string }[]): Buffer {
  const lines = files.flatMap(f => [`f=open(${JSON.stringify(f.name)},"w")`,
    ...(f.text.match(/[\s\S]{1,500}/g) || []).map(t => `f.write(${JSON.stringify(t)})`), 'f.close()']);
  const typed: string[] = [];
  for (let i = 0; i < lines.length; i += 8) typed.push('\x01' + lines.slice(i, i + 8).join('\n') + '\x04');
  return Buffer.from(typed.join('') + '\x02\x04');
}
