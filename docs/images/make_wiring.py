"""Draws wiring-*.svg for build-guide.md. Pins and values are the ones in tests/RESULTS.md."""
import os

BG, INK, DIM, RED, GREY = "#101216", "#e8eaed", "#8b919a", "#ff4d3d", "#6b727c"     # as in make_images.py
BOX, YELLOW, BLUE = "#1b1e24", "#ffd24d", "#6fb3ff"
FONT = "font-family=\"'Segoe UI', 'Helvetica Neue', Arial, sans-serif\""
MID, END = 'text-anchor="middle"', 'text-anchor="end"'

def save(name, w, h, body, title):
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), name), "w", encoding="utf-8", newline="\n") as f:
        f.write(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" role="img" {FONT}><title>{title}</title>'
                f'<rect width="{w}" height="{h}" rx="10" fill="{BG}"/>{body}</svg>\n')

def text(x, y, s, size, fill=INK, extra=""):
    return f'<text x="{x}" y="{y}" font-size="{size}" fill="{fill}" {extra}>{s}</text>'

def wire(*points, c=INK):
    return f'<polyline points="{" ".join(f"{x},{y}" for x, y in points)}" fill="none" stroke="{c}" stroke-width="2.5" stroke-linejoin="round"/>'

def hop(x, y, c=INK):
    """a level wire jumping over an upright one at (x, y)"""
    return (f'<rect x="{x - 9}" y="{y - 3}" width="18" height="6" fill="{BG}"/>{wire((x, y - 14), (x, y + 6))}'
            f'<path d="M{x - 9} {y} a9 9 0 0 1 18 0" fill="{BG}" stroke="{c}" stroke-width="2.5"/>{wire((x, y + 2), (x, y + 14))}')

def dot(x, y):
    return f'<circle cx="{x}" cy="{y}" r="5" fill="{INK}"/>'

def box(x, y, w, h, stroke=GREY, fill=BOX, rx=8):
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}" stroke="{stroke}" stroke-width="2"/>'

def tag(x, y, s, w=60, c=None):
    """a label centred at (x, y): everything with the same label is joined"""
    c = c or {"3V3": BLUE, "VBUS": RED, "GND": GREY}.get(s, INK)
    return box(x - w / 2, y - 14, w, 28, c, rx=14) + text(x, y + 6, s, 17, extra=MID)

def res(x, y, s, flat=False):
    """a resistor centred at (x, y)"""
    if flat:
        return box(x - 30, y - 10, 60, 20, INK, rx=4) + text(x, y - 18, s, 18, extra=MID)
    return box(x - 10, y - 25, 20, 50, INK, rx=4) + text(x + 18, y + 6, s, 18)

def cap(x, y, s, flat=False):
    a, b = [(-5, -16, -5, 16), (5, -16, 5, 16)] if flat else [(-16, -5, 16, -5), (-16, 5, 16, 5)]
    gap = f'<rect x="{x - 5}" y="{y - 5}" width="10" height="10" fill="{BG}"/>'
    return gap + "".join(f'<path d="M{x + p} {y + q} L{x + r} {y + t}" stroke="{INK}" stroke-width="3"/>' for p, q, r, t in (a, b)) \
        + (text(x, y - 24, s, 18, extra=MID) if flat else text(x + 24, y + 6, s, 18))

def head(s, small):
    return text(40, 48, s, 26, extra='font-weight="600"') + text(40, 78, small, 18, DIM)

def rays(x, y, n=3, c=RED):
    """light going right"""
    return "".join(f'<path d="M{x} {y + d} h44 m-10 -6 l10 6 l-10 6" fill="none" stroke="{c}" stroke-width="2.5"/>'
                   for d in range(-12 * (n - 1), 12 * n, 24))

def bulb(x, y, c, left=False):
    """a 5 mm LED or photodiode on its side, base at x"""
    k = -1 if left else 1
    return (f'<path d="M{x} {y - 34} h{8 * k} v6 h{34 * k} a28 28 0 0 {int(not left)} 0 56 h{-34 * k} v6 h{-8 * k} z" '
            f'fill="{BOX}" stroke="{c}" stroke-width="2.5"/>')

