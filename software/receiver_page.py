"""A page in the browser that shows a message as it arrives over the light.

python receiver_page.py          opens the page. The Pico can be unplugged and plugged back in at any time
python receiver_page.py --demo   simulated beam, no hardware needed

The big text is only ever what the receiver decoded. Only one program can use the Pico at a time.
Closing the page lets go of it. Ctrl+C stops the program.
"""
import argparse
import os
import sys
import threading
import time
import webbrowser

import check_parts as cp
import dashboard
from link import EdgeLink, NoSignal

PAGE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "receiver_page.html")
BEAT = 1.0                  # seconds between checks that the Pico is still there
MOST = 4000                 # bytes in one message


def runs(pieces):
    """{first byte: data} -> the text decoded so far, with None wherever something is still missing in between"""
    out, end = [], 0
    for start in sorted(pieces):
        if start > end or not out:
            if start > end:
                out.append(None)
            out.append(b"")
        out[-1] += pieces[start][max(0, end - start):]
        end = max(end, start + len(pieces[start]))
    return [r if r is None else readable(r) for r in out]


def readable(data):
    """Bytes -> text. A letter or emoji cut in half at either end waits for its other half."""
    while data and data[0] & 0xC0 == 0x80:
        data = data[1:]
    for n in range(1, min(4, len(data) + 1)):
        first = data[-n]
        if first & 0xC0 != 0x80:                # the first byte of the last letter says how long the letter is
            if n < (1 if first < 0x80 else 2 if first < 0xE0 else 3 if first < 0xF0 else 4):
                data = data[:-n]
            break
    return data.decode("utf-8", "replace")


class Receiver(dashboard.Meter):
    """The only thread that touches the Pico. It holds the port only while a page is open.

    The display half (clear, blocks, finish) is told only what the receiver decoded, never what was typed.
    deliver() is the sending half: with a second Pico, a loop that listens takes its place."""

    def __init__(self, connect, demo=False):
        super().__init__(connect, demo)
        self.link = self.typed = None
        self.again, self.beat, self.pieces = False, 0, {}
        self.now = {"id": 0, "n": 0, "demo": demo, "state": "connecting", "text": "", "busy": False, "beam": None, "laser": False, **self.blank()}

    # ---- display: what the receiver decoded
    @staticmethod
    def blank():
        return {"parts": [], "share": 0, "stats": None, "volts": None, "aimed": False}

    def clear(self):
        self.pieces = {}
        self.tell(state="waiting", text="", n=self.now["n"] + 1, **self.blank())

    def blocks(self, new, share):
        """Called after every burst with the blocks that arrived in it"""
        if new:
            self.pieces.update(new)
            self.tell(state="arriving", parts=runs(self.pieces), share=share)

    def finish(self, got, st):
        """got: the whole message, or None if it did not all arrive"""
        stats = {"flashes": st["flashes"], "lost": st["lost"], "seconds": st["seconds"], "kbits": None}
        if got is not None:
            stats["kbits"] = len(got) * 8000 / max(st["air_us"], 1)
            self.tell(state="arrived", parts=[got.decode("utf-8", "replace")], share=1, stats=stats)
        else:
            dark = not self.pieces and st["lost"] > 0.75 * st["flashes"]        # the same limit as the beam test
            parts, have = self.now["parts"], sum(map(len, self.pieces.values()))
            if have and max(b + len(p) for b, p in self.pieces.items()) < round(have / self.now["share"]):
                parts = parts + [None]              # the end is missing too
            self.tell(state="nolight" if dark else "failed", parts=parts, stats=stats)

    # ---- sending: one Pico does both for now
    def ask(self, message):
        """The page wants to send this. -> False if the beam is not ready"""
        with self.new:
            if self.now["busy"] or not self.link:
                return False
            self.typed = message
            self.tell(busy=True)
            return True

    def deliver(self, message):
        self.dark()
        self.clear()
        self.finish(*self.link.send(message, self.blocks))

    # ---- the Pico
    def drop(self, state, text=""):
        self.dark()
        with self.new:                              # so that ask() and press() cannot leave anything behind for later
            beam, self.beam, self.link, self.typed, self.again, self.lit = self.beam, None, None, None, False, False
        if beam:
            try:
                beam.close()
            except OSError:
                pass
        if (state, text) != (self.now["state"], self.now["text"]):
            self.tell(state=state, text=text, busy=False, beam=None, **self.blank())

    def test(self):
        """Test the beam and pick the speed"""
        self.tell(busy=True)
        self.link, self.again = None, False
        self.dark()
        self.tell(state="testing", text="", busy=True, beam=None, **self.blank())
        link = EdgeLink(self.beam)
        try:
            link.tune()
        except NoSignal:
            self.tell(state="nolight", busy=False)
            return
        self.link = link
        self.tell(state="waiting", busy=False, beam={"kbits": link.speed, "wobble": link.wobble_ns})

    def free(self):
        return not self.now["busy"] and not self.again

    def aim(self):
        """Keep the laser on, and show what the sensor makes of it"""
        self.beam.hold()
        v = self.beam.volts()
        if self.due() or not self.now["laser"]:
            self.tell(state="aiming", text="", laser=True, **{**self.blank(), "volts": v, "aimed": v > dashboard.AIMED})

    def step(self):
        """One thing to do. -> seconds to wait"""
        if not self.watched():
            self.drop("connecting")
            return 0.1
        try:
            if not self.beam:
                self.beam = self.connect()
                self.test()
            elif self.again and self.viewers:
                self.test()
            elif self.typed is not None:
                message, self.typed = self.typed, None
                self.deliver(message)
                self.tell(busy=False)
            elif self.holding():
                self.aim()
                return 0.005
            elif self.now["laser"]:
                self.again = not self.cut           # let go of: the aim may have changed, so test the beam again
                self.dark()
                if self.cut:                        # nobody pressed the button, so nobody expects flashes either
                    self.tell(state="waiting" if self.link else "nolight", **self.blank())
            elif time.time() - self.beat > BEAT:
                self.beam.volts()                   # no light: only asks whether the Pico is still there
            else:
                return 0.02
            self.beat = time.time()
            return 0
        except dashboard.Unplugged:
            self.drop("unplugged")
        except cp.SetupProblem as e:
            words = str(e)
            if words.startswith("Another program"):
                words = words.split(". ")[0] + ". Close Thonny, the dashboard page or any check that is running"
            self.drop("problem", words.replace(", and run this again", "").replace(" and run this again", ""))
        except (OSError, ValueError) as e:
            # link.py explains what the Pico did wrong. Anything else means the cable came out
            self.drop("problem" if "Pico" in str(e) else "unplugged", str(e) if "Pico" in str(e) else "")
        return dashboard.RETRY


