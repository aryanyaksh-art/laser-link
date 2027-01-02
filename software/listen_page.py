"""The page on the receiving laptop: shows every message as it arrives over the light. The other laptop runs send_page.py.

python listen_page.py          opens the page. The Pico can be unplugged and plugged back in at any time
python listen_page.py --demo   no hardware: simulated light from  python send_page.py --demo  on the same computer

The big text is only ever what the receiver decoded and checked. Pictures fill in as their parts arrive. Files can be saved once
all of it is there and checked. With the sender's laser held on, the page shows the sensor's voltage.
"""
import re
import time

import numpy as np

import dashboard
import oneway
import picture
import station
from receiver_page import runs

LIGHT = 1.0                 # volts on the sensor that room light does not reach: somebody is aiming
OFTEN = 0.06                # seconds between new views of a picture or file that is arriving
CELLS = 300                 # squares to show a file with
GAVE_UP = 1.5               # seconds without any readable block before the page says that a part is missing


def read_file(message):
    """-> (a name that is safe to save, what is in the file). See file_message() in send_page.py"""
    size = message[0] if message else 0
    name = re.sub(r'[\x00-\x1f\x7f<>:"/\\|?*\u200e\u200f\u202a-\u202e\u2066-\u2069]', "_", message[1:1 + size].decode("utf-8", "replace")).strip(" .")
    if re.match(r"(con|prn|aux|nul|com\d|lpt\d)(\.|$)", name, re.I):         # Windows cannot save these
        name = "_" + name
    return name or "file", message[1 + size:]


def pieces(parts, total):
    """{block number: data} -> what runs() in receiver_page.py takes, and whether the end is there"""
    size = max((len(d) for i, d in parts.items() if i < total - 1), default=1 << 20)       # only the last block is shorter
    return {i * size: d for i, d in parts.items()}, total - 1 in parts


class ListenPage(station.Station):
    role, idle = "listen", "waiting"
    addresses = ()

    def __init__(self, connect, demo=False):
        super().__init__(connect, demo)
        self.source = self.ear = self.number = None
        self.shown, self.behind = 0, None               # when a picture or file was last shown, and what came since
        self.last = self.photo = None                   # the last message, and its picture, to show again after aiming
        self.fresh = self.bright = self.heard = 0       # when the last block came, since when it is bright, blocks heard so far

    def let_go(self):
        source, self.source = self.source, None
        if source:
            source.close()

    # ---- what oneway.Listener calls
    def block(self, number, total, parts, kind):
        if self.number != number:
            self.number, self.shown = number, 0
            self.tell(n=self.now["n"] + 1, text="", state="arriving", **{**self.blank(), "kind": kind})
        self.behind = None
        if kind == "text":
            found, whole = pieces(parts, total)
            self.tell(state="arriving", parts=runs(found) + ([] if whole else [None]), share=self.ear.share)
        elif time.monotonic() - self.shown < OFTEN:     # the page cannot show more than this anyway
            self.behind = total, parts, kind
        else:
            self.fill(total, parts, kind)

    def fill(self, total, parts, kind):
        """Show as much of a picture or a file as there is"""
        self.shown, self.behind = time.monotonic(), None
        new = {"state": "arriving", "share": self.ear.share}
        if kind == "picture":
            drawn = picture.draw(parts, total)
            if drawn:
                new["picture"] = self.put(drawn[0])
        else:
            cells = min(total, CELLS)
            at = np.arange(total) * cells // total
            there = np.bincount(at[np.fromiter(parts, int, len(parts))], minlength=cells)
            new["map"] = "".join(map(str, (9 * there // np.bincount(at)).tolist()))
            name = parts.get(0) and read_file(parts[0])[0]
            new["parts"] = [name] if name else []
        self.tell(**new)

    def message(self, data, st):
        kind, self.number, self.behind = st["kind"], None, None
        photo = None
        new = {"state": "arrived", "share": 1, "kind": kind, "whole": kind != "text",
               "stats": {"bytes": len(data), "blocks": st["blocks"], "ppm": st["clock"] * 1e6, "count": self.ear.stats["messages"]}}
        if kind == "text":
            new["parts"] = [data.decode("utf-8", "replace")]
        elif kind == "picture":
            size = len(data) // st["blocks"]
            drawn = picture.draw({i: data[i * size:(i + 1) * size] for i in range(st["blocks"])}, st["blocks"])
            if not drawn:
                return self.tell(state="failed", text="This picture cannot be shown")
            photo = drawn[0]
            self.saved = "picture.jpg", photo
            new["picture"] = self.put(photo)
        else:
            name, inside = self.saved = read_file(data)
            new.update(parts=[name], size=len(inside), map="9" * min(st["blocks"], CELLS))
        self.last, self.photo = new, photo
        self.tell(**new)

    def sensor(self, v):
        t, state = time.monotonic(), self.now["state"]
        if self.heard != self.ear.stats["blocks"]:              # repeated ones count too
            self.heard, self.fresh = self.ear.stats["blocks"], t
        if v < LIGHT:
            self.bright = 0
            if state == "aiming":
                if self.photo:                                  # another one may have arrived in part since
                    self.last = {**self.last, "picture": self.put(self.photo)}
                self.tell(**{"state": "waiting", "text": "", "n": self.now["n"] + 1, **self.blank(), **(self.last or {})})
        elif not self.bright or t - self.fresh < 1:             # a long message can be caught lit many times in a row
            self.bright = t
        elif t - self.bright > 0.25 and state != "aiming":
            self.number = None
            self.tell(state="aiming", text="", **self.blank())
        if state == "arriving" and t - self.fresh > GAVE_UP:
            if self.behind:
                self.fill(*self.behind)
            self.tell(state="failed")
        self.tell(volts=v, aimed=v > dashboard.AIMED, unread=self.ear.stats["unread"])

    def work(self):
        if not self.source:
            self.source, self.ear, self.heard = oneway.hear(self.beam), oneway.Listener(self.message, self.block), 0
        until = time.monotonic() + 0.1
        while time.monotonic() < until:
            kind, value = next(self.source)
            if kind == "volts":
                self.sensor(value)
            else:
                self.ear.take(kind, value)
        return 0


def main():
    a = station.options("Shows every message as it arrives over the light", 8768).parse_args()
    station.run(ListenPage(station.DemoEar if a.demo else station.Finder(a.port), a.demo), a, "listen_page")


if __name__ == "__main__":
    main()
