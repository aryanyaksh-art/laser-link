"""What the two pages for two Picos share: finding the right Pico, the web page, and a simulated light path.
send_page.py and listen_page.py are the programs to run."""
import argparse
import random
import socket
import sys
import threading
import time
import traceback
import webbrowser
from urllib.parse import quote, unquote

import numpy as np

import check_parts as cp
import dashboard
import receiver_page
from link import DARK, find_picos
from oneway import SETTINGS, Air, bursts

AIR = ("127.0.0.1", 8799)       # where the simulated light goes from one page to the other
BEAT = 1.0                      # seconds between checks that the Pico is still there


class Choose(Exception):
    """More than one Pico could be meant. Holds [(port, number, whether it is free)]"""


def is_free(port):
    import serial
    try:
        serial.serial_for_url(port, exclusive=True).close()
        return True
    except (OSError, ValueError) as e:
        return cp.not_allowed(e)                        # nobody has it, and connecting to it explains what to do


class Finder:
    """Connects to the right Pico. With two plugged in, somebody has to say which is which, once"""

    wait = staticmethod(time.sleep)

    def __init__(self, port=None, opened=dashboard.real, listed=find_picos, free=is_free):
        self.port, self.opened, self.listed, self.free = port, opened, listed, free
        self.chosen = self.at = None                    # chosen: the Pico's own number. at: the port it is on
        self.asked = False                              # asked to choose again, so do not choose by itself

    def __call__(self):
        number = None
        if self.port:
            self.at = self.port
        else:
            self.at, number = self._find()
        beam = self.opened(self.at)
        try:
            beam.check()
        except OSError as e:
            beam.close()
            raise cp.SetupProblem(str(e))
        self.chosen = self.chosen or number             # after a cable comes out, only the same one will do
        return beam

    def _find(self):
        """-> (port, the Pico's own number)"""
        picos = self.listed()
        if not picos:
            raise dashboard.Unplugged
        if self.chosen:
            same = [p for p in picos if p[1] == self.chosen]
            if not same:
                picos = [(*p, self.free(p[0])) for p in picos]
                if any(p[2] for p in picos):            # perhaps it was swapped for another one: ask
                    raise Choose(picos)
                raise dashboard.Unplugged
            return same[0]
        if len(picos) > 1:
            last = None
            for _ in range(4):                          # the other page may only be looking, which takes it a moment too
                picos = [(*p, self.free(p[0])) for p in picos]
                free = [p[:2] for p in picos if p[2]]
                if len(free) != 1 or self.asked or last not in (None, free):
                    raise Choose(picos)
                last, picos = free, [p[:2] for p in picos]
                self.wait(random.uniform(0.03, 0.2))
            return free[0]                              # the other page has the other one
        return picos[0]

    def blink(self, number):
        port = next((p for p, n in self.listed() if n == number), None)
        if port:
            beam = self.opened(port)
            try:
                beam.check()
                beam.blink()
                time.sleep(1.5)                         # closing the port does not stop it, but the next question would wait
            finally:
                beam.close()


class DemoSender:
    """A simulated sending Pico. Its light goes to the listening page's demo on this computer"""

    def __init__(self):
        self.s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

    def check(self):
        pass

    volts = check

    def hold(self):
        self.s.sendto(b"", AIR)

    def transmit(self, pulses):
        self.s.sendto(np.array(pulses, "<f4").tobytes(), AIR)
        time.sleep(0.05)

    def close(self):
        self.s.close()


