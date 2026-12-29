"""Watch a photo arrive over the laser, block by block.

python photo.py --file moon.jpg          real link
python photo.py --file moon.jpg --demo   simulated beam
"""
import os
import queue
import sys
import threading
import tkinter as tk

import numpy as np
from PIL import Image, ImageTk

import codec
from talk import connect, options

WIDE, HIGH, ZOOM = 96, 72, 5
INK, PAPER, DIM, RED = "#e8eaed", "#101216", "#8b919a", "#ff4d3d"


def small(path):
    im = Image.open(path).convert("RGB")
    im.thumbnail((WIDE, HIGH))
    out = Image.new("RGB", (WIDE, HIGH))
    out.paste(im, ((WIDE - im.width) // 2, (HIGH - im.height) // 2))
    return out


class Window:
    def __init__(self, link, picture, title, slow=0):
        self.link, self.data, self.q = link, picture.tobytes(), queue.Queue()
        self.seen = np.full(len(self.data), 24, np.uint8)
        self.slow = slow
        self.root = r = tk.Tk()
        r.title(title)
        r.configure(bg=PAPER, padx=24, pady=20)
        for col, text in enumerate(("Sent", "Received by laser")):
            tk.Label(r, text=text, bg=PAPER, fg=INK, font=("Segoe UI", 14)).grid(row=0, column=col, sticky="w", padx=(0, 20))
        self.left = self._image(self.data)
        self.right = self._image(self.seen.tobytes())
        tk.Label(r, image=self.left, bd=0).grid(row=1, column=0, padx=(0, 20), pady=8)
        self.view = tk.Label(r, image=self.right, bd=0)
        self.view.grid(row=1, column=1, padx=(0, 20), pady=8)
        self.bar = tk.Canvas(r, height=6, bg="#262a31", highlightthickness=0)
        self.bar.grid(row=2, column=0, columnspan=2, sticky="ew", padx=(0, 20), pady=(4, 8))
        self.text = tk.Label(r, text="Starting", bg=PAPER, fg=DIM, font=("Consolas", 12), anchor="w", justify="left")
        self.text.grid(row=3, column=0, columnspan=2, sticky="w")
        self.done, self.result = 0, None
        threading.Thread(target=self._send, daemon=True).start()
        r.after(30, self._update)

    def _image(self, raw):
        return ImageTk.PhotoImage(Image.frombytes("RGB", (WIDE, HIGH), raw).resize((WIDE * ZOOM, HIGH * ZOOM), Image.NEAREST))

    def _send(self):
        try:
            def arrived(new, count):
                self.q.put((new, count))
                if self.slow:
                    threading.Event().wait(self.slow)
            self.q.put(self.link.send(self.data, arrived))
        except Exception as e:
            self.q.put(e)

    def _update(self):
        fresh = False
        while not self.q.empty():
            item = self.q.get()
            if isinstance(item, Exception):
                self.text.config(text=f"Stopped: {item}", fg=RED)
                return
            if isinstance(item[0], dict):
                for i, (_, d) in item[0].items():
                    self.seen[i * self.link.payload:i * self.link.payload + len(d)] = np.frombuffer(d, np.uint8)
                    self.done += 1
                self.count, fresh = item[1], True
            else:
                self.result = item
        if fresh:
            self.right = self._image(self.seen.tobytes())
            self.view.config(image=self.right)
            self.bar.delete("all")
            self.bar.create_rectangle(0, 0, self.bar.winfo_width() * self.done / self.count, 6, fill=RED, width=0)
            self.text.config(text=f"{self.done} of {self.count} blocks")
        if self.result:
            got, s = self.result
            same = "every byte matches" if got == self.data else "some blocks never arrived" if got is None else "DIFFERENT from the original"
            self.text.config(fg=INK, text=f"{same}\n{len(self.data):,} bytes, {s['lost']} flashes lost, {s['rebuilt']} rebuilt, "
                             f"{s['resent']} blocks resent\n{s['air_us'] / 1e6:.2f} s of laser time, "
                             f"{len(self.data) * 8000 / s['air_us']:.0f} kbit/s in the air, {s['seconds']:.0f} s in all")
            return
        self.root.after(30, self._update)


def main():
    ap = options("Watch a photo arrive over the laser")
    ap.add_argument("--file", required=True, help="the photo to send")
    ap.add_argument("--slow", type=float, default=0, help="seconds to pause after each burst, for filming")
    a = ap.parse_args()
    if not os.path.exists(a.file):
        sys.exit(f"No file called {a.file}")
    Window(connect(a), small(a.file), os.path.basename(a.file) + " over the laser link", a.slow).root.mainloop()


if __name__ == "__main__":
    main()
