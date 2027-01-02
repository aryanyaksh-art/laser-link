// Opens the page twice in Chrome, as a file on disk with no web server: one sends, the other listens. Needs Node 22+ and Chrome or Edge.
// node test_page.mjs               with two pretend Picos
// node test_page.mjs --emulated    with the two emulated Picos of tests/emulator/two.ts, which must be running. They are slow.
//                                  --emulated=fine, when two.ts runs with --jitter=4, tries every setting instead
//                                  --emulated=auto sends a file at the auto setting. With --jitter=150 its fast try cannot be read
//                                  --emulated=blocked when two.ts runs with --drop=1, as if a card were in the beam
// --pictures=folder saves what the pages look like.  CHROME=path says where the browser is
import assert from "assert/strict";
import {spawn} from "child_process";
import fs from "fs";
import os from "os";
import path from "path";
import {fileURLToPath, pathToFileURL} from "url";
import http from "http";
import {picos, webSerial} from "./picos.mjs";

const option = name => process.argv.find(a => a.startsWith(`--${name}`))?.split("=")[1] ?? process.argv.includes(`--${name}`);
const emulated = option("emulated"), pictures = option("pictures"), sleep = ms => new Promise(r => setTimeout(r, ms));
const PAGE = path.join(path.dirname(fileURLToPath(import.meta.url)), "..", "..", "web", "index.html");
const browser = [process.env.CHROME, "C:/Program Files/Google/Chrome/Application/chrome.exe", "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
  "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "/usr/bin/google-chrome", "/usr/bin/chromium"].find(p => p && fs.existsSync(p));
const link = await picos(emulated && {sender: 8801, listener: 8802}), {air, wires} = link;
const folder = fs.mkdtempSync(path.join(os.tmpdir(), "laser-link-page-"));
const chrome = spawn(browser, ["--headless=new", "--remote-debugging-port=0", `--user-data-dir=${folder}`, "--no-first-run", "--hide-scrollbars", "--disable-backgrounding-occluded-windows", "--disable-renderer-backgrounding", ...(process.env.CI ? ["--no-sandbox"] : []), "about:blank"]);

// ---- the browser, over its debugging port
const address = await new Promise((done, fail) => {
  let said = "";
  chrome.stderr.on("data", d => { said += d; const m = said.match(/ws:\/\/\S+/); if (m) done(m[0]); });
  chrome.on("exit", () => fail(new Error("The browser did not start: " + said)));
});
const socket = new WebSocket(address), waiting = new Map(), problems = [], dialogs = [];
await new Promise(done => { socket.onopen = done; });
let count = 0;
const call = (method, params = {}, sessionId) => new Promise((done, fail) => {
  const id = ++count, late = setTimeout(() => { waiting.delete(id); fail(new Error("no answer to " + method + " " + (params.expression || ""))); }, 20000);
  waiting.set(id, {done: v => { clearTimeout(late); done(v); }, fail: e => { clearTimeout(late); fail(e); }});
  socket.send(JSON.stringify({id, method, params, sessionId}));
});
socket.onmessage = ({data}) => {
  const m = JSON.parse(data), w = waiting.get(m.id);
  if (w) { waiting.delete(m.id); m.error ? w.fail(new Error(m.error.message)) : w.done(m.result); }
  else if (m.method === "Page.javascriptDialogOpening") dialogs.push(m.params.type);
  else if (m.method === "Runtime.exceptionThrown") problems.push(m.params.exceptionDetails.exception?.description || m.params.exceptionDetails.text);
};
class Tab {
  static async open(wire, before = "", page = PAGE, known = []) {
    const t = new Tab(), {targetId} = await call("Target.createTarget", {url: "about:blank", newWindow: true});      // a tab behind another one gets slow timers
    t.id = (await call("Target.attachToTarget", {targetId, flatten: true})).sessionId;
    await t.call("Runtime.enable"); await t.call("Page.enable");
    await t.call("Emulation.setDeviceMetricsOverride", {width: 1100, height: 700, deviceScaleFactor: 2, mobile: false});
    await t.call("Page.addScriptToEvaluateOnNewDocument", {source: before || `(${webSerial})(${JSON.stringify(link.url)}, ${JSON.stringify(wire)}, ${JSON.stringify(known)}, ${emulated ? 20 : 1})`});
    await t.call("Page.navigate", {url: page.startsWith("http") ? page : pathToFileURL(page).href});
    await t.until("document.readyState === 'complete' && document.getElementById('message').textContent", x => x);
    return t;
  }
  call(method, params) { return call(method, params, this.id); }
  async get(js) {
    const r = await this.call("Runtime.evaluate", {expression: js, awaitPromise: true, returnByValue: true, userGesture: true});
    if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description);
    return r.result.value;
  }
  async until(js, good, seconds = emulated ? 200 : 12) {
    let v;
    for (const end = Date.now() + seconds * 1000; Date.now() < end; await sleep(20)) { try { v = await this.get(js); if (good(v)) return v; } catch {} }
    throw new assert.AssertionError({message: `waited for ${good}, but ${js} is ${JSON.stringify(v)}. The page says: ${await this.get("document.body.innerText")}`});
  }
  text() { return this.get("$('message').textContent"); }
  shows(words) { return this.until("$('message').textContent", eval(`x => x === ${JSON.stringify(words)}`)); }
  state(s) { return this.until("now.state", eval(`x => x === ${JSON.stringify(s)}`)); }
  press(id) { return this.get(`$(${JSON.stringify(id)}).click()`); }
  // a real mouse, so that the browser itself decides what a double click is
  async click(id, times = 1, gap = 100) {
    const [x, y] = await this.get(`(r => [r.x + r.width / 2, r.y + r.height / 2])($(${JSON.stringify(id)}).getBoundingClientRect())`);
    for (let n = 1; n <= times; n++) {
      for (const type of ["mousePressed", "mouseReleased"]) await this.call("Input.dispatchMouseEvent", {type, x, y, button: "left", clickCount: n});
      if (n < times) await sleep(gap);
    }
  }
  async send(words) {
    await this.until("now.state", x => ["ready", "sent", "lit"].includes(x));
    await this.get(`$("typed").value = ${JSON.stringify(words)}; $("typed").oninput(); $("send").click()`);
  }
  async picture(name) {
    if (!pictures) return;
    await sleep(900);
    fs.writeFileSync(path.join(pictures, name + ".png"), Buffer.from((await this.call("Page.captureScreenshot", {format: "png"})).data, "base64"));
  }
}

