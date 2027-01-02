// Pictures and files as messages. A port of software/picture.py, which explains how a picture is cut up, and of the file format in
// software/send_page.py and listen_page.py. Python leaves the JPEG work to a library. Here it is done by hand, and gives the same bytes.
// It is one function with nothing outside it, so that the page can also run it in a background thread.
function pictureModule() {
  "use strict";
  const TILE = 16, MOST = 60000, HEAD = 6, NONE = 255, DARK = [22, 23, 26], QUALITIES = [85, 78, 70, 62, 54, 46, 38, 30];
  const WIDE = 800, HIGH = 608, MOST_FILE = 1000000, NAME = 120;
  const hex = s => Uint8Array.from(s.match(/../g), x => parseInt(x, 16));
  const join = list => { const out = new Uint8Array(list.reduce((n, a) => n + a.length, 0)); let at = 0; for (const a of list) { out.set(a, at); at += a.length; } return out; };

  // ---- JPEG: baseline, one tile of 16 x 16 pixels at a time, with a restart mark after each
  const ZIGZAG = [0, 1, 8, 16, 9, 2, 3, 10, 17, 24, 32, 25, 18, 11, 4, 5, 12, 19, 26, 33, 40, 48, 41, 34, 27, 20, 13, 6, 7, 14, 21, 28,
    35, 42, 49, 56, 57, 50, 43, 36, 29, 22, 15, 23, 30, 37, 44, 51, 58, 59, 52, 45, 38, 31, 39, 46, 53, 60, 61, 54, 47, 55, 62, 63];
  // the tables from the JPEG standard: how coarse each frequency may be (brightness, colour), in zigzag order
  const COARSE = ["100b0c0e0c0a100e0d0e1211101318281a181616183123251d283a333d3c3933383740485c4e404457453738506d51575f626768673e4d71797064785c656763",
    "1112121815182f1a1a2f634238426363636363636363636363636363636363636363636363636363636363636363636363636363636363636363636363636363"].map(hex);
  // and the codes for its numbers: [how many of each length, what they stand for], for the average and the rest of each
  const CODES = [["00010501010101010100000000000000", "000102030405060708090a0b"],
    ["0002010303020403050504040000017d", "01020300041105122131410613516107227114328191a1082342b1c11552d1f02433627282090a161718191a25262728292a3435363738393a434445464748494a535455565758595a636465666768696a737475767778797a838485868788898a92939495969798999aa2a3a4a5a6a7a8a9aab2b3b4b5b6b7b8b9bac2c3c4c5c6c7c8c9cad2d3d4d5d6d7d8d9dae1e2e3e4e5e6e7e8e9eaf1f2f3f4f5f6f7f8f9fa"],
    ["00030101010101010101010000000000", "000102030405060708090a0b"],
    ["00020102040403040705040400010277", "000102031104052131061241510761711322328108144291a1b1c109233352f0156272d10a162434e125f11718191a262728292a35363738393a434445464748494a535455565758595a636465666768696a737475767778797a82838485868788898a92939495969798999aa2a3a4a5a6a7a8a9aab2b3b4b5b6b7b8b9bac2c3c4c5c6c7c8c9cad2d3d4d5d6d7d8d9dae2e3e4e5e6e7e8e9eaf2f3f4f5f6f7f8f9fa"]].map(c => c.map(hex));
  const ENCODE = CODES.map(([many, values]) => {                    // value -> [code, its length]
    const out = [];
    let code = 0, at = 0;
    many.forEach((n, i) => { for (let k = 0; k < n; k++) out[values[at++]] = [code++, i + 1]; code <<= 1; });
    return out;
  });
  const coarse = quality => COARSE.map(t => t.map(v => Math.min(255, Math.max(1, Math.floor((v * (quality < 50 ? Math.floor(5000 / quality) : 200 - 2 * quality) + 50) / 100)))));

  function start(quality, w, h) {                                   // everything before the tiles
    const word = n => [n >> 8, n & 255], part = (mark, ...data) => { const all = data.flatMap(d => [...d]); return [255, mark, ...word(all.length + 2), ...all]; };
    return Uint8Array.from([255, 0xD8, ...part(0xE0, hex("4a46494600010100000100010000")), ...coarse(quality).flatMap((t, i) => part(0xDB, [i], t)),
      ...part(0xC0, [8], word(h * TILE), word(w * TILE), hex("03012200021101031101")), ...CODES.flatMap((c, i) => part(0xC4, [[0, 0x10, 1, 0x11][i]], ...c)),
      ...part(0xDD, word(1)), ...part(0xDA, hex("03010002110311003f00"))]);
  }

  // 8 x 8 numbers -> its frequencies, times 8. The same steps in whole numbers as the usual JPEG library (jfdctint.c)
  function frequencies(d, o) {
    for (const [step, next, up] of [[1, 8, true], [8, 1, false]]) {
      const shift = up ? 11 : 15, half = 1 << shift - 1;
      for (let n = 0; n < 8; n++) {
        const p = o + n * next, at = k => p + k * step, v = k => d[at(k)];
        const t0 = v(0) + v(7), t7 = v(0) - v(7), t1 = v(1) + v(6), t6 = v(1) - v(6), t2 = v(2) + v(5), t5 = v(2) - v(5), t3 = v(3) + v(4), t4 = v(3) - v(4);
        const a = t0 + t3, b = t0 - t3, c = t1 + t2, e = t1 - t2, z = (e + b) * 4433;
        d[at(0)] = up ? a + c << 2 : a + c + 2 >> 2;
        d[at(4)] = up ? a - c << 2 : a - c + 2 >> 2;
        d[at(2)] = z + b * 6270 + half >> shift;
        d[at(6)] = z - e * 15137 + half >> shift;
        const all = (t4 + t6 + t5 + t7) * 9633, z1 = (t4 + t7) * -7373, z2 = (t5 + t6) * -20995, z3 = (t4 + t6) * -16069 + all, z4 = (t5 + t7) * -3196 + all;
        d[at(7)] = t4 * 2446 + z1 + z3 + half >> shift;
        d[at(5)] = t5 * 16819 + z2 + z4 + half >> shift;
        d[at(3)] = t6 * 25172 + z2 + z3 + half >> shift;
        d[at(1)] = t7 * 12299 + z1 + z4 + half >> shift;
      }
    }
  }

  // pixels: 4 bytes each (red, green, blue, unused) -> the frequencies of every tile: 4 squares of brightness and 2 of colour
  function analyse(pixels, w, h) {
    const out = new Int32Array(w * h * 384), wide = w * TILE;
    for (let t = 0; t < w * h; t++) {
      const o = t * 384, left = t % w * TILE, top = Math.floor(t / w) * TILE;
      for (let y = 0; y < TILE; y++) for (let x = 0; x < TILE; x++) {
        const p = ((top + y) * wide + left + x) * 4, r = pixels[p], g = pixels[p + 1], b = pixels[p + 2], c = o + 256 + (y >> 1) * 8 + (x >> 1);
        out[o + (y >> 3) * 128 + (x >> 3) * 64 + (y & 7) * 8 + (x & 7)] = (19595 * r + 38470 * g + 7471 * b + 32768 >> 16) - 128;
        out[c] += -11059 * r - 21709 * g + 32768 * b + 8421375 >> 16;
        out[c + 64] += 32768 * r - 27439 * g - 5329 * b + 8421375 >> 16;
      }
      for (let k = 256; k < 384; k++) out[o + k] = (out[o + k] + 1 + k % 2 >> 2) - 128;        // the average of 4, rounded up and down in turn
      for (let k = 0; k < 384; k += 64) frequencies(out, o + k);
    }
    return out;
  }

  const buffer = new Uint8Array(4096);
  function tile(all, t, tables) {                                   // -> its bytes
    let n = 0, held = 0, bits = 0;
    const put = (v, many) => {
      held = held << many | v; bits += many;
      while (bits >= 8) { bits -= 8; const b = held >> bits & 255; buffer[n++] = b; if (b === 255) buffer[n++] = 0; }
      held &= (1 << bits) - 1;
    };
    const number = (codes, zeros, v) => {
      const size = 32 - Math.clz32(Math.abs(v)), [code, many] = codes[zeros << 4 | size];
      put(code, many);
      if (size) put(v < 0 ? v + (1 << size) - 1 : v, size);
    };
    const before = [0, 0, 0];
    for (let s = 0; s < 6; s++) {
      const o = t * 384 + s * 64, colour = s > 3 ? 1 : 0, table = tables[colour], which = Math.max(0, s - 3);
      let zeros = 0;
      for (let k = 0; k < 64; k++) {
        const x = all[o + ZIGZAG[k]], q = table[k] * 8, size = Math.floor((Math.abs(x) + (q >> 1)) / q), v = x < 0 ? -size : size;
        if (!k) { number(ENCODE[2 * colour], 0, v - before[which]); before[which] = v; continue; }
        if (!v) { zeros++; continue; }
        for (; zeros > 15; zeros -= 16) put(...ENCODE[2 * colour + 1][0xF0]);
        number(ENCODE[2 * colour + 1], zeros, v);
        zeros = 0;
      }
      if (zeros) put(...ENCODE[2 * colour + 1][0]);
    }
    if (bits) put((1 << 8 - bits) - 1, 8 - bits);
    return buffer.slice(0, n);
  }

  // ---- picture.py
  const common = (a, b) => b ? common(b, a % b) : a;
  function stride(n) {
    for (let s = Math.max(1, round(0.618 * n)); ; s++) if (common(s, n) === 1) return s;
  }
  function round(x) { const r = Math.round(x); return Math.abs(x % 1) === 0.5 && r % 2 ? r - 1 : r; }       // as in Python

  // width, height: of the picture. get(w, h, wide, high): w x h pixels with the picture in the middle, wide x high, and DARK around it.
  // room: bytes in each piece -> the message
  function pack(width, height, get, room) {
    for (let size = Math.min(1, WIDE / width, HIGH / height); ; size *= 0.8) {
      const want = [width, height].map(n => Math.max(1, round(n * size)));
      const [w, h] = want.map(n => Math.min(255, n % TILE < 0.03 * n ? round(n / TILE) : Math.ceil(n / TILE)));       // whole tiles. A few pixels may go at the edges, or dark ones be added
      const all = analyse(get(w * TILE, h * TILE, ...want), w, h);
      for (const quality of QUALITIES) {
        const tables = coarse(quality), tiles = [];
        let total = 0;
        for (let t = 0; t < w * h && total < MOST; t++) { const b = tile(all, t, tables); total += b.length + 1; if (b.length > 255) total = Infinity; tiles.push(b); }
        if (total < MOST * (1 - HEAD / room)) return pieces(tiles, quality, w, h, room);
      }
    }
  }
  function pieces(tiles, quality, w, h, room) {
    const starts = [], size = room - HEAD;
    let at = 0;
    for (const t of tiles) { starts.push(at); at += t.length + 1; }
    const stream = join(tiles.flatMap(t => [[t.length], t])), n = Math.ceil(at / size), step = stride(n), out = new Uint8Array(n * room), place = new Map();
    for (let i = 0; i < n; i++) place.set(i * step % n, i);
    for (let c = 0, t = 0; c < n; c++) {
      while (t < starts.length && starts[t] < c * size) t++;
      const here = t < starts.length && starts[t] < (c + 1) * size;
      out.set([quality, w, h, t >> 8, t & 255, here ? starts[t] - c * size : NONE], place.get(c) * room);
      out.set(stream.subarray(c * size, (c + 1) * size), place.get(c) * room + HEAD);
    }
    return out;
  }

  let empty = {};
  // parts: a Map of number -> piece, as many as have arrived of total -> [JPEG, share of the tiles that are there], or null if it is not a picture
  function draw(parts, total) {
    const step = stride(total), order = new Map();
    let looks = null;
    for (const [i, piece] of parts) {
      if (piece.length <= HEAD || looks && [0, 1, 2].some(k => looks[k] !== piece[k])) return null;
      looks = piece;
      order.set(i * step % total, piece);
    }
    if (!looks || !looks[1] || !looks[2] || looks[0] < 1 || looks[0] > 95) return null;
    const [quality, w, h] = looks, have = new Map();
    let left = new Uint8Array(0), last = null, t = 0;
    for (const c of [...order.keys()].sort((a, b) => a - b)) {
      const piece = order.get(c);
      if (last === null || last !== c - 1) {                        // the piece before is missing, so start at the first whole tile
        if (piece[5] === NONE) continue;
        left = piece.subarray(HEAD + piece[5]);
        t = piece[3] << 8 | piece[4];
      } else if (t < w * h) left = join([left, piece.subarray(HEAD)]);
      last = c;
      for (; left.length > left[0] && t < w * h; t++) { have.set(t, left.subarray(1, 1 + left[0])); left = left.subarray(1 + left[0]); }
    }
    const key = [quality, w, h].join();
    if (empty.key !== key) {
      const pixels = new Uint8Array(TILE * TILE * 4).map((_, i) => DARK[i % 4] || 0);
      empty = {key, start: start(quality, w, h), dark: tile(analyse(pixels, 1, 1), 0, coarse(quality))};
    }
    const out = [empty.start];
    for (let i = 0; i < w * h; i++) out.push(have.get(i) || empty.dark, [255, i === w * h - 1 ? 0xD9 : 0xD0 + i % 8]);
    return [join(out), have.size / (w * h)];
  }

  // ---- files
  const text = (bytes, whole) => new TextDecoder("utf-8", {ignoreBOM: true}).decode(bytes, {stream: !whole});      // not whole: half a letter at the end is left out
  function fileMessage(name, data) {                                // the length of its name, its name, and what is in it
    name = name.split(/[\\/]/).pop();
    const [, stem, end] = name.match(/^(\.*[^.].*?)(\.[^.]*)$/su) || [, name, ""], code = new TextEncoder();
    const dot = text(code.encode(end).subarray(0, 20)), full = code.encode(text(code.encode(stem).subarray(0, NAME - code.encode(dot).length)) + dot);
    return join([[full.length], full, data]);
  }
  function readFile(message) {                                      // -> [a name that is safe to save, what is in the file]
    const size = message[0] || 0;
    let name = text(message.subarray(1, 1 + size), true).replace(/[\x00-\x1f\x7f<>:"/\\|?*\u200e\u200f\u202a-\u202e\u2066-\u2069]/g, "_").replace(/^[ .]+|[ .]+$/g, "");
    if (/^(con|prn|aux|nul|com\d|lpt\d)(\.|$)/i.test(name)) name = "_" + name;          // Windows cannot save these
    return [name || "file", message.subarray(1 + size)];
  }
  const CELLS = 300;                                                // squares to show a file with
  function squares(parts, total) {                                  // how much of each square's part is there, 0 to 9
    const n = Math.min(total, CELLS), there = new Array(n).fill(0), all = new Array(n).fill(0);
    for (let i = 0; i < total; i++) { const k = Math.floor(i * n / total); all[k]++; if (parts.has(i)) there[k]++; }
    return there.map((t, k) => Math.floor(9 * t / all[k])).join("");
  }
  return {MOST_FILE, pack, draw, fileMessage, readFile, squares};
}
if (typeof module !== "undefined") module.exports = pictureModule;
