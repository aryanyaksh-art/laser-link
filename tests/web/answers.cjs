// Answers the questions that test_web.py asks, one JSON object per line, with the code of the web page
const edge = require("../../web/edgecode.js")(), ow = require("../../web/oneway.js")(edge), pic = require("../../web/picture.js")();
const hex = b => Buffer.from(b).toString("hex"), bytes = s => new Uint8Array(Buffer.from(s, "hex")), blocks = got => [...got.values()].map(v => [v.index, v.last, hex(v.data)]);
const jobs = {
  send({message, number, setting, rounds, kind, random}) {
    const left = random.map(bytes);
    return [ow.howMany(message.length / 2, setting, rounds), [...ow.plan(bytes(message), number, setting, rounds, kind, () => left.shift())].map(b => [b.what, b.pulses, b.us])];
  },
  decode({step, parity, on, off, level}) {
    const got = edge.get(step, parity).decode(on, off, level);
    return [blocks(got.blocks), got.rebuilt];
  },
  edges({runs}) { return ow.edges(runs); },
  ratio({on, off, step, before}) { return ow.clockRatio(on, off, step, before); },
  learn({runs, on, off}) {
    const fix = new edge.EdgeFix().learn(runs);
    return [fix.slow, fix.longer, fix.line !== null, ...fix.apply(on, off)];
  },
  // pieces: what the Pico says. blocks: or blocks that have been read already
  hear({pieces = [], blocks = []}) {
    const said = [], ear = new ow.Listener((data, s) => said.push(["message", hex(data), s.number, s.blocks, s.kind]),
      (n, total, parts, kind) => said.push(["block", n, total, [...parts.keys()], kind, ear.share, edge.crc32(Buffer.concat([...parts.values()]))]));
    for (const [index, last, data] of blocks) ear.block(index, last, bytes(data));
    for (const p of pieces) typeof p === "string" ? ear.take(p) : ear.take("runs", p);
    return {said, stats: ear.stats, taught: ear.taught, clock: ear.clock};
  },
  // sizes: what Python made of the picture at each size it tried
  pack({width, height, sizes, room}) { return hex(pic.pack(width, height, (...size) => bytes(sizes[size.join("x")]), room)); },
  draw({parts, total}) {
    const got = pic.draw(new Map(parts.map(([i, b]) => [i, bytes(b)])), total);
    return got && [hex(got[0]), got[1]];
  },
  file({name, data}) { return hex(pic.fileMessage(name, bytes(data))); },
  open({message}) { const [name, data] = pic.readFile(bytes(message)); return [name, hex(data)]; },
  squares({parts, total}) { return pic.squares(new Map(parts.map(i => [i, 0])), total); },
};
require("readline").createInterface({input: process.stdin}).on("line", line => {
  const q = JSON.parse(line);
  process.stdout.write(JSON.stringify(jobs[q.job](q)) + "\n");
});