def npn(x, y, s):
    """base at (x-34, y), collector at (x+14, y-34), emitter at (x+14, y+34)"""
    return (f'<circle cx="{x}" cy="{y}" r="34" fill="{BOX}" stroke="{GREY}" stroke-width="2"/>'
            + wire((x - 34, y), (x - 10, y)) + wire((x - 10, y - 18), (x - 10, y + 18))
            + wire((x - 10, y - 8), (x + 14, y - 22), (x + 14, y - 36)) + wire((x - 10, y + 8), (x + 14, y + 22), (x + 14, y + 36))
            + f'<path d="M{x + 12} {y + 21} l-12 -1 l6 -10 z" fill="{INK}"/>' + text(x + 44, y + 7, s, 20, extra='font-weight="600"'))

def pico(only=None):
    """only: the pins to colour, without labels"""
    b = box(500, 110, 180, 440, GREY) + box(560, 96, 60, 34, INK, "#2a2e36", 4) + text(590, 119, "USB", 16, DIM, MID)
    b += text(590, 330, "Pico", 26, extra=MID)
    left = {20: ("GP15", RED), **{p: ("GND", DIM) for p in (3, 8, 13, 18)}}
    right = {40: ("VBUS (5 V)", RED), 38: ("GND", DIM), 36: ("3V3", BLUE), 31: ("GP26", YELLOW), 28: ("GND", DIM), 23: ("GND", DIM), 21: ("GP16", RED)}
    for i in range(20):
        y = 130 + 21 * i
        for x, p, names in ((512, i + 1, left), (668, 40 - i, right)):
            name, c = names.get(p, (None, GREY)) if only is None or p in only else (None, GREY)
            b += f'<circle cx="{x}" cy="{y}" r="6" fill="{c if name else BG}" stroke="{c}" stroke-width="2"/>'
            if name and only is None:
                size = 22 if name in ("GP15", "GP16") else 17
                b += text(480 if x < 590 else 700, y + 6, f"{name}, pin {p}", size, INK if size == 22 else c, END if x < 590 else "")
    return b

def one_wire():
    save("wiring-wire.svg", 1180, 640, head("1. One wire", "Join GP15 to GP16. They face each other at the end away from USB.")
         + pico() + wire((512, 529), (512, 590), (668, 590), (668, 529), c=RED) + text(700, 597, "the wire", 20, RED),
         "One wire from Pico pin 20 (GP15) to pin 21 (GP16)")

def legs():
    b = head("Which leg is which", "Check these before you push a part in.")
    # chip, from above
    b += text(150, 130, "MCP6022, from above", 20, extra=MID) + box(100, 165, 100, 190, INK) \
        + f'<path d="M136 165 a14 14 0 0 0 28 0" fill="{BG}" stroke="{INK}" stroke-width="2"/>'
    for i in range(4):
        y = 195 + i * 43
        b += wire((78, y), (100, y)) + wire((200, y), (222, y)) + text(66, y + 6, i + 1, 19, extra=END) + text(234, y + 6, 8 - i, 19)
    b += text(150, 395, "Notch at the top:", 17, DIM, MID) + text(150, 418, "pin 1 is top left", 17, DIM, MID)
    # the two round parts
    for x, name, long_, short, c in ((410, "Red LED", "to GP15", "to 220 ohm", RED), (640, "SFH 213 sensor", "to GND", "to pin 2", BLUE)):
        b += text(x, 130, name, 20, extra=MID)
        b += (f'<path d="M{x - 34} 235 v-8 h6 v-34 a28 28 0 0 1 56 0 v34 v8 z" fill="{BOX}" stroke="{c}" stroke-width="2.5"/>'
              + wire((x - 14, 235), (x - 14, 345)) + wire((x + 14, 235), (x + 14, 318))
              + text(x - 26, 338, "long", 17, DIM, END) + text(x + 26, 314, "short", 17, DIM)
              + text(x - 14, 372, long_, 18, extra=END) + text(x + 14, 345, short, 18)
              + text(x + 38, 226, "flat side", 17, DIM))
    b += text(525, 418, "They go in opposite ways: the sensor's short leg is the cathode", 17, DIM, MID)
    # transistors
    for x, name, order in ((890, "PN2222A", "EBC"), (1070, "P2N2222A", "CBE")):
        b += text(x, 130, name, 20, extra=MID) + f'<path d="M{x - 42} 240 v-50 q0 -22 22 -22 h40 q22 0 22 22 v50 z" fill="{BOX}" stroke="{INK}" stroke-width="2.5"/>'
        b += text(x, 212, "flat side", 16, DIM, MID)
        for i, leg in enumerate(order):
            b += wire((x - 26 + 26 * i, 240), (x - 26 + 26 * i, 325)) + text(x - 26 + 26 * i, 350, leg, 20, extra=MID)
    b += text(980, 395, "Same shape, opposite order. Read the print", 17, DIM, MID) + text(980, 418, "C collector, B base, E emitter", 17, DIM, MID)
    save("wiring-legs.svg", 1180, 450, b, "Leg order of the MCP6022, the LED, the SFH 213 and two kinds of 2222 transistor")