class DemoEar:
    """A simulated listening Pico, 60 ppm away from the sender, with 6 ns of wobble and 0.5% of flashes lost"""

    def __init__(self):
        self.s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.s.bind(AIR)
        self.s.settimeout(0.05)

    def check(self):
        pass

    def listen(self):
        lit = held = told = 0
        while True:
            try:
                got = self.s.recv(65536)
                if got:
                    air = Air(random.randrange(1 << 30), ppm=60, wobble=0.006, loss=0.005)
                    air.send([("", np.frombuffer(got, "<f4").reshape(-1, 2).tolist(), 0)])
                    yield "runs", air.runs()
                    yield "quiet", None
                else:
                    if time.time() - held > DARK:
                        lit = time.time()
                    held = time.time()
            except socket.timeout:                      # TimeoutError from Python 3.10 on
                pass
            except ConnectionResetError:                # Windows says this when nobody was at the other end
                pass
            if time.time() - told > 0.1:
                told = time.time()
                on = told - held < DARK                 # the aim gets better for 4 seconds
                yield "volts", min(3.29, random.gauss(0.6 + 0.8 * (told - lit), 0.01)) if on else random.gauss(0.32, 0.004)

    def close(self):
        self.s.close()


def warm_up():
    """The fast setting works out some tables the first time, which takes a few seconds"""
    for setting in SETTINGS:
        bursts(b"", 0, setting, 1)


class Station(dashboard.Meter):
    """The only thread that touches the Pico. It holds the port only while a page is open.
    Each page adds work(), which does one thing and says how long to wait"""
    role = idle = ""            # idle: the state to show when connected

    def __init__(self, connect, demo=False):
        super().__init__(connect, demo)
        self.beat, self.blinking = 0, None
        self.now = {"id": 0, "n": 0, "role": self.role, "demo": demo, "state": "connecting", "text": "", "busy": False, "beam": None,
                    "laser": False, "port": None, "picos": [], **self.blank()}

    image = None                # the JPEG on the page now
    saved = None                # (name, what is in it) of a file or picture that arrived whole

    @staticmethod
    def blank():
        """kind: text, file or picture. picture: changes whenever there is a new one to get at /picture. map: how much of each
        part of a file is there, 0 to 9. name, size: of the file. whole: it can be saved"""
        return {**receiver_page.Receiver.blank(), "kind": "text", "picture": None, "map": "", "name": "", "size": None, "whole": False}

    drawn = 0

    def put(self, jpeg):
        """Have this picture ready for the page -> its number"""
        self.image, self.drawn = jpeg, self.drawn + 1
        return self.drawn

    def let_go(self):
        """Stop using the Pico, before the port is closed"""

    def drop(self, state, text="", picos=()):
        self.dark()
        self.let_go()
        with self.new:                                  # so that press() cannot leave anything behind for later
            beam, self.beam, self.lit = self.beam, None, False
        if beam:
            try:
                beam.close()
            except OSError:
                pass
        picos = [{"port": p, "number": n, "free": f} for p, n, f in picos]
        if (state, text, picos) != (self.now["state"], self.now["text"], self.now["picos"]):
            self.tell(state=state, text=text, busy=False, beam=None, picos=picos, port=getattr(self.connect, "at", None), **self.blank())

    def choose(self, number):
        """number: the Pico to use, or None to choose again"""
        if not isinstance(self.connect, Finder):
            return
        self.connect.chosen, self.connect.asked = number or None, not number
        self.changed = True

    changed = False

    def step(self):
        """One thing to do. -> seconds to wait"""
        if not self.watched():
            self.drop("connecting")
            return 0.1
        if self.changed:
            self.changed = False
            self.drop("connecting")
        try:
            if self.blinking:
                number, self.blinking = self.blinking, None
                if not self.beam:
                    try:
                        self.connect.blink(number)
                    except (cp.SetupProblem, OSError):
                        pass                            # the page shows which ones are in use
            if not self.beam:
                self.beam = self.connect()
                self.beat = time.time()
                self.tell(state=self.idle, text="", busy=False, beam=True, picos=[], port=getattr(self.connect, "at", None), **self.blank())
            return self.work()
        except dashboard.Unplugged:
            self.drop("unplugged")
        except Choose as e:
            self.drop("choose", picos=e.args[0])
            return 0.1 if self.blinking or self.changed else 2
        except cp.SetupProblem as e:
            words = str(e)
            if words.startswith("Another program"):
                words = words.split(". ")[0] + ". Close Thonny, or the other page that uses it, or choose the other Pico"
            self.drop("problem", words.replace(", and run this again", "").replace(" and run this again", ""))
        except (OSError, ValueError) as e:
            # link.py explains what the Pico did wrong. Anything else means the cable came out
            self.drop("problem" if "Pico" in str(e) else "unplugged", str(e) if "Pico" in str(e) else "")
        except Exception:                               # without this the page would stand still and say nothing
            traceback.print_exc()
            self.drop("problem", "Something went wrong in the program. It is starting over")
        return dashboard.RETRY


