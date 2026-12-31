"""A live page in the browser: the voltage on the test wire (GP26), and the flashes on request.

python dashboard.py          opens the page. The Pico can be unplugged and plugged back in at any time
python dashboard.py --demo   simulated readings, no hardware needed

Only one program can use the Pico at a time. Closing the page lets go of it. Ctrl+C stops the program.
"""
import argparse
import json
import os
import random
import re
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import check_parts as cp
from link import Demo, find_pico

PAGE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "dashboard.html")
EVERY = 0.08                # seconds between readings
RETRY = 1.0                 # seconds between tries to find the Pico
LINGER = 1.0                # seconds the port stays open after the page closes, so a reload keeps it
TOP = 3.3                   # volts, the most GP26 can read

# For each place the test wire can be: marks to draw on the graph, and what a reading means, as (up to, good, words)
low, high = cp.SHADE_V
POINTS = {
    "pin1": {"name": "Op-amp pin 1", "about": "sensor output",
             "marks": [[low, high, "room light or shade"], [cp.BRIGHT_V, TOP, "bright light"]],
             "means": [(low, False, f"Too low: expected at least {low:.2f} V. Turn the sensor around"),
                       (high, True, "Normal for room light or shade"),
                       (cp.BRIGHT_V, None, "Some light. Shaded, it should drop below %.2f V" % high),
                       (9, True, "Bright light seen")]},
    "pin3": {"name": "Op-amp pin 3", "about": "bias, 0.30 V",
             "marks": [[*cp.PIN3_V, "expected 0.30 V"]],
             "means": [(cp.PIN3_V[0], False, "Too low: expected 0.30 V. Check the 10k to 3V3"),
                       (cp.PIN3_V[1], True, "Right: expected 0.30 V"),
                       (9, False, "Too high: expected 0.30 V. Check the 1k to GND")]},
    "knob": {"name": "Knob, middle pin", "about": "threshold, 1.0 V",
             "marks": [[*cp.KNOB_V, "expected 1.0 V"]],
             "means": [(cp.KNOB_V[0], False, "Turn it up to 1.0 V"),
                       (cp.KNOB_V[1], True, "Right: 1.0 V"),
                       (9, False, "Turn it down to 1.0 V")]},
    "other": {"name": "Somewhere else", "about": "just the voltage", "marks": [], "means": [(9, None, "")]},
}


def meaning(point, v):
    """-> (True if good, False if wrong, None if neither; words)"""
    return next((good, words) for top, good, words in POINTS[point]["means"] if v <= top)


def flashes(beam):
    """Send test flashes and measure them. Anything that could not be measured is None, never a made-up number."""
    m = cp.measure(beam)
    problem = cp.judge(m, "laser")
    r = {"ok": problem == "pass", "title": cp.TITLE[problem], "hint": "", "seen": None, "false": None, "width": None, "wobble": None,
         "at": time.strftime("%H:%M:%S")}
    if problem == "pass":
        r["title"] = "Flashes look good"
    elif problem == "low":
        r["title"], r["hint"] = "Not connected yet", "Nothing arrives at GP16. That is normal until the receiver output and the light are wired."
    else:
        r["hint"] = cp.TRY[problem][1][0]
    if problem not in ("low", "high", "upside", "strange") and m["there"] > 0:
        r["seen"], r["width"] = m["there"], m["width"]
        if m["wobble"]:                         # 0 means the receiver could not time any flash
            r["false"], r["wobble"] = m["false"], m["wobble"]
    return r


class DemoPico:
    """Simulated voltages and flashes. The sensor gets a flashlight every 12 seconds."""

    def __init__(self):
        self.point, self.beam, self.t0 = "pin1", Demo(0.01, 0.05), time.time()

    def volts(self):
        t = time.time() - self.t0
        if self.point == "pin3":
            return random.gauss(0.301, 0.001)
        if self.point == "knob":
            return random.gauss(1.0 + 0.6 * 0.5 ** t, 0.003)
        light = max(0, min(1, 3 - abs(t % 12 - 8)))
        return min(TOP, random.gauss(0.32 + 2.63 * light, 0.006 + 0.03 * light))

    def record(self, pulses):
        return self.beam.record(pulses)

    def close(self):
        pass


class Unplugged(Exception):
    pass


def real(port=None):
    """Connect to the Pico, or say why not"""
    if not (port or find_pico()):
        raise Unplugged
    beam = cp.connect(port)
    beam.s.timeout = 2                          # notice quickly when it stops answering
    beam.close = beam.s.close
    return beam