def receiver():
    b = head("2. Receiver", "Everything with the same label is joined. A dot is a join. Wires that cross without a dot are not joined.")
    # pin 1 over the top to pin 5
    b += wire((450, 240), (450, 130), (900, 130), (900, 510), (680, 510)) + dot(450, 240) + res(590, 130, "1k", True)
    # pins 1 and 2
    b += wire((500, 240), (300, 240), (300, 330)) + wire((400, 240), (400, 330)) + res(400, 285, "10k") + cap(300, 285, "22 pF")
    b += wire((500, 330), (110, 330), (110, 540)) + dot(400, 240) + dot(400, 330) + dot(300, 330)
    b += (f'<path d="M92 455 h36 l-18 -32 z" fill="{BOX}" stroke="{BLUE}" stroke-width="2.5"/>' + wire((92, 422), (128, 422), c=BLUE)
          + text(40, 300, "SFH 213 sensor", 18, BLUE) + text(100, 390, "short leg", 16, DIM, END)
          + text(100, 500, "long leg", 16, DIM, END) + tag(110, 554, "GND"))
    b += "".join(f'<path d="M{x} 418 l26 14 m-11 0 l11 0 l-5 -10" fill="none" stroke="{RED}" stroke-width="2.5"/>' for x in (44, 58))
    # pin 3
    b += wire((500, 420), (195, 420), (195, 540))
    for x, s, to in ((385, "10k", "3V3"), (290, "1k", "GND"), (195, "100 nF", "GND")):
        b += wire((x, 420), (x, 540)) + (cap if "nF" in s else res)(x, 480, s) + tag(x, 554, to)
    b += dot(385, 420) + dot(290, 420)
    # pin 4, pin 8
    b += wire((500, 510), (470, 510), (470, 600)) + tag(470, 614, "GND")
    b += wire((680, 240), (840, 240)) + wire((725, 240), (725, 190)) + dot(725, 240) + tag(725, 178, "3V3") + cap(785, 240, "100 nF", True) + tag(850, 240, "GND")
    # pin 7
    b += wire((680, 330), (1080, 330)) + hop(900, 330) + res(980, 330, "100 ohm", True) + tag(1100, 330, "GP16, pin 21", 126, RED)
    b += wire((790, 330), (790, 510)) + dot(790, 330) + dot(790, 510) + res(790, 420, "100k")
    # pin 6
    b += wire((680, 420), (725, 420), (725, 740)) + hop(725, 510) + wire((725, 650), (850, 650)) + dot(725, 650)
    b += f'<path d="M838 643 l12 7 l-12 7 z" fill="{INK}"/>' + cap(725, 700, "100 nF") + tag(725, 754, "GND")
    b += wire((860, 590), (860, 740)) + box(850, 612, 20, 76, INK, rx=4) + tag(860, 580, "3V3") + tag(860, 754, "GND")
    b += text(890, 645, "Potentiometer", 18) + text(890, 670, "set the middle pin to 1.0 V", 17, DIM)
    b += text(890, 695, "test wire: GP26, pin 31", 17, YELLOW)
    # the chip last
    b += box(500, 205, 180, 340, INK) + f'<path d="M574 205 a16 16 0 0 0 32 0" fill="{BG}" stroke="{INK}" stroke-width="2"/>' \
        + text(590, 384, "MCP6022", 22, extra=MID + ' font-weight="600"')
    for i in range(4):
        b += text(514, 247 + 90 * i, i + 1, 20) + text(666, 247 + 90 * i, 8 - i, 20, extra=END)
    save("wiring-receiver.svg", 1180, 800, b, "Receiver wiring: photodiode and MCP6022 to Pico GP16")

