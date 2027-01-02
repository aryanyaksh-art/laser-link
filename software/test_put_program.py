"""Checks put_program.py on a pretend MicroPython that really runs what it is sent. Run: python test_put_program.py"""
import builtins
import io
import os
import sys
import tempfile
import types

import put_program as pp
from check_parts import SetupProblem


class Board:
    """The raw prompt of MicroPython, with its files in a folder. cut: loses this piece of a file on the way"""

    def __init__(self, files=(), version=(1, 22, 0), cut=None, dumb=False):
        self.home, self.version, self.cut, self.dumb = tempfile.mkdtemp(), version, cut, dumb
        for name, data in dict(files).items():
            with open(self.path(name), "wb") as f:
                f.write(data)
        self.out, self.typed, self.raw, self.restarts, self.writes, self.names = b"", b"", False, 0, 0, {}

    def path(self, name):
        return os.path.join(self.home, name)

    def files(self):
        return {n: builtins.open(self.path(n), "rb").read() for n in os.listdir(self.home)}

    def write(self, data):
        if self.dumb:
            return
        for c in data:
            c = bytes([c])
            if c == b"\x01":
                self.raw, self.typed = True, b""
                self.out += b"raw REPL; CTRL-B to exit\r\n>"
            elif c == b"\x02":
                self.raw = False
            elif c == b"\x03":
                self.typed = b""
            elif c == b"\x04":
                if self.raw:
                    self.out += b"OK" + self.run(self.typed.decode()) + b"\x04>"
                    self.typed = b""
                else:
                    self.restarts += 1
            else:
                self.typed += c

    def run(self, code):
        if "f.write" in code:
            self.writes += 1
            if self.writes == self.cut:
                return b"\x04"
        said, place = io.StringIO(), types.SimpleNamespace(remove=lambda n: os.remove(self.path(n)),
                                                           rename=lambda a, b: os.rename(self.path(a), self.path(b)))
        fakes = {"os": place, "sys": types.SimpleNamespace(implementation=("micropython", self.version))}

        def fetch(name, *a):
            return fakes.get(name) or __import__(name, *a)
        self.names["__builtins__"] = {**vars(builtins), "open": lambda n, mode: open(self.path(n), mode), "__import__": fetch,
                                      "print": lambda *a: said.write(" ".join(map(str, a)) + "\r\n")}
        try:
            exec(code, self.names)
        except Exception as e:
            return said.getvalue().encode() + b"\x04" + f"Traceback\r\n{type(e).__name__}: {e}\r\n".encode()
        return said.getvalue().encode() + b"\x04"

    def read_until(self, end):
        at = self.out.find(end)
        cut = len(self.out) if at < 0 else at + len(end)
        got, self.out = self.out[:cut], self.out[cut:]
        return got

    def read(self, n):
        got, self.out = self.out[:n], self.out[n:]
        return got


def put(board, answer=None):
    asked = []
    done = pp.put(board, "COM5", lambda text: asked.append(text) or answer, lambda *a: None)
    assert bool(asked) == (answer is not None), asked
    return done


def test_blank_old_and_new():
    ours = pp.ours()
    blank = Board()
    assert put(blank) == list(pp.FILES) and blank.files() == ours and blank.restarts == 1
    assert put(blank) == [] and blank.restarts == 2, "files that are right are left alone"
    half = Board({"laser_link.py": b"# laser, old", "main.py": ours["main.py"], "notes.txt": b"mine"})      # old files on one Pico
    assert put(half) == ["laser_link.py"] and half.files() == {**ours, "notes.txt": b"mine"}
    assert b"\r" not in ours["main.py"]


def test_another_program():
    arm = Board({"main.py": b"# robot arm"})
    assert put(arm, answer=False) is None and arm.files() == {"main.py": b"# robot arm"} and arm.restarts == 1
    assert put(arm, answer=True) == list(pp.FILES) and arm.files() == pp.ours()


def problem(board, words):
    try:
        put(board)
    except SetupProblem as e:
        assert words in str(e), e
    else:
        raise AssertionError("not noticed: " + words)


def test_problems():
    old = {"laser_link.py": b"# laser, old", "main.py": b"# laser, old"}
    cut = Board(old, cut=3)
    problem(cut, "laser_link.py did not reach the Pico on COM5 whole")
    assert {n: cut.files()[n] for n in old} == old, "the old files stay whole"
    assert put(cut) == list(pp.FILES) and cut.files() == pp.ours(), "and the next try works"
    problem(Board(version=(1, 19, 1)), "too old")
    problem(Board(dumb=True), "does not answer")


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok  ", name)