def handler(receiver):
    class Handler(dashboard.handler(receiver)):
        """The dashboard's checks and live updates, with this page's own addresses"""

        def do_GET(self):
            if self.ours() and self.path == "/":
                with open(PAGE, "rb") as f:
                    self.reply(200, f.read(), "text/html")
            elif self.ours() and self.path.split("?")[0] != "/live":
                self.reply(404)
            else:
                super().do_GET()

        def do_POST(self):
            # another website cannot add this header, so it cannot fire the laser
            if not self.ours() or self.headers.get("X-Dashboard") != "1":
                self.reply(403)
            elif self.laser():
                pass
            elif self.path == "/test":
                receiver.again = True
                self.reply(204)
            elif self.path == "/send":
                size = self.headers.get("Content-Length", "")
                if not size.isdecimal() or int(size) > MOST:
                    self.reply(413)
                    return
                message = self.rfile.read(int(size))
                try:
                    ok = message.decode().strip()
                except ValueError:
                    ok = False
                self.reply(400 if not ok else 204 if receiver.ask(message) else 409)
            else:
                self.reply(404)
    return Handler


def start(connect, demo=False, web_port=0):
    """-> (server, receiver), both running"""
    receiver = Receiver(connect, demo)
    server = dashboard.Server(("127.0.0.1", web_port), handler(receiver))
    receiver.start()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, receiver


def main():
    ap = argparse.ArgumentParser(description="Shows a message in the browser as it arrives over the light")
    ap.add_argument("--demo", action="store_true", help="simulated beam, no hardware needed")
    ap.add_argument("--port", help="serial port, found automatically if left out")
    ap.add_argument("--web-port", type=int, default=8766, help="the page's port on this computer (default 8766)")
    ap.add_argument("--no-open", action="store_true", help="do not open the browser")
    a = ap.parse_args()
    address = f"http://127.0.0.1:{a.web_port}"
    try:
        server, receiver = start(dashboard.DemoPico if a.demo else lambda: dashboard.real(a.port), a.demo, a.web_port)
    except OSError:
        sys.exit(f"Port {a.web_port} is taken. The page may already be running: open {address}\n"
                 f"Or use another: python receiver_page.py --web-port {a.web_port + 1}")
    print(("SIMULATED beam, not a real one\n" if a.demo else "") + f"Receiver page: {address}\n"
          "Close the page to free the Pico for other programs. Press Ctrl+C here to stop")
    if not a.no_open:
        webbrowser.open(address)
    try:
        while True:
            time.sleep(0.5)
    except KeyboardInterrupt:
        dashboard.stop(server, receiver)
        print("Stopped")


if __name__ == "__main__":
    main()