def handler(station):
    class Handler(receiver_page.handler(station)):
        """The same page and checks as receiver_page.py, with these pages' own addresses"""

        def do_GET(self):
            path = self.path.split("?")[0]
            if path not in ("/picture", "/save"):
                super().do_GET()
            elif not self.ours() or self.elsewhere():
                self.reply(403)
            elif path == "/picture":
                self.reply(200, station.image, "image/jpeg") if station.image else self.reply(404)
            elif station.saved:
                name, data = station.saved
                self.reply(200, data, "application/octet-stream", {"Content-Disposition": "attachment; filename*=UTF-8''" + quote(name, safe=""),
                                                                   "X-Content-Type-Options": "nosniff"})
            else:
                self.reply(404)

        def file(self):
            """Answers /file?name, with the file as the body"""
            size = self.headers.get("Content-Length", "")
            if not size.isdecimal() or int(size) > station.BIGGEST:
                self.close_connection = True
                return self.reply(413, f"Too big. {station.BIGGEST // 1_000_000} MB is the most".encode())
            problem = station.attach(unquote(self.path.partition("?")[2]), self.rfile.read(int(size)))
            self.reply(400, problem.encode()) if problem else self.reply(204)

        def do_POST(self):
            # another website cannot add this header, so it cannot fire the laser
            if not self.ours() or self.headers.get("X-Dashboard") != "1":
                self.reply(403)
            elif self.path in ("/choose", "/blink"):
                size = self.headers.get("Content-Length", "")
                number = self.rfile.read(int(size)).decode(errors="replace") if size.isdecimal() and int(size) < 300 else ""
                if self.path == "/choose":
                    station.choose(number)
                elif number:
                    station.blinking = number
                self.reply(204)
            elif self.path == "/again" and self.path in station.addresses:
                self.reply(204 if station.repeat() else 409)
            elif self.path == "/stop" and self.path in station.addresses:
                station.enough = True
                self.reply(204)
            elif self.path.split("?")[0] == "/file" and "/file" in station.addresses:
                self.file()
            elif self.path in station.addresses:
                super().do_POST()
            else:
                self.reply(404)
    return Handler


def start(station, web_port=0):
    """-> the running server"""
    server = dashboard.Server(("127.0.0.1", web_port), handler(station))
    threading.Thread(target=warm_up, daemon=True).start()
    station.start()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def options(about, web_port):
    ap = argparse.ArgumentParser(description=about)
    ap.add_argument("--demo", action="store_true", help="simulated light between the two pages, no hardware needed")
    ap.add_argument("--port", help="serial port of the Pico. If left out it is found, and the page asks if there are two")
    ap.add_argument("--web-port", type=int, default=web_port, help=f"the page's port on this computer (default {web_port})")
    ap.add_argument("--no-open", action="store_true", help="do not open the browser")
    return ap


def run(station, a, name):
    address = f"http://127.0.0.1:{a.web_port}"
    try:
        server = start(station, a.web_port)
    except OSError:
        sys.exit(f"Port {a.web_port} is taken. The page may already be running: open {address}\n"
                 f"Or use another: python {name}.py --web-port {a.web_port + 2}")
    print(("SIMULATED light, no Pico is used\n" if a.demo else "") + f"Page: {address}\n"
          "Close the page to free the Pico for other programs. Press Ctrl+C here to stop")
    if not a.no_open:
        webbrowser.open(address)
    try:
        while True:
            time.sleep(0.5)
    except KeyboardInterrupt:
        dashboard.stop(server, station)
        print("Stopped")