def layout():
    """The receiver's board from above, USB on the left, column a at the bottom"""
    X = lambda row: 62 + 17 * row
    Y = {**{c: 210 + 17 * i for i, c in enumerate("jihgf")}, **{c: 329 + 17 * i for i, c in enumerate("edcba")}}
    b = head("Receiver with room for the sensor", "A proposal. Seen from above. Only the sensor moves, and two wires are new.")
    b += box(50, 130, 1110, 334, GREY, BG, 10)
    for y in (150, 167, 427, 444):
        b += "".join(f'<circle cx="{X(r)}" cy="{y}" r="2" fill="{GREY}"/>' for r in range(2, 63) if r % 6 != 1)
    b += "".join(f'<circle cx="{X(r)}" cy="{y}" r="2.5" fill="{GREY}"/>' for r in range(1, 64) for y in Y.values())
    b += "".join(text(X(r), 318, r, 13, DIM, MID) for r in (25, 30, 40, 45, 50, 55, 60))
    # the clear zone
    b += f'<rect x="{X(36.5)}" y="322" width="{X(48.5) - X(36.5)}" height="230" rx="10" fill="{BLUE}" fill-opacity="0.13" stroke="{BLUE}" stroke-width="2" stroke-dasharray="8 6"/>'
    b += text(X(49), 505, "keep clear:", 18, BLUE) + text(X(49), 530, "left rows 37 to 48,", 18, BLUE) + text(X(49), 555, "and the rails beside them", 18, BLUE)
    # what is there already
    b += box(X(1) - 9, Y["h"] - 9, 19 * 17 + 18, Y["c"] - Y["h"] + 18, GREY) + text(X(10.5), 310, "Pico", 24, extra=MID) + text(X(1) + 6, 310, "USB", 15, DIM)
    b += box(X(30) - 9, Y["f"] - 8, 3 * 17 + 18, Y["e"] - Y["f"] + 16, INK) + text(X(31.5), 309, "MCP6022", 13, extra=MID)
    b += box(X(44) - 9, Y["j"] - 9, 52, 62, GREY) + text(X(45), Y["j"] + 27, "knob", 16, DIM, MID)
    for hole, other in (("b30", "b31"), ("c30", "c31"), ("g31", "g33")):
        b += wire((X(int(hole[1:])), Y[hole[0]]), (X(int(other[1:])), Y[other[0]]), c=DIM)
    for hole, y in (("b32", 444), ("c32", 444), ("d32", 427), ("a33", 444), ("j30", 167), ("i30", 150), ("j32", 150)):
        b += wire((X(int(hole[1:])), Y[hole[0]]), (X(int(hole[1:])), y), c=DIM)
    b += text(X(28.5), 372, "parts that", 16, DIM, END) + text(X(28.5), 391, "stay", 16, DIM, END)
    # two wires and the sensor
    for row, to, c, y in ((31, 42, BLUE, Y["d"]), (33, 43, INK, Y["c"])):
        b += f'<path d="M{X(row)} {y} H{X(to)}" fill="none" stroke="{c}" stroke-width="4" stroke-linecap="round"/>'
        b += "".join(f'<circle cx="{X(r)}" cy="{y}" r="5" fill="{c}"/>' for r in (row, to))
    for row, c in ((42, BLUE), (43, INK)):
        b += wire((X(row), Y["a"]), (X(row), 480), c=c) + f'<circle cx="{X(row)}" cy="{Y["a"]}" r="5" fill="{c}"/>'
    m = X(42.5)
    b += f'<path d="M{m - 22} 480 h44 v38 a22 22 0 0 1 -44 0 z" fill="{BOX}" stroke="{BLUE}" stroke-width="2.5"/>'
    b += "".join(f'<path d="M{m + d} 612 v-44 m-6 10 l6 -10 l6 10" fill="none" stroke="{RED}" stroke-width="2.5"/>' for d in (-14, 0, 14)) + text(m + 30, 600, "light", 18, RED)
    b += text(60, 500, "Blue wire: d31 (pin 2) to d42", 18, BLUE) + text(60, 528, "White wire: c33 (GND) to c43", 18) + text(60, 556, "Sensor: short leg a42, long leg a43,", 18, DIM) + text(60, 582, "bent out over the left edge", 18, DIM)
    b += text(1150, 120, "column j side (right)", 15, DIM, END) + text(1150, 484, "column a side (left)", 15, DIM, END)
    save("layout-receiver.svg", 1210, 640, b, "Proposed receiver board: the sensor moves to rows 42 and 43 with empty space around it")

