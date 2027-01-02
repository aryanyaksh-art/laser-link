"""The page on the receiving laptop: shows every message as it arrives over the light. The other laptop runs send_page.py.

python listen_page.py          opens the page. The Pico can be unplugged and plugged back in at any time
python listen_page.py --demo   no hardware: simulated light from  python send_page.py --demo  on the same computer

The big text is only ever what the receiver decoded and checked. With the sender's laser held on, the page shows the sensor's voltage.
"""
import time

import dashboard
import oneway
import station
from receiver_page import runs

LIGHT = 1.0                 # volts on the sensor that room light does not reach: somebody is aiming
GAVE_UP = 1.5               # seconds without any readable block before the page says that a part is missing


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
        self.last = None                                # the last message, to show again after aiming
        self.fresh = self.bright = self.heard = 0       # when the last block came, since when it is bright, blocks heard so far

    def let_go(self):
        source, self.source = self.source, None
        if source:
            source.close()

    # ---- what oneway.Listener calls
    def block(self, number, total, parts):
        if self.number != number:
            self.number = number
            self.tell(n=self.now["n"] + 1, text="", **self.blank())
        found, whole = pieces(parts, total)
        self.tell(state="arriving", parts=runs(found) + ([] if whole else [None]), share=len(parts) / total)

    def message(self, data, st):
        self.number = None
        self.last = dict(state="arrived", parts=[data.decode("utf-8", "replace")], share=1,
                         stats={"bytes": len(data), "blocks": st["blocks"], "ppm": st["clock"] * 1e6, "count": len(self.ear.done)})
        self.tell(**self.last)

    def sensor(self, v):
        t, state = time.monotonic(), self.now["state"]
        if self.heard != self.ear.stats["blocks"]:              # repeated ones count too
            self.heard, self.fresh = self.ear.stats["blocks"], t
        if v < LIGHT:
            self.bright = 0
            if state == "aiming":
                self.tell(**{"state": "waiting", "text": "", "n": self.now["n"] + 1, **self.blank(), **(self.last or {})})
        elif not self.bright or t - self.fresh < 1:             # a long message can be caught lit many times in a row
            self.bright = t
        elif t - self.bright > 0.25 and state != "aiming":
            self.number = None
            self.tell(state="aiming", text="", **self.blank())
        if state == "arriving" and t - self.fresh > GAVE_UP:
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
