"""The page on the sending laptop: type a message, and the laser sends it. The other laptop runs listen_page.py.

python send_page.py          opens the page. The Pico can be unplugged and plugged back in at any time
python send_page.py --demo   no hardware: simulated light to  python listen_page.py --demo  on the same computer

Nothing comes back over the light, so this page never knows what arrived. It sends every message 3 times.
"Send again" repeats the last one: a receiver that already has it takes no notice, and one that missed a part gets it.
"""
import time

import station
from oneway import ROUNDS, SETTINGS, Sender


class SendPage(station.Station):
    role, idle = "send", "ready"
    addresses = ("/send", "/again", "/laser/on", "/laser/off")

    def __init__(self, connect, demo=False, setting="safe", rounds=ROUNDS):
        super().__init__(connect, demo)
        self.setting, self.rounds = setting, rounds
        self.sender, self.typed, self.last = None, None, None

    def let_go(self):
        with self.new:
            self.sender = self.typed = None             # the last message stays, but it is a new one to the receiver

    def ask(self, message, again=False):
        """The page wants to send this. -> False if the Pico is not ready"""
        with self.new:
            if self.now["busy"] or not self.beam:
                return False
            self.typed = message, again
            self.tell(busy=True)
            return True

    def repeat(self):
        return self.last is not None and self.ask(self.last, True)

    def free(self):
        return not self.now["busy"]

    def deliver(self, message, again):
        self.dark()
        again = again and self.sender is not None
        if not self.sender:
            self.sender = Sender(self.beam)
        self.last = message
        self.tell(state="sending", text="", n=self.now["n"] + 1, **{**self.blank(), "parts": [message.decode()]})
        st = self.sender.send(message, self.setting, self.rounds, again, lambda share: self.tell(share=share))
        self.tell(state="sent", busy=False, share=1,
                  stats={"flashes": st["flashes"], "air": st["air_us"] / 1000, "rounds": self.rounds, "seconds": st["seconds"]})

    def work(self):
        if self.typed is not None:
            (message, again), self.typed = self.typed, None
            self.deliver(message, again)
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
    ap = station.options("Type a message, and the laser sends it", 8767)
    ap.add_argument("--setting", choices=SETTINGS, default="safe", help="the faster ones need a steady beam (default safe)")
    ap.add_argument("--rounds", type=int, default=ROUNDS, help=f"times to send each message (default {ROUNDS})")
    a = ap.parse_args()
    station.run(SendPage(station.DemoSender if a.demo else station.Finder(a.port), a.demo, a.setting, max(1, a.rounds)), a, "send_page")


if __name__ == "__main__":
    main()