def led():
    b = head("3. LED test", "The LED stands in for the laser. Hold it against the sensor, tip to tip.")
    b += wire((166, 190), (450, 190)) + tag(110, 190, "GP15, pin 20", 126, RED) + text(440, 178, "long leg", 17, DIM, END)
    b += wire((140, 230), (450, 230)) + tag(110, 230, "GND") + res(270, 230, "", True) + text(270, 268, "220 ohm", 18, extra=MID) + text(440, 256, "short leg", 17, DIM, END)
    b += bulb(450, 210, RED) + text(490, 292, "Red LED", 19, RED, MID) + rays(532, 210)
    b += bulb(668, 210, BLUE, True) + text(632, 292, "SFH 213", 19, BLUE, MID)
    b += wire((668, 190), (770, 190)) + wire((668, 230), (770, 230)) + box(770, 140, 200, 140) + text(870, 204, "Receiver", 22, extra=MID) + text(870, 232, "picture 2", 17, DIM, MID)
    b += wire((970, 210), (1040, 210)) + tag(1100, 210, "GP16, pin 21", 126, RED)
    save("wiring-led.svg", 1180, 330, b, "LED on GP15 through 220 ohm, held against the receiver's photodiode")

def laser():
    b = head("4. Laser and its driver", "This takes the LED's place on GP15. The receiver stays as it is.")
    b += wire((160, 340), (306, 340)) + tag(103, 340, "GP15, pin 20", 126, RED) + res(235, 340, "1k", True) + npn(340, 340, "Q1")
    b += wire((354, 304), (354, 150)) + res(354, 195, "5k") + tag(354, 138, "VBUS") + wire((354, 376), (354, 430)) + tag(354, 444, "GND")
    b += wire((354, 250), (490, 250), (490, 340), (546, 340)) + dot(354, 250) + npn(580, 340, "Q2")
    b += wire((594, 304), (594, 150)) + res(594, 195, "1k") + tag(594, 138, "VBUS") + wire((594, 376), (594, 430)) + tag(594, 444, "GND")
    b += wire((594, 250), (870, 250), c=YELLOW) + dot(594, 250) + text(860, 240, "yellow", 17, YELLOW, END)
    b += wire((770, 300), (870, 300), c=RED) + tag(740, 300, "VBUS") + text(860, 290, "red", 17, RED, END)
    b += wire((770, 350), (870, 350), c=GREY) + tag(740, 350, "GND") + text(860, 340, "black", 17, DIM, END)
    b += box(870, 220, 130, 160, RED) + text(935, 293, "Laser", 22, extra=MID) + text(935, 319, "Adafruit 1056", 16, DIM, MID)
    b += f'<path d="M1000 300 H1085" stroke="{RED}" stroke-width="5"/>' + bulb(1120, 300, BLUE, True) + text(1096, 360, "sensor", 18, BLUE, MID)
    b += text(1096, 430, "Never look into the", 17, RED, MID) + text(1096, 452, "beam or its reflection", 17, RED, MID)
    save("wiring-laser.svg", 1200, 490, b, "Two-transistor laser driver from Pico GP15 to the laser's yellow wire")

