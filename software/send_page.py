"""The page on the sending laptop: type a message, or drop a picture or a file on it, and the laser sends it. The other laptop
runs listen_page.py.

python send_page.py          opens the page. The Pico can be unplugged and plugged back in at any time
python send_page.py --demo   no hardware: simulated light to  python listen_page.py --demo  on the same computer

Nothing comes back over the light, so this page never knows what arrived. After each message it sends twice as many spare parts (spare.py), which fill any holes.
"Send again" repeats the last one: a receiver that already has it takes no notice, and one that missed a part gets it.
Pictures are made smaller first, and cut up so that the other page can show every part as it arrives. Files go as they are.
"""
import os
import time

import picture
import station
from oneway import AUTO, KINDS, ROUNDS, SETTINGS, Sender, room

MOST_FILE = 1_000_000           # bytes. At the safe setting this takes about 2.5 minutes of light
NAME = 120                      # bytes a file name may take


def file_message(name, data):
    """What is sent for a file: the length of its name, its name, and what is in it"""
    stem, dot = os.path.splitext(name.replace("\\", "/").split("/")[-1])
    dot = dot.encode()[:20].decode(errors="ignore")
    name = (stem.encode()[:NAME - len(dot.encode())].decode(errors="ignore") + dot).encode()
    return bytes([len(name)]) + name + data


class SendPage(station.Station):
    role, idle = "send", "ready"
    addresses = ("/send", "/again", "/stop", "/file", "/laser/on", "/laser/off")
    BIGGEST = 40_000_000        # photos straight from a camera

    def __init__(self, connect, demo=False, setting="safe", rounds=ROUNDS, slow=1):
        super().__init__(connect, demo)
        self.setting, self.rounds, self.slow = setting, rounds, slow
        self.sender, self.typed, self.last = None, None, None       # typed, last: (what to send, its kind, a picture or None, what else the page shows)
        self.enough = False

    def let_go(self):
        with self.new:
            self.sender = self.typed = None             # the last message stays, but it is a new one to the receiver

    def ask(self, message, again=False):
        """The page wants to send this. -> False if the Pico is not ready"""
        if isinstance(message, bytes):
            message = message, "text", None, {"parts": [message.decode()]}
        with self.new:
            if self.now["busy"] or not self.beam:
                return False
            self.typed = message, again
            self.tell(busy=True)
            return True

    def attach(self, name, data):
        """The page wants to send this file. -> what is wrong, or nothing"""
        if not data:
            return "That file is empty"
        try:
            message = picture.pack(data, room(self.setting))
            pieces = dict(enumerate(message[i:i + room(self.setting)] for i in range(0, len(message), room(self.setting))))
            item = message, "picture", picture.draw(pieces, len(pieces))[0], {}
        except picture.NotAPicture:
            if name.lower().endswith((".heic", ".heif")):
                return "This kind of photo cannot be read here. Save it as a JPEG first"
            if len(data) > MOST_FILE:
                return f"Too big. {MOST_FILE // 1_000_000} MB is the most for a file that is not a picture"
            item = file_message(name, data), "file", None, {"parts": [name], "size": len(data)}
        return None if self.ask(item) else "The Pico is not ready"

    def repeat(self):
        return self.last is not None and self.ask(self.last, True)

    def free(self):
        return not self.now["busy"]

    def deliver(self, item, again):
        self.dark()
        again = again and self.sender is not None
        if not self.sender:
            self.sender = Sender(self.beam)
        self.last, self.enough = item, False
        message, kind, jpeg, shown = item
        self.tell(state="sending", text="", n=self.now["n"] + 1, **{**self.blank(), "kind": kind, "picture": jpeg and self.put(jpeg), **shown})
        st = self.sender.send(message, self.setting, self.rounds, again, lambda share: self.tell(share=share), kind,
                              lambda: self.enough or self.stopped or not self.watched(), self.slow)
        self.tell(state="cut" if self.enough else "sent", busy=False,
                  stats={"flashes": st["flashes"], "air": st["air_us"] / 1000, "rounds": None if self.enough else self.rounds, "seconds": st["seconds"]})

    def work(self):
        if self.typed is not None:
            (item, again), self.typed = self.typed, None
            self.deliver(item, again)
        elif self.holding():
            self.beam.hold()
            if not self.now["laser"]:
                self.tell(state="aiming", text="", laser=True, **self.blank())
            return 0.02
        elif self.now["laser"]:
            self.dark()
            self.tell(state="ready")
        elif time.time() - self.beat > station.BEAT:
            self.beam.volts()                           # no light: only asks whether the Pico is still there
        else:
            return 0.02
        self.beat = time.time()
        return 0


def main():
    ap = station.options("Type a message, or drop a picture or file, and the laser sends it", 8767)
    ap.add_argument("--setting", choices=[*SETTINGS, AUTO], default="safe", help="the faster ones need a steady beam. auto tries a fast one first (default safe)")
    ap.add_argument("--rounds", type=int, default=ROUNDS, help=f"light for each message, in times what it takes to send it once. The rest is spare parts (default {ROUNDS})")
    ap.add_argument("--slow", type=float, default=1, help="0.1 takes ten times as long, to watch a picture arrive or film it (0.02 at least)")
    a = ap.parse_args()
    station.run(SendPage(station.DemoSender if a.demo else station.Finder(a.port), a.demo, a.setting, max(1, a.rounds), min(1, max(0.02, a.slow))), a, "send_page")


if __name__ == "__main__":
    main()
