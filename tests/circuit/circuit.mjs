// SPICE tests of the laser driver and receiver, using only parts on the list.
// usage: node circuit.mjs driver|power|full
import { Simulation } from 'eecircuit-engine';
const sim = new Simulation();
await sim.start();
async function run(net) {
  sim.setNetList(net);
  const r = await sim.runSim();
  const o = {};
  for (const d of r.data) o[d.name.toLowerCase()] = d.values;
  if (!o.time) throw new Error('no result: ' + sim.getError?.());
  return o;
}
const NPN = `.model Q2N2222 NPN(IS=14.34f XTI=3 EG=1.11 VAF=74.03 BF=255.9 NE=1.307 ISE=14.34f IKF=.2847 XTB=1.5
+ BR=6.092 NC=2 ISC=0 IKR=0 RC=1 CJC=7.306p MJC=.3416 VJC=.75 FC=.5 CJE=22.01p MJE=.377 VJE=.75 TR=46.91n TF=411.1p ITF=.6 VTF=1.7 XTF=3 RB=10)`;
// MCP6022 from its datasheet: 10 MHz, 7 V/us, 65 deg phase margin, 6 pF + 3 pF inputs, rail to rail on 3.3 V
const AMP = `.subckt MCP6022 p n out
Cp p 0 6p
Cn n 0 6p
Cd p n 3p
Bg 0 x I=70u*tanh(6.283e-4*(V(p)-V(n))/70u)
Rx x 0 1.6e8
Cx x 0 10p
Vh vh 0 3.28
Vl vl 0 0.015
Dh x vh DI
Dl vl x DI
.model DI D(IS=1e-12 N=0.05 RS=1)
E1 y 0 x 0 1
R2 y z 1k
C2 z 0 7.4p
E2 w 0 z 0 1
Ro w out 60
.ends`;
const periods = [20, 20, 26.2, 38.6, 20, 29.4, 20.6, 35, 20, 20];   // us, as the Pico sends them
function pwl(hi) {
  const p = ['0 0'], edges = []; let t = 5;
  for (const T of periods) { p.push(`${t}u 0 ${t + 0.01}u ${hi} ${t + 10}u ${hi} ${(t + 10.01).toFixed(2)}u 0`); edges.push(t); t += T; }
  return { src: p.join(' '), edges, end: t };
}
function cross(t, v, th, up = true) {
  const r = [];
  for (let i = 1; i < t.length; i++) if (up ? v[i - 1] < th && v[i] >= th : v[i - 1] >= th && v[i] < th)
    r.push((t[i - 1] + (th - v[i - 1]) / (v[i] - v[i - 1]) * (t[i] - t[i - 1])) * 1e6);
  return r;
}
// two transistors: laser off whenever the Pico pin is low or floating
const DRIVER = `Vcc v5 0 5
Rb1 gp b1 1k
Q1 c1 b1 0 Q2N2222
Rc1 v5 c1 5.1k
Q2 ttl c1 0 Q2N2222
Rc2 v5 ttl 1k
Cttl ttl 0 50p
Rttl ttl 0 10k`;
const P = pwl(3.3);
const mode = process.argv[2];

if (mode === 'driver') {
  let r = await run(`driver
Vg gpx 0 PWL(${P.src})
Rg gpx gp 40
${DRIVER}
${NPN}
.tran 20n ${P.end}u 0 20n
.end`);
  const v = r['v(ttl)'];
  console.log('laser control wire: low', Math.min(...v.slice(100)).toFixed(2), 'V, high', Math.max(...v).toFixed(2), 'V');
  const up = cross(r.time, v, 2.5), dn = cross(r.time, v, 2.5, false).slice(-periods.length);
  console.log('flash widths us', up.map((u, i) => (dn[i] - u).toFixed(2)).join(' '));
  console.log('worst interval error ns', Math.max(...up.slice(1).map((u, i) => Math.abs(u - up[i] - periods[i]) * 1000)).toFixed(1));
  r = await run(`boot
Rpd gp 0 60k
${DRIVER}
${NPN}
.tran 20n 50u
.end`);
  console.log('Pico booting (pin floating): control wire', r['v(ttl)'].at(-1).toFixed(2), 'V -> laser', r['v(ttl)'].at(-1) < 0.8 ? 'OFF' : 'ON');
}

