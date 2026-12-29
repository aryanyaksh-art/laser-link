// Runs a MicroPython script on an emulated Pico (RP2040) with GP15 wired to GP16
// through a simple model of the light path.
// usage: npx tsx run.ts <uf2> <script.py>... [--delay=ns] [--jitter=ns] [--drop=prob] [--false=prob]
// --false adds a 3 us blip 5 us after that share of flashes
// --volts=1.0 puts that voltage on GP26
// --tcp=port hands the Pico's USB serial to a network port, so talk.py can use it
import fs from 'fs';
import net from 'net';
import { decodeBlock } from 'uf2';
import * as rp from 'rp2040js';
import { bootromB1 } from './bootrom';
const { Simulator, USBCDC, ConsoleLogger, LogLevel } = rp as any;
const opt = (k: string, d: number) => { const a = process.argv.find(x => x.startsWith(`--${k}=`)); return a ? +a.split('=')[1] : d; };
const files = process.argv.slice(2).filter(a => !a.startsWith('--'));
const delay = opt('delay', 0), jitter = opt('jitter', 0), drop = opt('drop', 0), blip = opt('false', 0);
const sim = new Simulator();
const mcu = sim.rp2040;
mcu.loadBootrom(bootromB1);
mcu.logger = new ConsoleLogger(LogLevel.Error);
const uf2 = fs.readFileSync(files[0]);
for (let i = 0; i + 512 <= uf2.length; i += 512) {
  const b = decodeBlock(new Uint8Array(uf2.subarray(i, i + 512)));
  mcu.flash.set(b.payload, b.flashAddress - 0x10000000);
}
const code = files.slice(1).map(f => fs.readFileSync(f, 'utf8')).join('\n').replace(/\r/g, '');
let edges = 0, minHigh = 1e12, up = 0, dropping = false;
const gauss = () => Math.sqrt(-2 * Math.log(1 - Math.random())) * Math.cos(2 * Math.PI * Math.random());
mcu.gpio[15].addListener((s: any) => {
  const high = s === 1;
  const now = sim.clock.nanos;
  if (high) { edges++; up = now; dropping = Math.random() < drop; } else if (up) minHigh = Math.min(minHigh, now - up);
  if (!high && Math.random() < blip) for (const [t, v] of [[5000, true], [8000, false]] as [number, boolean][]) {
    sim.clock.createAlarm(() => mcu.gpio[16].setInputValue(v)).schedule(t);
  }
  if (dropping) return;
  const d = delay + (jitter ? jitter * gauss() : 0);
  if (d <= 0) mcu.gpio[16].setInputValue(high);
  else { const a = sim.clock.createAlarm(() => mcu.gpio[16].setInputValue(high)); a.schedule(d); }
});
mcu.adc.channelValues[0] = Math.round(opt('volts', 0) / 3.3 * 4095);
const cdc = new USBCDC(mcu.usbCtrl);
let out = '', sent = false;
const queue: number[] = [];
const tcp = opt('tcp', 0);
let client: net.Socket | null = null;
if (tcp) net.createServer(c => {
  client = c;
  c.on('data', d => { const idle = !queue.length; for (const b of d) queue.push(b); if (idle) pump(); });
  c.on('error', () => {}); c.on('close', () => { client = null; });
}).listen(tcp, '127.0.0.1');
cdc.onDeviceConnected = () => { cdc.sendSerialByte(13); };
cdc.onSerialData = (v: Uint8Array) => {
  const t = Buffer.from(v).toString('latin1'); out += t;
  if (!sent && out.includes('>>>')) { sent = true; out = ''; for (const c of Buffer.from('\x01' + code + '\x04')) queue.push(c); pump(); }
  else if (sent) { client?.write(Buffer.from(v)); process.stdout.write(t.replace(/[\x04]/g, '')); if (out.includes('ALL DONE') || /Traceback[\s\S]*\x04>/.test(out)) { console.log(`\n[emulator] flashes=${edges} shortest flash=${(minHigh/1000).toFixed(2)}us`); process.exit(0); } }
};
function pump() { for (let i = 0; i < 32 && queue.length; i++) cdc.sendSerialByte(queue.shift()!); if (queue.length) setTimeout(pump, 2); }
mcu.core.PC = 0x10000000;

// rp2040js runs its PIO blocks on a separate timer and ignores clock dividers.
// Step them here instead, locked to the CPU clock, one system cycle at a time.
for (const pio of mcu.pio) pio.run = () => {};
// It also skips instruction delays, so hold the machine for those cycles too.
const acc = [[0, 0, 0, 0], [0, 0, 0, 0]];
const hold = [[0, 0, 0, 0], [0, 0, 0, 0]];
function pioCycles(n: number) {
  for (let c = 0; c < n; c++) {
    let any = false;
    mcu.pio.forEach((pio: any, p: number) => {
      if (pio.stopped) return;
      any = true;
      for (let m = 0; m < 4; m++) {
        const sm = pio.machines[m];
        if (!sm.enabled) continue;
        acc[p][m] += 1;
        const div = (sm.clockDivInt || 65536) + sm.clockDivFrac / 256;
        if (acc[p][m] >= div) {
          acc[p][m] -= div;
          if (hold[p][m] > 0) { hold[p][m]--; continue; }
          const op = pio.instructions[sm.pc], pc = sm.pc;
          sm.step();
          if (!sm.waiting) hold[p][m] = (op >> 8) & 0x1f;
        }
      }
      pio.checkChangedPins();
    });
    if (!any) { sim.clock.tick((n - c) * 8); return; }
    sim.clock.tick(8);
  }
}
function execute() {
  for (let i = 0; i < 300000; i++) {
    if (mcu.core.waiting) pioCycles(Math.max(1, Math.min(200, Math.ceil(sim.clock.nanosToNextAlarm / 8) || 1)));
    else pioCycles(mcu.core.executeInstruction());
  }
  setImmediate(execute);
}
execute();
setTimeout(() => { console.log('\n[emulator] timeout', JSON.stringify(out.slice(-400))); process.exit(1); }, opt('timeout', 45) * 1000);