// ---- what is checked
const TEXT = Array.from({length: 150}, (_, i) => `word${i} \u00e9`).join(" ").slice(0, 1000);
let sender, listener;
const tests = {
  async "opens from disk, and the browser has Web Serial there"() {
    [sender, listener] = [await Tab.open("sender"), await Tab.open("listener")];
    assert.equal(await sender.get("realSerial && isSecureContext && location.protocol"), "file:");
    await sender.shows("Laser Link");
    await sender.picture("start");
  },
  async "choose Send and Listen"() {
    await sender.press("sender"); await listener.press("listener");
    await sender.shows("Ready to send"); await listener.shows("Waiting for a message");
    await sender.picture("ready");
  },
  async "typed words appear on the other page"() {
    for (const words of ["hello from space \u{1F680}", "<b>&amp; caf\u00e9</b>", "hello", "hello again"]) {
      await sender.send(words);
      await listener.shows(words);
      await listener.state("arrived"); await sender.state("sent");
    }
    await sender.send("HELLO EARTH");
    await listener.shows("HELLO EARTH");
    await sender.state("sent");
    await sender.picture("sent"); await listener.picture("arrived");
  },
  async "a long message, whole"() {
    await sender.send(TEXT);
    await listener.shows(TEXT);
    await sender.state("sent");
  },
  async "a picture fills in, and is the same on both pages"() {
    await sender.get(`window.photo = async (w, h, type = "image/png", name = "photo.png") => {
      const c = Object.assign(document.createElement("canvas"), {width: w, height: h}), g = c.getContext("2d");
      const sky = g.createLinearGradient(0, 0, w, h); sky.addColorStop(0, "#123"); sky.addColorStop(.5, "#f80"); sky.addColorStop(1, "#08f");
      g.fillStyle = sky; g.fillRect(0, 0, w, h);
      for (let i = 0; i < 40; i++) { g.fillStyle = "hsl(" + i * 37 + " 80% 60%)"; g.beginPath(); g.arc(i * 97 % w, i * 61 % h, w / 25, 0, 7); g.fill(); }
      return new File([await new Promise(r => c.toBlob(r, type))], name, {type});
    }, 0`);
    await listener.get("window.views = [], window.usualShow = show, show = s => { if (s.state === 'arriving') views.push([!!s.picture, s.map, s.text]); usualShow(s); }, 0");
    await sender.get(`photo(${emulated ? "160, 96" : "1600, 1200"}).then(f => attach([f]))`);
    await listener.until("now.state + now.kind", x => x === "arrivedpicture"); await sender.state("sent");
    if (!emulated) assert.ok(await listener.get("views.filter(v => v[0]).length") > 3, "it filled in");
    const same = "btoa(String.fromCharCode(...now.picture.slice(0, 50000)))";
    assert.equal(await sender.get(same), await listener.get(same));
    await listener.until("$('picture').querySelector('img')?.naturalWidth", x => x === (emulated ? 160 : 800));
    assert.deepEqual(await listener.get("[$('message').hidden, $('save').download, $('save').textContent, $('spoken').textContent]"), [true, "picture.jpg", "Save picture", "A picture arrived"]);
    await listener.picture("picture-arrived"); await sender.picture("picture-sent");
  },
  async "a file arrives whole, and is only offered to be saved"() {
    const size = emulated ? 1500 : 60000;
    await sender.get(`window.bytes = crypto.getRandomValues(new Uint8Array(${size})), attach([new File([bytes], "notes <b>.html", {type: "text/html"})])`);
    await listener.until("now.state + now.kind", x => x === "arrivedfile"); await sender.state("sent");
    await listener.shows("notes _b_.html");                             // no computer can save a < in a name
    const saved = await listener.get("fetch($('save').href).then(async r => [r.headers.get('content-type'), [...new Uint8Array(await r.arrayBuffer())].join()])").catch(() => null)
      ?? await listener.get("['application/octet-stream', [...now.save.data].join()]");      // some browsers do not let a page from disk read it back
    assert.equal(saved[0], "application/octet-stream");
    assert.ok(saved[1] === await sender.get("bytes.join()"), "the same bytes");
    assert.deepEqual(await listener.get("[$('save').download, $('save').textContent, document.querySelectorAll('iframe, object, embed').length]"), ["notes _b_.html", "Save file", 0]);
    await listener.picture("file-arrived");
    await sender.send("words again"); await listener.shows("words again"); await sender.state("sent");
    assert.deepEqual(await listener.get("['picture', 'map', 'save'].map(id => $(id).hidden)"), [true, true, true]);
  },
  async "blinking shows which Pico it is, and listening goes on after it"() {
    await listener.press("blink"); await listener.until("blinking", x => !x);
    if (!emulated) assert.equal(wires.listener.blinks, 1);
    await sender.press("blink"); await sender.until("blinking", x => !x);
    await sender.send("after the blink"); await listener.shows("after the blink"); await sender.state("sent");
  },
  ...!emulated && {
    async "the same text twice shows twice"() {
      const before = await listener.get("now.n");
      for (let i = 0; i < 2; i++) { await sender.send("again"); await sender.state("sent"); await listener.shows("again"); }
      assert.equal(await listener.get("now.n"), before + 2);
    },
    async "aiming: the voltage shows while the laser is held on"() {
      await sender.press("laser");
      await listener.until("$('message').textContent", x => x === "3.28 V");
      await listener.picture("aimed");
      air.card = () => true;
      await listener.state("waiting");
      air.card = () => false;
      await listener.state("aiming");
      await sender.press("laser");
      await sender.state("ready"); await listener.state("waiting");
      await sender.press("laser"); await sender.state("lit");
      await sender.send("sent with the laser still on"); await listener.shows("sent with the laser still on"); await sender.state("sent");
    },
    async "a double click never leaves the laser on, and never undoes what the first click did"() {
      for (const gap of [0, 60, 200]) {
        await sender.press("laser"); await sender.state("lit"); await sleep(300);
        await sender.click("laser", 2, gap);
        await sender.state("ready"); await sleep(600);
        assert.deepEqual([await sender.get("[now.state, lit, $('laser').textContent]"), air.volts()], [["ready", false, "Turn laser on"], 10], `${gap} ms apart`);
      }
      await sender.get("attach([new File([new Uint8Array(60000)], 'big.bin')])"); await sender.until("$('line').textContent", x => /KB[2-9]% sent/.test(x));
      await sender.click("again", 2, 150); await sleep(500);
      assert.equal(await sender.get("now.state"), "stopped");
      await sender.click("again", 2, 150); await sleep(500);
      assert.equal(await sender.get("now.state"), "sending");
      await sender.press("again"); await sender.state("stopped");
      await sender.press("back"); await sender.press("sender"); await sender.state("ready");
      await listener.press("back"); await listener.press("listener"); await listener.state("waiting");
    },
    async "sending with the laser still on: nothing done meanwhile gets in the way"() {
      for (const after of [0, 50, 200]) {
        await sender.press("laser"); await sender.state("lit"); await sleep(300);
        await sender.send("first " + after); await sleep(after);
        await sender.press("laser");
        await sender.get("$('typed').value = 'too soon', $('typed').oninput(), $('send').click()");
        await listener.shows("first " + after); await sender.state("sent"); await sleep(400);
        assert.deepEqual([await sender.get("[lit, $('typed').value]"), air.volts()], [[false, "too soon"], 10]);
        await sender.send("second " + after); await listener.shows("second " + after); await sender.state("sent");
      }
      await sender.press("laser"); await sender.state("lit"); await sleep(300);
      await sender.send("pulled out at once"); await sender.get("unplug()"); await sender.state("unplugged");
      assert.equal(await sender.get("$('typed').value"), "pulled out at once");
      await sender.get("$('typed').value = '', plug()"); await sender.state("ready");
    },
    async "blinking again and again does not stop what comes after it"() {
      await sender.press("blink"); await sleep(300); await sender.press("blink"); await sleep(300);
      await sender.get("attach([new File([new Uint8Array(60000)], 'big.bin')])");
      await sleep(5500);
      assert.equal(await sender.get("now.state"), "sending");
      await sender.press("again"); await sender.state("stopped");
      await sender.press("blink"); await sleep(200); await sender.press("laser"); await sleep(4500);
      assert.equal(await sender.get("now.state"), "lit");
      await sender.press("laser"); await sender.state("ready");
      await listener.press("back"); await listener.press("listener"); await listener.state("waiting");
    },
    async "what is not complete stays marked, whatever happens next"() {
      const from = air.sent;
      air.card = n => n - from > 20;
      await sender.get("photo(900, 700).then(f => attach([f]))"); await listener.until("now.state + now.kind", x => x === "partlypicture", 30); await sender.state("sent");
      air.card = () => false;
      const part = async state => { await listener.state(state); assert.match(await listener.get("$('line').textContent"), /[Pp]art of the picture/, state); };
      await sender.press("laser"); await listener.state("aiming"); await sender.press("laser"); await part("waiting");
      await listener.get("unplug()"); await part("unplugged"); await listener.get("plug()"); await part("waiting");
      await sender.get("unsent = now.item ?? null, 0");
    },
    async "what was cut off is still offered after aiming, and a picked file is dropped with Change"() {
      await sender.get("window.item = {kind: 'file', message: pic.fileMessage('a.bin', new Uint8Array(40000)), parts: ['a.bin'], size: 40000}, send(item), 0"); await sender.until("$('line').textContent", x => /KB[2-9]% sent/.test(x));
      await sender.get("unplug()"); await sender.state("unplugged"); await sender.get("plug()"); await sender.state("ready");
      await sender.press("laser"); await sender.state("lit"); await sleep(200); await sender.press("laser"); await sender.state("ready");
      assert.equal(await sender.get("$('again').textContent"), "Send it again");
      await sender.get("window.usual_pack = pack, pack = async f => { await sleep(700); return usual_pack(f); }, attach([new File(['x'], 'left.txt')]), 0");
      await sender.press("back"); await sender.press("sender"); await sender.state("ready");
      const from = air.sent;
      await sleep(1200);
      assert.deepEqual([await sender.get("[now.state, packing, $('over').textContent]"), air.sent], [["ready", false, ""], from]);
      await sender.get("pack = usual_pack, 0");
      await listener.press("back"); await listener.press("listener"); await listener.state("waiting");
    },
    async "a Pico that stopped answering can be chosen again at once"() {
      wires.listener.mode = "silent"; await sleep(100);
      await listener.until("now.state", x => x === "problem", 15);
      wires.listener.mode = ""; await listener.press("again"); await listener.until("now.state", x => x === "waiting", 20);
      assert.equal(await listener.get("now.state"), "waiting");
    },
    async "light that cannot be read is forgotten once it is gone"() {
      await listener.get("ear.onmessage({data: {read: false}}), ear.onmessage({data: {read: false}}), ear.onmessage({data: {read: false}}), 0");
      await listener.until("$('line').textContent", x => /too weak/.test(x));
      await listener.until("$('line').textContent", x => !/too weak/.test(x), 10);
    },
    async "a very long text does not stop the page"() {
      const took = await listener.get("(() => { const t = performance.now(); show({state: 'arrived', n: 999, kind: 'text', parts: ['many words '.repeat(50000)], text: 'x'}); return performance.now() - t; })()");
      assert.ok(took < 1500, took + " ms");
      // more of it comes while somebody reads: the place they are at stays, and the next message starts at its top
      for (const words of ["many words ", "a few words "]) {
        const at = await listener.get(`(() => { const say = (n, k) => show({state: 'arriving', n, kind: 'text', parts: ['${words}'.repeat(k)], text: 'x'}); say('${words}', 800); box.scrollTop = 300; say('${words}', 820); const a = box.scrollTop; say('next', 800); return [a, box.scrollTop]; })()`);
        assert.deepEqual(at, [300, 0]);
      }
      await listener.get("show({state: 'arrived', n: 999, kind: 'text', parts: ['many words '.repeat(50000)], text: 'x'})");
      assert.equal(await listener.get("$('message').textContent.length"), 550000);
      await listener.press("back"); await listener.press("listener"); await listener.state("waiting");
    },
    async "5% of flashes lost, in a shakier beam"() {
      Object.assign(air, {loss: 0.05, wobble: 0.08});
      for (const words of [TEXT, "short", TEXT.slice(5, 700)]) { await sender.send(words); await listener.shows(words); await sender.state("sent"); }
      Object.assign(air, {loss: 0, wobble: 0.03});
    },
    async "every setting of the Python sender can be read"() {
      for (const [s, wobble] of [["quick", 0.03], ["fast", 0.03], ["faster", 0.01], ["fastest", 0.004]]) {
        air.wobble = wobble;
        await sender.get(`window.usual = window.usual || ow.plan, ow.plan = (m, n, _, ...more) => usual(m, n, "${s}", ...more), 0`);
        await sender.send(s + " " + TEXT.slice(0, 600)); await listener.shows(s + " " + TEXT.slice(0, 600)); await sender.state("sent");
      }
      air.wobble = 0.03;
      await sender.get("ow.plan = usual, 0");
    },
    async "another speed: the other page reads it without being told, and the page keeps the choice"() {
      const {wobble} = air;
      air.wobble = 0.004;                               // the finest needs steady light
      const photo = async () => { await sender.get("photo(300, 200).then(f => attach([f]))"); await listener.until("now.state + now.kind + now.save?.data.length", x => /^arrivedpicture/.test(x), 20); await sender.state("sent"); };
      const choose = async s => { await sender.get(`$("speed").value = "${s}", $("speed").dispatchEvent(new Event("change")), 0`); assert.equal(await sender.get("location.search"), s === "safe" ? "" : "?setting=" + s); };
      await photo();                                    // cut up for the safe setting, and sent again after choosing one with bigger blocks
      await choose("fastest"); assert.ok(await sender.get("[...ow.plan(new Uint8Array(3), 0, speed)].at(-1).pulses.flat().some(x => x * 2 % 1)"), "quarter ticks");
      const before = await listener.get("now.n");
      await sender.press("again"); await sender.state("sending"); await sender.state("sent");
      assert.deepEqual(await listener.get("[now.n, now.state]"), [before, "arrived"]);
      for (const s of ["fastest", "quick", "auto", "safe"]) { await choose(s); await sender.send("at " + s); await listener.shows("at " + s); await sender.state("sent"); }
      await choose("faster"); await photo(); await choose("safe");
      air.wobble = wobble;
    },
    async "a message can be copied, all of it"() {
      const words = "To copy: \u{1F680} " + TEXT;
      await sender.send(words); await listener.shows(words); await sender.state("sent");
      await listener.get("Object.defineProperty(navigator, 'clipboard', {configurable: true, value: {writeText: async t => { window.clip = t; }}}), 0");
      await listener.press("copy"); await listener.until("$('copy').textContent + clip", eval(`x => x === ${JSON.stringify("Copied" + words)}`));
      await listener.until("$('copy').textContent", x => x === "Copy");
      await listener.get("delete navigator.clipboard, 0");
    },
    async "auto, chosen in the address: the fast try is lost, and the spare parts at the safe setting bring all of it"() {
      const t = await Tab.open("sender", "", PAGE);
      await t.call("Page.navigate", {url: pathToFileURL(PAGE).href + "?setting=auto"});
      await t.until("location.search + (typeof speed === 'undefined' ? '' : speed + $('speed').value)", x => x === "?setting=autoautoauto");
      await sender.press("back"); await sender.shows("Laser Link");
      await t.press("sender"); await t.state("ready");
      const from = air.sent, [fast, all] = await t.get("(b => [b.findLastIndex(x => x.pulses.some(p => p.some(y => y % 1))) + 1, b.length])([...ow.plan(pic.fileMessage('auto.bin', new Uint8Array(12000)), 0, speed, ow.ROUNDS, 'file')])");
      assert.ok(fast > 8 && all > 2 * fast, `${fast} of ${all} are fast`);
      air.card = n => n - from < fast;
      await t.get("window.bytes = crypto.getRandomValues(new Uint8Array(12000)), attach([new File([bytes], 'auto.bin')])");
      await t.state("sent"); await listener.until("now.state + now.kind", x => x === "arrivedfile", 30);
      air.card = () => false;
      assert.ok(await listener.get("[...now.save.data].join()") === await t.get("bytes.join()"), "the same bytes");
      // whoever presses Send again did not get it, so then all of it goes at the safe setting
      const again = air.sent;
      await t.press("again"); await t.state("sending"); await t.state("sent");
      assert.equal(air.sent - again, await t.get("ow.howMany(now.item.message.length, 'safe')"));
      await t.press("back"); await t.shows("Laser Link");
      await sender.press("sender"); await sender.state("ready");
    },
    async "a card in the beam part of the time: the gaps show, and sending again fills them"() {
      const from = air.sent, all = (await sender.get(`ow.howMany(new TextEncoder().encode(${JSON.stringify(TEXT)}).length)`)) / 3;
      air.card = n => n - from === 1 || n - from >= all;                // and no spare parts get through
      await sender.send(TEXT);
      await listener.state("arriving"); await listener.state("partly");
      assert.match(await listener.text(), /^word0 .* \u00b7\u00b7\u00b7 .*word\d+/);
      await listener.picture("partly");
      air.card = () => false;
      const number = await listener.get("now.n");
      await sender.press("again"); await listener.shows(TEXT); await sender.state("sent");
      assert.equal(await listener.get("now.n"), number);                // the same message, filled in, not a new one
    },
    async "a picture with a card in the beam part of the time: what is missing stays dark, and sending again fills it in"() {
      const from = air.sent;
      air.card = n => (n - from) % 4 === 1 && n < from + 1e6;
      await sender.get("photo(1200, 900).then(async f => { window.item = await pack(f); window.all = ow.howMany(item.message.length) / 3; })");
      const all = await sender.get("all");
      air.card = n => (n - from) % 4 === 1 || n - from >= all;          // and no spare parts get through
      await sender.get("send(item)"); await listener.until("now.state + now.kind", x => x === "partlypicture", 20); await sender.state("sent");
      assert.match(await listener.get("$('line').textContent"), /Part of the picture did not arrive/);
      assert.equal(await listener.get("$('save').hidden"), true);
      // every tile is either the one that was sent or the dark one for what is missing
      const tiles = "(() => { const s = []; let t = ''; const p = now.picture; for (let i = 0; i < p.length; i++) { t += String.fromCharCode(p[i]); if (p[i] === 255 && p[i + 1] >= 0xD0 && p[i + 1] <= 0xD9) { s.push(btoa(t)); t = ''; } } return s; })()";
      const [mine, theirs] = [await sender.get(tiles), await listener.get(tiles)], other = theirs.filter((t, i) => t !== mine[i]).map(t => atob(t).slice(1)), counts = new Set(other.map(t => t.slice(t.length > 1 ? 1 : 0)));
      assert.equal(mine.length, theirs.length);
      assert.ok(other.length > 20 && counts.size === 1, `${other.length} tiles differ, in ${counts.size} ways`);
      await listener.picture("picture-partly");
      air.card = () => false;
      const n = await listener.get("now.n");
      await sender.press("again"); await listener.until("now.state", x => x === "arrived"); await sender.state("sent");
      assert.deepEqual(await listener.get(tiles), mine);
      assert.equal(await listener.get("now.n"), n);
    },
    async "a file with a card in the beam part of the time: the squares show what is missing, and nothing can be saved"() {
      const from = air.sent;
      await sender.get("window.item = pack(new File([crypto.getRandomValues(new Uint8Array(30000))], 'data.bin')).then(i => { item = i; window.all = ow.howMany(i.message.length) / 3; })");
      const all = await sender.get("all");
      air.card = n => n - from >= 3 && n - from < 12 || n - from >= all;
      await sender.get("send(item)"); await listener.until("now.state + now.kind", x => x === "partlyfile", 20); await sender.state("sent");
      assert.match(await listener.get("now.map"), /^9+0+9+$/);
      assert.deepEqual(await listener.get("[$('save').hidden, $('message').textContent]"), [true, "data.bin"]);
      await listener.picture("file-partly");
      await listener.get("unplug()"); await listener.state("unplugged"); assert.match(await listener.get("now.map"), /0/); await listener.get("plug()"); await listener.state("waiting");
      air.card = () => false;
      await sender.press("again"); await listener.until("now.state", x => x === "arrived"); await sender.state("sent");
      assert.ok(await listener.get("[...now.save.data].join()") === await sender.get("[...item.message.slice(9)].join()"), "the same bytes");
      const before = await listener.get("now.n");
      air.card = () => true; await sender.press("again"); await sender.state("sent"); await sleep(600);
      assert.equal(await listener.get("now.n"), before);
      air.card = () => false;
    },
    async "a picture with a third of the bursts lost: spare parts fill every hole, with no need to send again"() {
      const from = air.sent;
      air.card = n => (n - from) % 3 === 1;
      await sender.get("photo(900, 700).then(f => attach([f]))"); await listener.until("now.state + now.kind", x => x === "arrivedpicture", 30); await sender.state("sent");
      assert.ok(await listener.get("now.picture.join()") === await sender.get("now.picture.join()"), "the same picture");
      air.card = () => false;
    },
    async "a picture and a file with 5% of flashes lost"() {
      Object.assign(air, {loss: 0.05, wobble: 0.08});
      await sender.get("photo(700, 500).then(f => attach([f]))"); await listener.until("now.state + now.kind", x => x === "arrivedpicture", 30); await sender.state("sent");
      await sender.get("window.bytes = crypto.getRandomValues(new Uint8Array(20000)), attach([new File([bytes], 'lossy.bin')])");
      await listener.until("now.state + now.kind", x => x === "arrivedfile", 30); await sender.state("sent");
      assert.ok(await listener.get("[...now.save.data].join()") === await sender.get("bytes.join()"), "the same bytes");
      Object.assign(air, {loss: 0, wobble: 0.03});
    },
    async "stopping a big file, unplugging in the middle of one, and sending them again"() {
      await sender.get("window.bytes = crypto.getRandomValues(new Uint8Array(50000)), attach([new File([bytes], 'big.bin')])");
      await sender.until("$('line').textContent", x => /KB([2-9]|1\d)% sent/.test(x)); await sender.picture("sending-file");
      assert.equal(await sender.get("$('again').textContent"), "Stop sending");
      await sender.press("again"); await sender.state("stopped");
      await listener.state("partly");
      await sender.press("again"); await sender.until("$('line').textContent", x => /KB([2-9]|1\d)% sent/.test(x));
      await sender.get("unplug()"); await sender.state("unplugged"); await sender.get("plug()"); await sender.state("ready");
      assert.match(await sender.get("$('line').textContent"), /The last file was cut off/);
      await sender.press("again"); await listener.until("now.state", x => x === "arrived", 60); await sender.until("now.state", x => x === "sent", 60);
      assert.ok(await listener.get("now.save.data.length === 50000 && [...now.save.data].join()") === await sender.get("bytes.join()"), "the same bytes");
    },
    async "what can and cannot be attached"() {
      const say = async (js, words) => { await sender.get(js); await sender.until("$('over').textContent", words.test.bind(words)); };
      await say("attach([new File([], 'empty.txt')])", /empty/);
      await say("attach([new File([new Uint8Array(1000001)], 'big.zip')])", /Too big/);
      await say("attach([new File([new Uint8Array(5)], 'IMG_1.HEIC')])", /Save it as a JPEG/);
      await say("attach([new File(['a'], 'a'), new File(['b'], 'b')])", /One at a time/);
      await sender.get("$('typed').oninput()"); assert.equal(await sender.get("$('over').textContent"), "");
      // dropped, and pasted
      await sender.get("window.give = (kind, more, ...files) => { const d = new DataTransfer(); files.forEach(f => d.items.add(f)); if (more) d.setData('text/plain', more); const e = new (kind === 'paste' ? ClipboardEvent : DragEvent)(kind, {[kind === 'paste' ? 'clipboardData' : 'dataTransfer']: d, bubbles: true, cancelable: true}); document.body.dispatchEvent(e); return e.defaultPrevented; }, 0");
      assert.equal(await sender.get("give('dragover', '', new File(['dropped'], 'dropped.txt'))"), true);
      await sender.picture("drop");
      assert.equal(await sender.get("give('drop', '', new File(['dropped'], 'dropped.txt'))"), true);
      await listener.shows("dropped.txt"); await sender.state("sent");
      assert.equal(await sender.get("give('paste', '', new File(['pasted'], 'pasted.txt'))"), true);
      await listener.shows("pasted.txt"); await sender.state("sent");
      assert.equal(await sender.get("give('paste', 'just words', new File(['no'], 'no.txt'))"), false);       // words copied along with a picture of them
      await listener.get(`window.give = ${await sender.get("give.toString()")}, 0`);
      assert.equal(await listener.get("give('drop', '', new File(['x'], 'x.txt'))"), true);                // a page that listens stays where it is
      await listener.shows("pasted.txt");
      // a name that tries to look like something else, and an empty-looking one
      await sender.get("attach([new File(['x'], 'photo\u202Egpj.exe')])"); await listener.shows("photo_gpj.exe"); await sender.state("sent");
    },
    async "a card in the beam all the time: nothing is shown"() {
      const before = [await listener.text(), await listener.get("now.n")];
      air.card = () => true;
      await sender.send("this must not appear"); await sender.state("sent");
      await sleep(600);
      assert.deepEqual([await listener.text(), await listener.get("now.n")], before);
      air.card = () => false;
      await sender.send("card out"); await listener.shows("card out"); await sender.state("sent");
    },
    async "unplugged and plugged back in"() {
      const last = await listener.text();
      await listener.get("unplug()"); await listener.state("unplugged");
      assert.equal(await listener.text(), last);                        // what has arrived stays on the screen
      assert.match(await listener.get("$('line').textContent"), /Unplugged/);
      await listener.get("plug()"); await listener.state("waiting");
      assert.equal(await listener.text(), last);
      await sender.get("unplug()"); await sender.shows("Unplugged");
      await sender.get("plug()"); await sender.shows("Ready to send");
      await sender.send("still here"); await listener.shows("still here"); await sender.state("sent");
    },
    async "unplugged while sending: the words are kept"() {
      await sender.get("window.pulled = new Promise(r => { const t = setInterval(() => { if (now.state === 'sending') { clearInterval(t); unplug(); r(now.state); } }, 1); }), 0");
      await sender.send(TEXT); await sender.get("pulled");
      await sender.shows("Unplugged");
      assert.equal(await sender.get("$('typed').value"), TEXT);
      await sender.get("plug()"); await sender.shows("Ready to send");
    },
    async "a Pico that stops reading: the page says so and keeps the words"() {
      await sender.get("stuck = true, 0"); await sender.send("do not lose me"); await sender.shows("The Pico is not ready");
      assert.equal(await sender.get("$('typed').value"), "do not lose me");
      await sender.get("stuck = false, unplug(), plug()"); await sender.shows("Ready to send");
    },
    async "light that cannot be read: the page says so"() {
      air.wobble = 2.5;
      await sender.send(TEXT); await listener.until("$('line').textContent", x => /too weak or too shaky/.test(x)); await sender.state("sent");
      air.wobble = 0.03;
      await sender.send("clear again"); await listener.shows("clear again"); await sender.state("sent");
    },
    async "typing: Enter sends, Shift+Enter starts a line, and too much is not cut off"() {
      const key = (modifiers = 0) => sender.call("Input.dispatchKeyEvent", {type: "keyDown", key: "Enter", code: "Enter", windowsVirtualKeyCode: 13, text: "\r", modifiers});
      await sender.get("$('typed').focus()");
      await sender.call("Input.insertText", {text: "two"}); await key(8); await sender.call("Input.insertText", {text: "lines"}); await key();
      await listener.shows("two\nlines"); await sender.state("sent");
      await sender.get("$('typed').value = 'x'.repeat(MOST + 3), $('typed').oninput()");
      assert.equal(await sender.get("$('over').textContent"), "3 letters too long");
      assert.equal(await sender.get("$('send').disabled"), true);
      const most = "0123456789 abcdefgh ".repeat(250);
      await sender.send(most); await listener.shows(most); await sender.state("sent");
    },
    async "the same text again can be told from the first"() {
      await sender.send("twice"); await listener.shows("twice"); await sender.state("sent"); await sleep(700);
      await listener.get("window.first = $('message').firstChild, 0");
      await sender.send("twice"); await listener.until("first.isConnected", x => !x); await sender.state("sent");
    },
    async "unplugged while a message comes in: what has come stays, and sending again fills the rest"() {
      const from = air.sent;
      air.card = n => n > from;                                         // only the first burst gets through
      await sender.send(TEXT); await listener.state("arriving"); await listener.get("unplug()");
      assert.match(await listener.text(), /^word0 .*\u00b7\u00b7\u00b7/);
      await sender.state("sent"); await sleep(300);
      await listener.get("plug()"); await listener.state("waiting");
      const all = (air.sent - from) / 3, next = air.sent;
      air.card = n => (n - next) % all === 0;                           // now everything but the first
      await sender.press("again"); await listener.shows(TEXT); await sender.state("sent");
      air.card = () => false;
    },
    async "cut off while the next message is being typed: neither is lost"() {
      await sender.get("window.pulled = new Promise(r => { const t = setInterval(() => { if (now.state === 'sending') { clearInterval(t); $('typed').value = 'the next one'; unplug(); r(now.state); } }, 1); }), 0");
      await sender.send("the one that was cut off"); await sender.get("pulled"); await sender.get("plug()"); await sender.state("ready");
      assert.equal(await sender.get("unsent.parts[0]"), "the one that was cut off");
      await sender.get("$('again').click(), $('typed').value = 'the next one', unplug()");       // in the same instant
      assert.equal(await sender.get("unsent.parts[0]"), "the one that was cut off");
      await sender.get("plug()"); await sender.state("ready");
      assert.equal(await sender.get("$('typed').value"), "the next one");
      await sender.press("again"); await listener.shows("the one that was cut off"); await sender.state("sent");
      assert.equal(await sender.get("$('typed').value"), "the next one");
      await sender.get("$('typed').value = '', 0");
    },
    async "letters that join up stay joined, and long emoji count as one letter"() {
      const words = "\u0645\u0631\u062d\u0628\u0627 \u0628\u0627\u0644\u0639\u0627\u0644\u0645 \u0928\u092e\u0938\u094d\u0924\u0947";
      await sender.send(words); await listener.shows(words); await sender.state("sent");
      assert.deepEqual(await listener.get("[...$('message').children].map(s => s.textContent)"), words.split(/(?= )|(?<= )/));
      await listener.picture("joined");
      await sender.get("$('typed').value = '\u{1F469}\u200D\u{1F680}'.repeat(MOST), $('typed').oninput()");
      assert.equal(await sender.get("$('over').textContent"), "");
      await sender.get("$('typed').value = '', ready()");
    },
    async "keyboard: the focus is never lost"() {
      const where = "document.activeElement.id", tab = async () => { for (const type of ["keyDown", "keyUp"]) await sender.call("Input.dispatchKeyEvent", {type, key: "Tab", code: "Tab", windowsVirtualKeyCode: 9}); };
      await sender.get("$('back').focus(), $('back').click()"); await sender.shows("Laser Link");
      assert.equal(await sender.get(where), "sender");
      await tab(); assert.equal(await sender.get(where), "listener");
      await sender.get("$('sender').focus(), $('sender').click()"); await sender.shows("Ready to send");
      assert.equal(await sender.get(where), "typed");
      await sender.send("focus"); await sender.state("sent"); await sender.get("$('again').focus(), $('again').click()"); await sender.state("sending").catch(() => {}); await sender.state("sent");
      assert.notEqual(await sender.get(where), "");
      await sender.get("$('blink').focus(), $('blink').click()"); await sleep(200);
      assert.equal(await sender.get(where), "blink");
      await sender.get("unplug()"); assert.equal(await sender.get(where), "again"); await sender.get("plug()"); await sender.shows("Ready to send");
      assert.equal(await sender.get(where), "typed");
    },
    async "screen readers: every message is announced once and can be read again"() {
      const tree = async () => (await listener.call("Accessibility.getFullAXTree")).nodes.filter(n => !n.ignored && n.role?.value === "StaticText").map(n => n.name.value);
      await listener.get("window.said = [], new MutationObserver(() => said.push($('spoken').textContent)).observe($('spoken'), {childList: true, characterData: true, subtree: true}), 0");
      await sender.send("read me"); await listener.shows("read me"); await sender.state("sent");
      assert.deepEqual((await listener.get("said")).filter(s => /read me/.test(s)).length, 1);
      await listener.get("unplug(), plug()"); await listener.state("waiting");
      assert.ok((await tree()).includes("read me"), "the message can be found: " + await tree());
      const hidden = await listener.get("show({state: 'arrived', parts: ['" + TEXT + "', '" + TEXT + "', '" + TEXT + "']}), [...document.querySelectorAll('[aria-hidden=true]')].some(e => e.tabIndex >= 0 || e.querySelector('[tabindex], button, textarea'))");
      assert.equal(hidden, false, "something that can have the focus is hidden from screen readers");
      await listener.get("plug(), 0");
    },
    async "two Picos on one computer: a page does not take the other page's Pico"() {
      const t = await Tab.open("listener", "", PAGE, ["sender"]);       // the browser only knows the sender's, which the other page is using
      await listener.press("back"); await listener.shows("Laser Link");
      await t.press("listener"); await t.shows("Waiting for a message");
      assert.equal(await t.get("asked"), 1);
      await sender.send("one computer"); await t.shows("one computer"); await sender.state("sent");
      // both are pulled out and put back, the sender's first. The browser may show them as new ones
      for (const p of [t]) { await p.get("unplug('listener'), unplug('sender')"); await p.state("unplugged"); }
      await sender.get("unplug()"); await sender.state("unplugged");
      await t.get("plug('sender', true)"); await sleep(300);
      assert.equal(await t.state("unplugged"), "unplugged");
      assert.match(await t.get("$('line').textContent"), /more than one Pico/);
      await sender.get("plug()"); await sender.shows("Ready to send");
      await t.get("plug('listener', true)"); await sleep(300); await t.press("again"); await t.state("waiting");
      await sender.send("still the right way round"); await t.shows("still the right way round"); await sender.state("sent");
      await t.press("back"); await t.shows("Laser Link"); await listener.press("listener"); await listener.state("waiting");
    },
    async "a Pico with old files: the page says so, and one from before the finest settings still does the others"() {
      await sender.press("back"); wires.sender.version = 1; await sender.press("sender");
      await sender.until("$('line').textContent", x => /old Laser Link files/.test(x));
      wires.sender.version = 2; await sender.get("plug()"); await sender.state("connecting");
      await sender.until("now.state + $('line').textContent", x => /^problem.*old Laser Link files/.test(x));
      wires.sender.version = wires.listener.version = 3;
      await listener.get("unplug(), plug()"); await listener.state("waiting");
      await sender.get("unplug(), plug()"); await sender.shows("Ready to send");
      for (const s of ["safe", "quick", "fast", "faster"]) {
        await sender.get(`window.usual = window.usual || ow.plan, ow.plan = (m, n, _, ...more) => usual(m, n, "${s}", ...more), 0`);
        await sender.send("older files, " + s);
        if (s !== "faster") { await listener.shows("older files, " + s); await sender.state("sent"); }
      }
      await sender.until("$('line').textContent", x => /too old for this speed setting/.test(x));
      assert.equal(await sender.get("$('typed').value"), "older files, faster");
      await sender.get("ow.plan = usual, $('typed').value = '', 0");
      wires.listener.version = 4;
      wires.sender.version = 4; await sender.get("unplug(), plug()"); await sender.shows("Ready to send");
    },
    async "swapping jobs"() {
      await sender.press("back"); await listener.press("back");
      await sender.shows("Laser Link"); await listener.shows("Laser Link");
      await sender.press("sender"); await listener.press("listener");
      await listener.shows("Waiting for a message");
      await sender.send("swapped"); await listener.shows("swapped"); await sender.state("sent");
    },
    async "going back while it connects lets go of the Pico"() {
      await sender.press("back"); await sender.shows("Laser Link");
      wires.sender.mode = "silent"; await sender.press("sender"); await sender.shows("Connecting"); await sleep(300);
      await sender.press("back"); await sender.shows("Laser Link");
      wires.sender.mode = ""; await sender.press("sender"); await sender.shows("Ready to send");
    },
    async "a Pico without the program: the page says so"() {
      await sender.press("back"); wires.sender.mode = "bare"; await sender.press("sender");
      await sender.until("$('line').textContent", x => /no Laser Link program/.test(x));
      wires.sender.mode = ""; await sender.press("back");
    },
    async "opened from inside a zip, without the other files: it says what to do"() {
      const alone = path.join(folder, "index.html");
      fs.copyFileSync(PAGE, alone);
      const t = await Tab.open("", "", alone);
      assert.match(await t.get("document.body.innerText"), /extract the whole folder/);
      problems.length = 0;
    },
    async "opened from a web address once, it works without internet, and takes a newer page when there is one"() {
      const site = path.join(folder, "site");
      fs.cpSync(path.dirname(PAGE), site, {recursive: true});
      const serve = port => new Promise(done => {
        const s = http.createServer((q, r) => {
          const file = path.join(site, new URL(q.url, "http://x").pathname.replace(/\/$/, "/index.html"));
          if (!fs.existsSync(file)) { r.statusCode = 404; r.end(); return; }
          r.setHeader("Content-Type", file.endsWith(".js") ? "text/javascript" : "text/html"); r.setHeader("Cache-Control", "no-store"); r.end(fs.readFileSync(file));
        }).listen(port, "127.0.0.1", () => done(s));
      });
      let server = await serve(0);
      const {port} = server.address(), stop = () => new Promise(done => { server.close(done); server.closeAllConnections(); });
      const t = await Tab.open("listener", "", `http://127.0.0.1:${port}/`);
      await t.get("navigator.serviceWorker.ready.then(() => 0)");
      await t.until("!!navigator.serviceWorker.controller", x => x);
      await stop();
      await t.call("Page.navigate", {url: `http://127.0.0.1:${port}/?setting=quick`});
      await t.until("location.search + speed + now.state", x => x === "?setting=quickquickhome");
      fs.appendFileSync(path.join(site, "index.html"), "<i id=newer></i>");
      server = await serve(port);
      await t.call("Page.navigate", {url: `http://127.0.0.1:${port}/`});
      await t.until("!!document.getElementById('newer')", x => x);
      // one file of the next version cannot be had: then all of them stay as they were
      fs.appendFileSync(path.join(site, "index.html"), "<i id=newest></i>"); fs.renameSync(path.join(site, "pico.js"), path.join(site, "gone.js"));
      await t.call("Page.navigate", {url: `http://127.0.0.1:${port}/?half`});
      await t.until("location.search + !!document.getElementById('newest') + now.state", x => x === "?halffalsehome");
      await stop();
      await t.call("Page.navigate", {url: `http://127.0.0.1:${port}/?again`});
      await t.until("location.search + !!document.getElementById('newer') + now.state", x => x === "?againtruehome");
    },
    async "every state fits a phone, upright and sideways, and a small window"() {
      const t = await Tab.open("sender"), long = "A rather long message, as people like to send. ".repeat(3);
      const states = {home: ["", "{state: 'home'}"], choosing: ["send", "{state: 'choosing'}"], ready: ["send", "{state: 'ready'}"], lit: ["send", "{state: 'lit'}"],
        sent: ["send", `{state: 'sent', parts: ['${long}'], text: 'Sent. The other computer shows it when it arrives.', bits: ['579 flashes', '17 ms in the air'], retry: 'Send again'}`],
        problem: ["listen", `{state: 'problem', parts: ['${long}'], text: 'Another program or tab is using this Pico. Close it, then choose the Pico again. On Linux, your user may also need to join the dialout group.', retry: 'Choose the Pico'}`],
        aiming: ["listen", "{state: 'aiming', volts: 1.23, text: 'Not aimed yet. Move the laser until this is above 3 V.'}"],
        picture: ["listen", "{state: 'arrived', kind: 'picture', n: 7, parts: [], picture: pic.draw(new Map([[0, new Uint8Array([50, 40, 30, 0, 0, 255, 0])]]), 2)[0], save: {name: 'picture.jpg', data: new Uint8Array(1)}, text: 'Arrived by light', bits: ['6 blocks, all checked', '12:34:56 PM']}"],
        file: ["listen", "{state: 'arrived', kind: 'file', n: 8, parts: ['a-long-file-name-without-any-spaces-in-it-at-all-2027.tar.gz'], map: '9'.repeat(300), save: {name: 'x', data: new Uint8Array(1)}, text: 'Arrived by light. Open it only if you trust who sent it.', bits: ['999 KB', '6,000 blocks, all checked', '12:34:56 PM']}"],
        going: ["send", "{state: 'sending', kind: 'file', n: 9, parts: ['a-long-file-name-without-any-spaces-in-it-at-all-2027.tar.gz'], text: 'Sending', bits: ['999 KB', '50% sent'], retry: 'Stop sending'}"],
        arrived: ["listen", `{state: 'arrived', kind: 'text', n: 10, parts: ['${TEXT}'], text: 'Arrived by light', bits: ['6 blocks, all checked']}`]};
      const wrong = [];
      for (const [width, height] of [[320, 568], [375, 667], [667, 375], [640, 360], [1920, 1080], [320, 256]]) {
        await t.call("Emulation.setDeviceMetricsOverride", {width, height, deviceScaleFactor: 2, mobile: width < 700});
        for (const [name, [job, state]] of Object.entries(states)) {
          await t.get(`job = ${JSON.stringify(job)}, show(${state}), $("typed").value = ${JSON.stringify(name === "ready" ? "one\ntwo\nthree\nfour" : "")}, ready(), new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))`);
          const bad = await t.get(`(() => {
            const seen = ["job", "blink", "back", "message", "picture", "map", "line", "sender", "listener", "save", "again", "attach", "typed", "send", "laser", "speed", "copy", "safety"].map(id => [id, $(id).getBoundingClientRect()]).filter(([, r]) => r.width && r.height), bad = [];
            if (document.documentElement.scrollWidth > innerWidth) bad.push("wider than the window");
            if (innerHeight > 300 && document.documentElement.scrollHeight > innerHeight) bad.push("taller than the window");
            for (const [id, r] of seen) if (r.left < 0 || r.top < 0 || r.right > innerWidth + 16 || r.bottom > Math.max(innerHeight, document.documentElement.scrollHeight)) bad.push(id + " is cut off");
            for (const [a, r] of seen) for (const [b, q] of seen) if (a < b && r.left < q.right - 1 && q.left < r.right - 1 && r.top < q.bottom - 1 && q.top < r.bottom - 1) bad.push(a + " is over " + b);
            return bad;
          })()`);
          wrong.push(...bad.map(b => `${width}x${height} ${name}: ${b}`));
          if (width < 700 && height !== 568) await t.picture(`${width}-${name}`);
        }
      }
      assert.deepEqual(wrong, []);
    },
    async "no Pico chosen, and a browser without Web Serial"() {
      const t = await Tab.open("sender");
      await t.get("nothingToChoose = true, 0"); await t.press("sender");
      await t.shows("The Pico is not ready");
      const old = await Tab.open("", "delete Navigator.prototype.serial");
      await old.shows("This browser can\u2019t reach the Pico");
      assert.equal(await old.get("$('pick').hidden"), true);
      assert.match(await old.get("$('line').textContent"), /Open this page in Chrome, Edge or Firefox on a computer/);
      await old.picture("unable");
      const plain = await Tab.open("", "delete Navigator.prototype.serial; Object.defineProperty(window, 'isSecureContext', {value: false})");
      await plain.until("$('line').textContent", x => /secure page.*Open index.html.*https/.test(x));
    },
    async "closing the page while it sends: it asks first, and then the laser goes off"() {
      await sender.get("$('back').hidden || $('back').click()"); await sender.press("sender"); await sender.state("ready");
      await listener.get("$('back').hidden || $('back').click()"); await listener.press("listener"); await listener.state("waiting");
      await sender.get("attach([new File([new Uint8Array(200000)], 'long.bin')])");
      await sender.until("$('line').textContent", x => /[2-9]% sent.*about \d+ (s|min) left/.test(x), 20);
      await sender.call("Page.close").catch(() => {});
      for (const end = Date.now() + 5000; !dialogs.length && Date.now() < end;) await sleep(20);
      assert.deepEqual(dialogs, ["beforeunload"]);
      await sender.call("Page.handleJavaScriptDialog", {accept: true});
      await sleep(500);
      const sent = air.sent;
      await sleep(700);
      assert.ok(air.sent === sent && performance.now() > air.free, "nothing more is sent");
      // and while it is held on for aiming
      const t = await Tab.open("sender");
      await t.press("sender"); await t.state("ready"); await t.press("laser"); await listener.state("aiming");
      await t.call("Page.close").catch(() => {});
      await sleep(600);
      assert.equal(air.volts(), 10);
      await listener.until("now.state", x => x !== "aiming");
      assert.equal(dialogs.length, 1);
    },
  },
};
if (emulated === "blocked") {
  for (const name of Object.keys(tests).slice(2)) delete tests[name];
  tests["no light gets through, so nothing is shown"] = async () => {
    await sender.send("HELLO EARTH"); await sender.state("sent");
    await sender.get("attach([new File(['HELLO EARTH'], 'hello.txt')])"); await sender.until("now.state + now.kind", x => x === "sentfile");
    await sender.get("(async () => { const c = document.createElement('canvas'); c.width = c.height = 64; c.getContext('2d').fillRect(0, 0, 40, 40); attach([new File([await new Promise(r => c.toBlob(r))], 'a.png')]); })()");
    await sender.until("now.state + now.kind", x => x === "sentpicture");
    await sleep(8000);
    assert.deepEqual([await listener.text(), await listener.get("now.n")], ["Waiting for a message", undefined]);
  };
}
if (emulated === "auto") {
  for (const name of Object.keys(tests).slice(2)) delete tests[name];
  tests["auto, through the Pico's own program"] = async () => {
    await sender.press("back"); await sender.shows("Laser Link");
    await sender.call("Page.navigate", {url: pathToFileURL(PAGE).href + "?setting=auto"});
    await sender.until("location.search + (typeof speed === 'undefined' ? '' : speed)", x => x === "?setting=autoauto");
    await sender.press("sender"); await sender.state("ready");
    await sender.get("window.bytes = crypto.getRandomValues(new Uint8Array(5000)), attach([new File([bytes], 'auto.bin')])");
    await listener.until("now.state", x => x === "arrived", 400);
    console.log("     whole when the sending page says: " + await sender.get("now.state + ' ' + $('line').textContent"));
    assert.ok(await listener.get("[...now.save.data].join()") === await sender.get("bytes.join()"), "the same bytes");
    await sender.until("now.state", x => x === "sent", 400);
  };
}
if (emulated === "fine") {
  for (const name of Object.keys(tests).slice(2)) delete tests[name];
  tests["every setting, through the Pico's own program"] = async () => {
    for (const s of ["safe", "quick", "fast", "faster", "fastest"]) {
      await sender.get(`window.usual = window.usual || ow.plan, ow.plan = (m, n, _, ...more) => usual(m, n, "${s}", ...more), 0`);
      await sender.send(s + " " + TEXT.slice(0, 200)); await listener.shows(s + " " + TEXT.slice(0, 200)); await sender.state("sent");
    }
  };
}
let bad = 0;
try {
  for (const [name, test] of Object.entries(tests)) {
    const start = Date.now();
    try { await test(); console.log(`ok   ${name}  (${((Date.now() - start) / 1000).toFixed(1)} s)`); } catch (e) { bad++; console.log(`FAIL ${name}\n     ${e.message}`); if (!process.argv.includes("--all")) break; }
  }
  if (problems.length) { bad++; console.log("FAIL errors on the page:", problems); }
} finally {
  await Promise.race([call("Browser.close").catch(() => {}), sleep(3000)]);
  setTimeout(() => chrome.kill(), 3000);
  link.close(); socket.close();
  await new Promise(done => { if (chrome.exitCode !== null) done(); else chrome.on("exit", done); });
  try { fs.rmSync(folder, {recursive: true, force: true, maxRetries: 5, retryDelay: 200}); } catch {}
}
process.exit(bad ? 1 : 0);