function chain({ mw, rf, cf, amb = 5, tau = 0.3, th, wire = 0 }) {
  const cfl = cf ? `Cf inv o1 ${cf}p` : '';
  return `chain
Vg gpx 0 PWL(${P.src})
Rg gpx gp 40
${DRIVER}
* laser light in mW, first order rise
Bl l0 0 V=${mw}*(0.5+0.5*tanh((V(ttl)-2.0)*20))
Rl l0 l1 1k
Cl l1 0 ${tau}n
* photodiode: 0.49 A/W at 650 nm, plus room light
Bpd inv 0 I=0.49m*V(l1)+${amb}u
Cpd inv 0 ${14 + wire}p
V3 v3 0 3.3
Ra v3 vref 10k
Rb vref 0 1k
Cr vref 0 100n
X1 vref inv o1 MCP6022
Rf inv o1 ${rf}
${cfl}
Vth vth 0 ${th}
R1 o1 cp 1k
R2 cp o2 100k
X2 cp vth o2 MCP6022
Rgp o2 rx 100
Crx rx 0 10p
${AMP}
${NPN}
.tran 20n ${P.end}u 0 20n
.end`;
}
async function measure(c) {
  const r = await run(chain(c));
  const o1 = r['v(o1)'], rx = r['v(rx)'], i0 = r.time.findIndex(t => t > 4e-6);
  const up = cross(r.time.slice(i0), rx.slice(i0), 1.65), dn = cross(r.time.slice(i0), rx.slice(i0), 1.65, false);
  const ok = up.length === periods.length && dn.length === periods.length;
  const err = ok ? Math.max(...up.slice(1).map((u, i) => Math.abs(u - up[i] - periods[i]) * 1000)) : NaN;
  return { peak: Math.max(...o1.slice(i0)), rest: o1[i0], n: up.length, ok, err, delay: ok ? up[0] - P.edges[0] : NaN, width: ok ? dn[0] - up[0] : NaN };
}
const show = (l, m) => console.log(l.padEnd(46), `peak ${m.peak.toFixed(2)}V rest ${m.rest.toFixed(2)}V flashes ${m.n}/${periods.length}`, m.ok && m.err < 300 ? `width ${m.width.toFixed(2)}us interval error ${m.err.toFixed(0)}ns PASS` : m.ok ? `interval error ${m.err.toFixed(0)}ns FAIL (timing)` : 'FAIL');

const [rf0, cf0] = (process.argv[3] ?? '10000,22').split(',').map(Number);
if (mode === 'power')
  for (const mw of [0.005, 0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1, 2, 5])
    show(`Rf ${rf0 / 1000}k Cf ${cf0}pF light ${mw} mW`, await measure({ mw, rf: rf0, cf: cf0, th: +(process.argv[4] ?? 0.8) }));
if (mode === 'light')
  for (const amb of [0, 10, 20, 50, 100, 200]) show(`room light ${amb} uA`, await measure({ mw: 0.5, rf: 10000, cf: 22, amb, th: 1.0 }));
if (mode === 'laser')
  for (const tau of [0.05, 0.5, 1, 2, 3, 5]) show(`laser rise constant ${tau} us`, await measure({ mw: 0.5, rf: 10000, cf: 22, tau, th: 1.0 }));
if (mode === 'cap')
  for (const cf of [0, 11, 22, 44]) show(`Cf ${cf} pF`, await measure({ mw: 0.5, rf: 10000, cf, th: 1.0 }));
if (mode === 'wire')
  for (const mw of [0.2, 0.5, 5]) for (const wire of [0, 5, 10, 20, 50, 100]) show(`${mw} mW, sensor wire adds ${wire} pF`, await measure({ mw, rf: 10000, cf: 22, th: 1.0, wire }));
