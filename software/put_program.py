"""Puts our two files on every Pico that is plugged in, checks them and starts them. Takes a few seconds for each Pico.

python put_program.py                 every Pico on this laptop
python put_program.py --port COM5     only this one

The Pico needs MicroPython first: docs/build-guide.md, "Set up once". Files that are right already are left alone.
A Pico with somebody else's main.py on it is only written to after you say yes.
"""
import argparse
import ast
import base64
import hashlib
import os
import sys

import check_parts
from check_parts import SetupProblem, yes
from link import Pico, find_picos

HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "pico")
FILES = ("laser_link.py", "main.py")        # main.py last: the Pico only starts it when the other one is whole
PIECE = 768                                 # bytes sent at a time
LOOK = """import sys,os,binascii,hashlib
def look(n):
    h=hashlib.sha256();first=b''
    try:
        with open(n,'rb') as f:
            while True:
                b=f.read(512)
                if not b:break
                first=first or b
                h.update(b)
    except OSError:return None
    return binascii.hexlify(h.digest()).decode(),b'laser' in first.lower()
print(repr((tuple(sys.implementation[1][:2]),{n:look(n) for n in %r})))
"""


class Prompt:
    """MicroPython's raw prompt: runs a piece of code and gives back what it printed"""

    def __init__(self, s, port):
        self.s, self.port = s, port
        s.timeout = 3
        for _ in range(3):                                  # the first may only end half a command somebody left behind
            s.write(b"\r\x03\x03\x01")
            if s.read_until(b"raw REPL; CTRL-B to exit\r\n>").endswith(b">"):
                break
        else:
            raise SetupProblem(f"The Pico on {port} does not answer.\n  - Unplug it, plug it back in, and run this again\n"
                               "  - If it repeats, put MicroPython on it again: docs/build-guide.md, \"Set up once\"")
        s.timeout = 0.3
        while s.read(4096):                                 # the answers to asking twice
            pass
        s.timeout = 20

    def run(self, code):
        code = code.encode() + b"\x04"
        for i in range(0, len(code), 256):
            self.s.write(code[i:i + 256])
        said = self.s.read_until(b"\x04>")
        if not said.startswith(b"OK") or not said.endswith(b"\x04>"):
            raise SetupProblem(f"Lost the Pico on {self.port} while writing to it. Plug it in again and run this again")
        out, wrong, _ = said[2:].split(b"\x04", 2)
        if wrong:
            raise SetupProblem(f"The Pico on {self.port} could not save the files: {wrong.decode(errors='replace').strip().splitlines()[-1]}")
        return out.decode(errors="replace")

    def leave(self):
        """Start the Pico again, as after plugging it in"""
        self.s.write(b"\x02\x04")


def ours():
    """-> {name: bytes}. A file that Windows gave other line ends is still the same file"""
    out = {}
    for name in FILES:
        with open(os.path.join(HERE, name), "rb") as f:
            out[name] = f.read().replace(b"\r\n", b"\n")
    return out


def put(s, port, ask=yes, say=print):
    """Bring one Pico up to date. s: its open serial port -> names of the files that were written, or None if the user said no"""
    want, pico, written = ours(), Prompt(s, port), []
    try:
        version, there = ast.literal_eval(pico.run(LOOK % (FILES,)).strip())
        if version < (1, 22):
            raise SetupProblem(f"The Pico on {port} has MicroPython {version[0]}.{version[1]}, which is too old. Put 1.22 or newer on it")
        if there["main.py"] and not there["main.py"][1] and not ask(f"The Pico on {port} has another program on it, and this would replace it. Go on?"):
            return None
        for name, data in want.items():
            right = hashlib.sha256(data).hexdigest()
            if there[name] and there[name][0] == right:
                continue
            say(f"   {name} ...")
            pico.run("import os,binascii\nf=open('new.tmp','wb')")          # the old file stays whole until the new one is
            for i in range(0, len(data), PIECE):
                pico.run(f"f.write(binascii.a2b_base64({base64.b64encode(data[i:i + PIECE])!r}))")
            pico.run("f.close()")
            _, now = ast.literal_eval(pico.run(LOOK % (("new.tmp",),)).strip())
            if not now["new.tmp"] or now["new.tmp"][0] != right:
                raise SetupProblem(f"{name} did not reach the Pico on {port} whole. Run this again")
            pico.run(f"try: os.remove({name!r})\nexcept OSError: pass\nos.rename('new.tmp',{name!r})\n")
            written.append(name)
        return written
    finally:
        pico.leave()


def main():
    ap = argparse.ArgumentParser(description="Put our program on every Pico that is plugged in")
    ap.add_argument("--port", help="only the Pico on this serial port")
    a = ap.parse_args()
    import serial
    ports, bad = [a.port] if a.port else [p for p, _ in find_picos()], 0
    if not ports:
        sys.exit("\n" + check_parts.NO_PICO)
    for port in ports:
        print(f"Pico on {port}")
        try:
            try:
                with serial.serial_for_url(port, 115200, timeout=3, write_timeout=10, exclusive=True) as s:
                    written = put(s, port)
                if written is None:
                    print("   Left as it was")
                    continue
                pico = Pico(port)
                try:
                    pico.check()
                finally:
                    pico.s.close()
            except serial.SerialException as e:
                raise check_parts.port_problem(e, port)
        except (SetupProblem, OSError) as e:
            bad += 1
            print(f"   NOT READY: {e}")
        else:
            print("   Ready. " + (f"Copied {' and '.join(written)}" if written else "It had the newest files already"))
    print("\nEvery Pico is ready" if not bad else f"\n{bad} of {len(ports)} not ready")
    sys.exit(bool(bad))


if __name__ == "__main__":
    main()
