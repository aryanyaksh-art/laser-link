"""Draws banner.svg, same-message.svg and how-it-works.svg. Every flash is where the real code puts it."""
import os, sys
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

def banner():
    c = edgecode.get(3)
    t, times = 0, []
    for on, dark in c.burst(c.split(b"HELLO EARTH, THIS IS SPACE CALLING")):
        times.append((t, on * c.step_us))
        t += (on + dark) * c.step_us
    times = [(t, w) for t, w in times if t + w < 1120 / 1.25]
    save("banner.svg", 1200, 300, text(40, 112, "Laser Link", 64, extra='font-weight="600"')
         + text(42, 156, "Data in the timing of laser flashes, for under $150", 25, DIM)
         + flashes(times, 40, 1.25, 205, 46, RED), "Laser Link: data in the timing of laser flashes")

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

banner()
same_message()
how_it_works()