def block():
    b = head("5. Block the beam", "Nothing may arrive while your hand is in the way.")
    b += tag(103, 230, "GP15, pin 20", 126, RED) + wire((166, 230), (210, 230)) + box(210, 180, 130, 100) + text(275, 237, "Driver", 20, extra=MID)
    b += wire((340, 230), (380, 230), c=YELLOW) + box(380, 195, 100, 70, RED) + text(430, 237, "Laser", 20, extra=MID)
    b += f'<path d="M480 230 H575" stroke="{RED}" stroke-width="5"/><path d="M660 230 H745" stroke="{GREY}" stroke-width="3" stroke-dasharray="6 8"/>'
    for i, h in enumerate((52, 64, 60, 46)):
        b += f'<rect x="{577 + 20 * i}" y="{205 - h}" width="18" height="{h + 30}" rx="9" fill="{INK}"/>'
    b += f'<rect x="577" y="195" width="78" height="88" rx="20" fill="{INK}"/><path d="M582 262 l-26 -34" stroke="{INK}" stroke-width="17" stroke-linecap="round"/>'
    b += text(616, 316, "your hand", 18, extra=MID) + text(700, 180, "no light", 17, DIM, MID)
    b += bulb(790, 230, BLUE, True) + wire((790, 230), (830, 230)) + box(830, 180, 130, 100) + text(895, 237, "Receiver", 20, extra=MID)
    b += wire((960, 230), (1010, 230)) + tag(1073, 230, "GP16, pin 21", 126, RED)
    b += f'<path d="M40 340 v14 h440 v-14 M720 340 v14 h416 v-14" fill="none" stroke="{GREY}" stroke-width="2"/>'
    b += text(260, 384, "sending wires", 18, DIM, MID) + text(612, 362, "keep apart", 20, extra=MID) + text(928, 384, "receiving wires", 18, DIM, MID)
    save("wiring-block.svg", 1180, 420, b, "A hand blocks the beam between the laser and the sensor")

def sender():
    b = head("6. Sender board", "The same laser driver on a second breadboard, with its own Pico. Nothing joins it to the receiver's board.")
    b += f'<g transform="translate(-330 0)">{pico((20, 23, 40))}</g>'
    # GP15 and the two rails
    b += wire((182, 529), (182, 600), (430, 600), (430, 340), (526, 340), c=RED) + res(478, 340, "1k", True)
    b += text(150, 536, "GP15, pin 20", 22, extra=END)
    b += wire((338, 130), (900, 130), (900, 300), (960, 300), c=RED) + text(370, 118, "VBUS (5 V), pin 40", 17, RED)
    b += wire((338, 487), (930, 487), (930, 350), (960, 350), c=GREY) + hop(430, 487, GREY).replace(INK, RED) + text(600, 515, "GND, pin 23", 17, DIM)
    # the driver
    b += npn(560, 340, "Q1") + wire((574, 304), (574, 130)) + res(574, 195, "5k") + wire((574, 376), (574, 487))
    b += wire((574, 250), (690, 250), (690, 340), (726, 340)) + npn(760, 340, "Q2")
    b += wire((774, 304), (774, 130)) + res(774, 195, "1k") + wire((774, 376), (774, 487))
    b += wire((774, 250), (960, 250), c=YELLOW) + hop(900, 250, YELLOW).replace(INK, RED)
    b += "".join(dot(*p) for p in ((574, 250), (774, 250), (574, 130), (774, 130), (574, 487), (774, 487)))
    # the laser
    b += text(955, 240, "yellow", 17, YELLOW, END) + text(955, 325, "red", 17, RED, END) + text(922, 376, "black", 17, DIM, END)
    b += box(960, 220, 130, 160, RED) + text(1025, 293, "Laser", 22, extra=MID) + text(1025, 319, "Adafruit 1056", 16, DIM, MID)
    b += f'<path d="M1090 300 H1190" stroke="{RED}" stroke-width="5"/>'
    b += text(1065, 560, "Never look into the", 17, RED, MID) + text(1065, 582, "beam or its reflection", 17, RED, MID)
    save("wiring-sender.svg", 1200, 640, b, "Sender board: a second Pico with the two-transistor laser driver")

if __name__ == "__main__":
    for draw in (one_wire, legs, receiver, led, laser, block, sender, layout):
        draw()
