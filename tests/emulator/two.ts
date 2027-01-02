// Two emulated Picos with separate clocks. GP15 of the first shines on GP16 of the second, and nothing else joins them.
// usage: npx tsx two.ts <uf2> ../../software/pico/laser_link.py ../../software/pico/main.py [--ppm=60] [--drift=0] [--jitter=ns] [--drop=prob] [--volts=3.28]
// --ppm: how much slower the sender's clock runs, in parts per million. --drift: extra ppm per second
// The sender's USB serial is on network port 8801 and the listener's on 8802 (--port=9000 makes it 9000 and 9001):
//   python oneway.py listen --port socket://127.0.0.1:8802
//   python oneway.py send hello --port socket://127.0.0.1:8801
import fs from 'fs';
import path from 'path';
import { decodeBlock } from 'uf2';
import * as rp from 'rp2040js';
import { bootromB1 } from './bootrom';
import { Port, flashWriter, saving } from './usb';
const { Simulator, ConsoleLogger, LogLevel } = rp as any;
const opt = (k: string, d: number) => { const a = process.argv.find(x => x.startsWith(`--${k}=`)); return a ? +a.split('=')[1] : d; };
const files = process.argv.slice(2).filter(a => !a.startsWith('--'));
const uf2 = fs.readFileSync(files[0]);
const typed = saving(files.slice(1).map(f => ({ name: path.basename(f), text: fs.readFileSync(f, 'utf8').replace(/\r/g, '') })));

class Pico {
  sim = new Simulator(); mcu = this.sim.rp2040; ready = false; flash: () => void;
  private acc = [[0, 0, 0, 0], [0, 0, 0, 0]]; private hold = [[0, 0, 0, 0], [0, 0, 0, 0]];
  constructor(readonly name: string, port: number) {
    const { mcu } = this;
    mcu.loadBootrom(bootromB1);
    mcu.logger = new ConsoleLogger(LogLevel.Error);
    for (let i = 0; i + 512 <= uf2.length; i += 512) {
      const b = decodeBlock(new Uint8Array(uf2.subarray(i, i + 512)));
      mcu.flash.set(b.payload, b.flashAddress - 0x10000000);
    }
    const usb = new Port(mcu, port);
    let out = '', sent = false;
    usb.onText = t => {
      if (this.ready) return;
      out += t;
      if (!sent && out.includes('>>>')) { sent = true; out = ''; usb.type(typed); }
      else if (sent && out.includes('READY')) { this.ready = true; usb.booted(); console.log(name, 'ready'); }
    };
    this.flash = flashWriter(mcu);
    mcu.core.PC = 0x10000000;
    for (const pio of mcu.pio) pio.run = () => {};              // stepped below instead: see run.ts
  }
  private pio(n: number) {
    for (let c = 0; c < n; c++) {
      let any = false;
      this.mcu.pio.forEach((pio: any, p: number) => {
        if (pio.stopped) return;
        any = true;
        for (let m = 0; m < 4; m++) {
          const sm = pio.machines[m];
          if (!sm.enabled) continue;
          this.acc[p][m] += 1;
          const div = (sm.clockDivInt || 65536) + sm.clockDivFrac / 256;
          if (this.acc[p][m] < div) continue;
          this.acc[p][m] -= div;
          if (this.hold[p][m] > 0) { this.hold[p][m]--; continue; }
          const op = pio.instructions[sm.pc];
          sm.step();
          if (!sm.waiting) this.hold[p][m] = (op >> 8) & 0x1f;
        }
        pio.checkChangedPins();
      });
      if (!any) { this.sim.clock.tick((n - c) * 8); return; }
      this.sim.clock.tick(8);
    }
  }
  run(until: number) {                                          // until this time on its own clock, in ns
    const { clock } = this.sim;
    while (clock.nanos < until) {
      if (this.mcu.core.waiting) this.pio(Math.max(1, Math.min(200, Math.ceil(clock.nanosToNextAlarm / 8) || 1)));
      else { this.flash(); this.pio(this.mcu.core.executeInstruction()); }
    }
  }
}

const sender = new Pico('sender', opt('port', 8801)), listener = new Pico('listener', opt('port', 8801) + 1);
const ppm = opt('ppm', 60), drift = opt('drift', 0), jitter = opt('jitter', 0), drop = opt('drop', 0);
const there = (t: number) => t * (1 + ppm * 1e-6) + drift * 1e-6 * t * (t / 1e9) / 2;     // the same moment on the listener's clock
const gauss = () => Math.sqrt(-2 * Math.log(1 - Math.random())) * Math.cos(2 * Math.PI * Math.random());
let dropping = false;
sender.mcu.gpio[15].addListener((s: any) => {
  const high = s === 1;
  if (high) dropping = Math.random() < drop;
  if (dropping) return;
  const at = there(sender.sim.clock.nanos) + 100000 + jitter * gauss();                   // 0.1 ms late, so that it is never in the past
  listener.sim.clock.createAlarm(() => listener.mcu.gpio[16].setInputValue(high)).schedule(Math.max(0, at - listener.sim.clock.nanos));
});
for (const p of [sender, listener]) p.mcu.adc.channelValues[0] = Math.round(opt('volts', 0) / 3.3 * 4095);
let t = 0;
function execute() {
  for (let i = 0; i < 20; i++) { t += 50000; sender.run(t); listener.run(there(t)); }
  setImmediate(execute);
}
execute();
if (opt('clock', 0)) setInterval(() => console.log('emulated ms', (t / 1e6).toFixed(0)), 10000);
setTimeout(() => process.exit(0), opt('timeout', 3600) * 1000);
