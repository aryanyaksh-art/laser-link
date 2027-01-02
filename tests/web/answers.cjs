// Answers the questions that test_web.py asks, one JSON object per line, with the code of the web page
const edge = require("../../web/edgecode.js")(), ow = require("../../web/oneway.js")(edge);
const hex = b => Buffer.from(b).toString("hex"), bytes = s => new Uint8Array(Buffer.from(s, "hex")), blocks = got => [...got.values()].map(v => [v.index, v.last, hex(v.data)]);
const jobs = {
  send({message, number, setting, rounds, random}) {
    const left = random.map(bytes);
    return ow.bursts(bytes(message), number, setting, rounds, () => left.shift()).map(b => [b.kind, b.pulses, b.us]);
  },
  decode({step, parity, on, off}) {
    const got = edge.get(step, parity).decode(on, off);
    return [blocks(got.blocks), got.rebuilt];
  },
  edges({runs}) { return ow.edges(runs); },
  ratio({on, off, step}) { return ow.clockRatio(on, off, step); },
  learn({runs, on, off}) {
    const fix = new edge.EdgeFix().learn(runs);
    return [fix.slow, fix.longer, fix.line !== null, ...fix.apply(on, off)];
  },
  hear({pieces}) {
    const said = [], ear = new ow.Listener((data, s) => said.push(["message", hex(data), s.number, s.blocks]), (n, total, parts) => said.push(["block", n, total, [...parts.keys()]]));
    for (const p of pieces) typeof p === "string" ? ear.take(p) : ear.take("runs", p);
    return {said, stats: ear.stats, taught: ear.taught, clock: ear.clock};
  },
};
require("readline").createInterface({input: process.stdin}).on("line", line => {
  const q = JSON.parse(line);
  process.stdout.write(JSON.stringify(jobs[q.job](q)) + "\n");
});
