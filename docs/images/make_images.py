"""Draws banner.svg, numbers.svg, speeds.svg, same-message.svg and how-it-works.svg.
Every flash is where the real code puts it, and every speed comes from the saved real-laser run."""
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "software"))
import codec
import edgecode
BG, INK, DIM, RED, GREY = "#101216", "#e8eaed", "#8b919a", "#ff4d3d", "#6b727c"
FONT = "font-family=\"'Segoe UI', 'Helvetica Neue', Arial, sans-serif\""

def save(name, w, h, body, title):
    with open(os.path.join(HERE, name), "w", encoding="utf-8", newline="\n") as f:
        f.write(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" role="img" {FONT}><title>{title}</title>'
                f'<rect width="{w}" height="{h}" rx="10" fill="{BG}"/>{body}</svg>\n')

def text(x, y, s, size, fill=INK, extra=""):
    return f'<text x="{x:.1f}" y="{y}" font-size="{size}" fill="{fill}" {extra}>{s}</text>'

def flashes(times, x0, scale, y, h, colour):
    """times in us; every flash is 10 us wide"""
    return "".join(f'<rect x="{x0 + t * scale:.1f}" y="{y}" width="{w * scale:.1f}" height="{h}" fill="{colour}"/>' for t, w in times)

MESSAGE = "HELLO EARTH, THIS IS SPACE CALLING"          # the first message sent by laser
RUN = os.path.join(HERE, "..", "..", "measurements", "2026-12-31_183018.json")

def banner():
    """The first laser message crossing from the laser to the sensor, and the letters coming out. It loops."""
    c = edgecode.get(3)
    t, times = 0, []
    for on, dark in c.burst(c.split(MESSAGE.encode())):
        times.append((t, on * c.step_us))
        t += (on + dark) * c.step_us
    k, x1, x2, y = 1.5, 118, 882, 218
    times = [(a, w) for a, w in times if a + w < 800]
    letters = (x2 - x1 - 13.2) * len(MESSAGE) / (len(MESSAGE) - 1)      # so that each step shows one whole letter
    wide = (times[-1][0] + times[-1][1] + 14) * k
    beam = flashes(times, x1, k, y - 7, 14, RED)
    css = f"""<style>
.beam {{ animation: go 16s linear infinite }}
.letters {{ animation: read 16s steps({len(MESSAGE)}) infinite }}
@keyframes go {{ from {{ transform: translateX(-{wide:.0f}px) }} to {{ transform: none }} }}
@keyframes read {{ 0% {{ transform: translateX(-{letters:.1f}px) }} 70%, 100% {{ transform: none }} }}
@media (prefers-reduced-motion: reduce) {{ .beam, .letters {{ animation: none }} }}
</style>"""
    body = (css + f'<defs><clipPath id="air"><rect x="{x1}" y="{y - 20}" width="{x2 - x1}" height="40"/></clipPath>'
            f'<clipPath id="read"><rect class="letters" x="{x1}" y="262" width="{letters:.1f}" height="50"/></clipPath>'
            f'<filter id="glow" x="-5%" y="-200%" width="110%" height="500%"><feGaussianBlur stdDeviation="7"/></filter></defs>'
            + text(40, 92, "Laser Link", 68, extra='font-weight="600" letter-spacing="-1.5"')
            + text(42, 134, "Data in the timing of laser flashes", 25, DIM)
            + f'<path d="M{x1} {y}H{x2}" stroke="#3a1f1e" stroke-width="2"/>'
            + f'<g clip-path="url(#air)"><g class="beam"><g filter="url(#glow)" opacity=".55">{beam}<g transform="translate({wide:.0f})">{beam}</g></g>'
            + f'{beam}<g transform="translate({wide:.0f})">{beam}</g></g></g>'
            + f'<rect x="40" y="{y - 21}" width="78" height="42" rx="6" fill="#23272e" stroke="{GREY}"/><rect x="109" y="{y - 11}" width="9" height="22" rx="2" fill="{RED}"/>'
            + f'<rect x="{x2}" y="{y - 21}" width="78" height="42" rx="6" fill="#23272e" stroke="{GREY}"/><path d="M{x2} {y - 11}a11 11 0 0 1 0 22z" fill="{INK}"/>'
            + f'<g clip-path="url(#read)"><text x="{x1}" y="292" font-size="24" fill="{INK}" font-family="Consolas, Menlo, monospace" '
            + f'textLength="{x2 - x1}" lengthAdjust="spacing">{MESSAGE}</text></g>')
    save("banner.svg", 1000, 332, body, "Laser Link: data in the timing of laser flashes")

def real_run():
    with open(RUN, encoding="utf-8") as f:
        return json.load(f)

def numbers(speed, times, blocks, sent):
    cells = [(f"{times:.1f}\u00d7", "as fast as", "on-off keying"), (f"{speed:.0f}", "kbit/s on a", "real laser"),
             (f"{blocks}/{sent}", "blocks arrived,", "none wrong"), ("$144", "CAD for the parts,", "with spares")]
    body = ""
    for i, (big, a, b) in enumerate(cells):
        x = 28 + 196 * i
        body += (f'<path d="M{x - 14} 34V136" stroke="#2b2f37"/>' if i else "") + text(x, 76, big, 44, RED if i == 0 else INK, 'font-weight="600" letter-spacing="-1"')
        body += text(x, 108, a, 19, DIM) + text(x, 132, b, 19, DIM)
    save("numbers.svg", 800, 166, body, "; ".join(f"{a} {b} {c}" for a, b, c in cells))