class Meter(threading.Thread):
    """The only thread that touches the Pico. It holds the port only while a page is open."""

    def __init__(self, connect, demo=False):
        super().__init__(daemon=True)
        self.connect, self.beam = connect, None
        self.viewers, self.left, self.want, self.stopped = 0, 0, False, False
        self.new = threading.Condition()
        self.now = {"n": 0, "id": 0, "demo": demo, "state": "connecting", "text": "", "volts": None, "good": None, "means": "",
                    "point": "pin1", "measuring": False, "flash": None}

    def tell(self, **kw):
        with self.new:
            self.now = {**self.now, **kw, "id": self.now["id"] + 1}
            self.new.notify_all()

    def drop(self, state, text=""):
        """Let go of the port. Old readings go too, so nothing stale is shown as live."""
        beam, self.beam, self.want = self.beam, None, False
        if beam:
            try:
                beam.close()
            except OSError:
                pass
        if (state, text) != (self.now["state"], self.now["text"]):
            self.tell(state=state, text=text, volts=None, good=None, means="", measuring=False, flash=None)

    def watched(self):
        return self.viewers > 0 or time.time() - self.left < LINGER

    def step(self):
        """One reading, or one try to connect. -> seconds to wait"""
        if not self.watched():
            self.drop("connecting")
            return 0.1
        try:
            if not self.beam:
                self.beam = self.connect()
            if self.want:
                self.want = False
                self.tell(measuring=True)
                self.tell(measuring=False, flash=flashes(self.beam))
            point = self.now["point"]
            self.beam.point = point             # only the simulated Pico uses this
            v = self.beam.volts()
            good, means = meaning(point, v)
            self.tell(state="live", text="", volts=v, good=good, means=means, n=self.now["n"] + 1)
            return EVERY
        except Unplugged:
            self.drop("unplugged")
        except cp.SetupProblem as e:
            self.drop("problem", re.sub(r",? and run this again", "", str(e)))
        except (OSError, ValueError):           # the cable came out, or an answer was cut short
            self.drop("unplugged")
        return RETRY

    def run(self):
        while not self.stopped:
            time.sleep(self.step())
        self.drop("connecting")


def handler(meter):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def ours(self):
            """Only answer this computer's own page, not another website that points at this address"""
            return self.headers.get("Host", "").rsplit(":", 1)[0] in ("127.0.0.1", "localhost")

        def reply(self, code, body=b"", kind="text/plain"):
            self.send_response(code)
            self.send_header("Content-Type", kind + "; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if not self.ours():
                self.reply(403)
            elif self.path == "/":
                with open(PAGE, encoding="utf-8") as f:
                    page = f.read()
                points = {k: {"name": p["name"], "about": p["about"], "marks": p["marks"]} for k, p in POINTS.items()}
                self.reply(200, page.replace("/*POINTS*/{}", json.dumps(points)).encode(), "text/html")
            elif self.path == "/live":
                self.live()
            else:
                self.reply(404)

        def do_POST(self):
            # another website cannot add this header, so it cannot fire the laser
            if not self.ours() or self.headers.get("X-Dashboard") != "1":
                self.reply(403)
            elif self.path == "/measure":
                meter.want = True
                self.reply(204)
            elif self.path.startswith("/point/") and self.path[7:] in POINTS:
                meter.tell(point=self.path[7:], volts=None, good=None, means="")
                self.reply(204)
            else:
                self.reply(404)

        def live(self):
            """Send every new reading until the page is closed"""
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            with meter.new:
                meter.viewers += 1
            last = -1
            try:
                while not meter.stopped:
                    with meter.new:
                        meter.new.wait_for(lambda: meter.now["id"] != last, 0.5)
                        now = meter.now
                    # with nothing new, a blank line still shows whether the page is there
                    self.wfile.write(b":\n\n" if now["id"] == last else b"data: " + json.dumps(now).encode() + b"\n\n")
                    last = now["id"]
            except OSError:
                pass
            finally:
                with meter.new:
                    meter.viewers, meter.left = meter.viewers - 1, time.time()
    return Handler


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = os.name != "nt"       # on Windows this would let two dashboards share one address


def start(connect, demo=False, web_port=0):
    """-> (server, meter), both running"""
    meter = Meter(connect, demo)
    server = Server(("127.0.0.1", web_port), handler(meter))
    meter.start()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, meter


def stop(server, meter):
    meter.stopped = True
    meter.join(5)
    server.shutdown()
    server.server_close()


def main():
    ap = argparse.ArgumentParser(description="Live readings from the Pico in the browser")
    ap.add_argument("--demo", action="store_true", help="simulated readings, no hardware needed")
    ap.add_argument("--port", help="serial port, found automatically if left out")
    ap.add_argument("--web-port", type=int, default=8765, help="the page's port on this computer (default 8765)")
    ap.add_argument("--no-open", action="store_true", help="do not open the browser")
    a = ap.parse_args()
    address = f"http://127.0.0.1:{a.web_port}"
    try:
        server, meter = start(DemoPico if a.demo else lambda: real(a.port), a.demo, a.web_port)
    except OSError:
        sys.exit(f"Port {a.web_port} is taken. The dashboard may already be running: open {address}\n"
                 f"Or use another: python dashboard.py --web-port {a.web_port + 1}")
    print(("SIMULATED readings, not real ones\n" if a.demo else "") + f"Dashboard: {address}\n"
          "Close the page to free the Pico for other programs. Press Ctrl+C here to stop")
    if not a.no_open:
        webbrowser.open(address)
    try:
        while True:
            time.sleep(0.5)
    except KeyboardInterrupt:
        stop(server, meter)
        print("Stopped")


if __name__ == "__main__":
    main()