def speeds(rows):
    """rows: (name, kbit/s, ours). One scale from zero."""
    top, body = max(v for _, v, _ in rows), ""
    for i, (name, v, ours) in enumerate(rows):
        y, w = 40 + 78 * i, 620 * v / top
        body += text(28, y + 8, name, 21, INK if ours else DIM)
        body += f'<path d="M28 {y + 20}h{w - 4:.1f}a4 4 0 0 1 4 4v18a4 4 0 0 1 -4 4H28z" fill="{RED if ours else GREY}"/>'
        body += text(28 + w + 14, y + 41, f"{v:.0f} kbit/s", 22, extra='font-weight="600"' if ours else "")
    save("speeds.svg", 800, 30 + 78 * len(rows) + 10, body, "Speed on the real laser: " + ", ".join(f"{n} {v:.0f} kbit/s" for n, v, _ in rows))

def same_message():
    msg = b"photon"
    bits = "".join(f"{b:08b}" for b in msg)
    c = codec.get(3)
    t, gap = 0, [(0, 10)]
    for i in range(0, 48, 6):
        t += (c.base + int(bits[i:i + 6], 2)) * c.step_us
        gap.append((t, 10))
    onoff, i = [], 0
    while i < 48:
        if bits[i] == "1":
            j = i
            while j < 48 and bits[j] == "1": j += 1
            onoff.append((i * 10, (j - i) * 10)); i = j
        else: i += 1
    end = gap[-1][0] + 10
    e = edgecode.get(3)
    # each edge lands on one of 16 places, counted round and round, so a length is the step from one place to the next
    turn = [edgecode.UNGRAY[int(bits[j:j + 4], 2)] for j in range(0, 48, 4)]
    size = [e.base + (b - a) % e.levels for a, b in zip([0] + turn, turn)]
    edge, at = [], 0
    for on, dark in zip(size[::2], size[1::2]):
        edge.append((at, on * e.step_us))
        at += (on + dark) * e.step_us
    edge.append((at, 10))                                       # the next flash ends the last gap
    at += 10
    k = 1100 / 480
    body = (text(40, 48, "On-off keying: each 10 µs is a 1 or a 0", 22) + flashes(onoff, 40, k, 68, 50, GREY)
            + f'<path d="M40 130H1140" stroke="{GREY}"/>' + text(1140, 158, "480 µs", 20, DIM, 'text-anchor="end"')
            + text(40, 214, "Gap code: each wait carries 6 bits", 22) + flashes(gap, 40, k, 234, 50, RED)
            + f'<path d="M40 296H{40 + end * k:.0f}" stroke="{RED}"/>' + text(40 + end * k, 324, f"{end:.0f} µs", 20, DIM, 'text-anchor="end"')
            + text(40, 380, "Edge code: each flash carries 4 bits, and so does each wait", 22) + flashes(edge, 40, k, 400, 50, RED)
            + f'<path d="M40 462H{40 + at * k:.0f}" stroke="{RED}"/>' + text(40 + at * k, 490, f"{at:.0f} µs", 20, DIM, 'text-anchor="end"'))
    save("same-message.svg", 1180, 516, body, "The same six letters sent three ways")
    print("edge code", round(at), "us, gap code", round(end), "us, on-off keying 480 us")

def how_it_works():
    def box(x, y, name, does):
        return (f'<rect x="{x}" y="{y}" width="260" height="84" rx="8" fill="#1b1e24" stroke="{GREY}"/>'
                + text(x + 130, y + 36, name, 23, extra='text-anchor="middle"')
                + text(x + 130, y + 64, does, 18, DIM, 'text-anchor="middle"'))
    def arrow(x1, x2, y, label=""):
        d = 1 if x2 > x1 else -1
        return (f'<path d="M{x1} {y}H{x2}M{x2 - 9 * d} {y - 6}L{x2} {y}L{x2 - 9 * d} {y + 6}" fill="none" stroke="{DIM}" stroke-width="2"/>'
                + text((x1 + x2) / 2, y - 12, label, 17, DIM, 'text-anchor="middle"'))
    body = (box(40, 40, "Laptop", "adds repair data") + arrow(312, 448, 82, "USB") + box(460, 40, "Pico", "times each flash")
            + arrow(732, 868, 82) + box(880, 40, "Laser", "timed flashes")
            + f'<path d="M1010 136V214" stroke="{RED}" stroke-width="6" stroke-dasharray="10 9"/>' + text(1034, 181, "light", 18, RED)
            + box(880, 226, "Light sensor", "and amplifier") + arrow(868, 732, 268) + box(460, 226, "Pico", "records the signal")
            + arrow(448, 312, 268, "USB") + box(40, 226, "Laptop", "finds, repairs, checks"))
    save("how-it-works.svg", 1180, 350, body, "Laptop to Pico to laser, then light sensor to Pico to laptop")

run = real_run()["results"]
best = next(v for k, v in run.items() if k.startswith("edge 0.2"))["kbps"]
slow = next(v for k, v in run.items() if k.startswith("edge 1.0"))["kbps"]
assert not any(v["wrong"] for v in run.values())
banner()
numbers(best, best / run["on-off keying"]["kbps"], sum(v["arrived"] for v in run.values()), sum(v["sent"] for v in run.values()))
speeds([("On-off keying, the ordinary way", run["on-off keying"]["kbps"], False), ("Gap code, 0.4 \u00b5s steps", run["gap 0.4 us"]["kbps"], False),
        ("Edge code, 1.0 \u00b5s steps", slow, True), ("Edge code, 0.2 \u00b5s steps", best, True)])
same_message()
how_it_works()
