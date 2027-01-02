"""Send messages and files over the laser link.

python talk.py                   find the Pico on USB and chat
python talk.py --demo            no hardware: simulated beam
python talk.py --demo --drop 3   simulated beam that loses 3% of flashes
python talk.py --demo --wobble 150   simulated beam with unsteady timing
python talk.py --file photo.jpg  send a file; the copy that arrives is saved

It starts by testing the beam and picking the fastest speed that works.
"""
import argparse
import os
import sys

import codec
from link import Demo, EdgeLink, NoSignal


def connect(a):
    """Command-line choices -> a tuned link"""
    if a.demo:
        beam = Demo(a.drop / 100, a.wobble / 1000, a.false)
        print(f"Simulated beam: {a.drop:g}% of flashes lost, {a.wobble:g} ns wobble, {a.false:g} false flashes per 100")
    else:
        import check_parts                                  # only here, so that the simulated beam works without it
        try:
            beam = check_parts.connect(a.port or check_parts.only_pico())
        except check_parts.SetupProblem as e:
            sys.exit(f"\nPICO NOT READY: {e}\nNo hardware here? Add --demo")
    link = EdgeLink(beam)
    try:
        link.tune()
    except NoSignal:
        sys.exit("No usable signal. Check the aim, the threshold knob, the room light and the wiring.\n"
                 "This program needs the laser and the sensor on the same Pico. With two Picos, use send_page.py and listen_page.py")
    wobble = "unknown" if link.wobble_ns is None else f"{link.wobble_ns:.0f} ns"
    print(f"Beam test: wobble {wobble}, using {link.code(link.step).step_us:.1f} us steps, about {link.speed:.0f} kbit/s")
    return link


def options(about):
    ap = argparse.ArgumentParser(description=about)
    ap.add_argument("--demo", action="store_true", help="simulate the beam, no hardware needed")
    ap.add_argument("--drop", type=float, default=1, help="percent of flashes lost in the demo (default 1)")
    ap.add_argument("--wobble", type=float, default=60, help="timing wobble in the demo, in ns (default 60)")
    ap.add_argument("--false", type=float, default=0, help="false flashes per 100 in the demo (default 0)")
    ap.add_argument("--port", help="serial port, found automatically if left out")
    return ap


def report(size, st):
    print(f"   {st['flashes']} flashes, {st['lost']} lost, {st['rebuilt']} rebuilt, {st['resent']} blocks resent, "
          f"{st['air_us'] / 1000:.1f} ms of laser time, {size * 8000 / max(st['air_us'], 1):.0f} kbit/s in the air, "
          f"{st['seconds']:.1f} s in all")


def main():
    ap = options("Send messages and files over the laser link")
    ap.add_argument("--file", help="send this file instead of typing")
    a = ap.parse_args()
    link = connect(a)

    if a.file:
        data = open(a.file, "rb").read()
        def progress(new, share):
            print(f"\r   {share:4.0%} arrived", end="", flush=True)
        got, st = link.send(data, progress)
        print()
        if got is None:
            report(0, st)
            sys.exit("Some blocks never arrived. Check the aim and try again.")
        name, ext = os.path.splitext(os.path.basename(a.file))
        out, n = name + "_received" + ext, 2
        while os.path.exists(out):              # keep earlier copies
            out, n = f"{name}_received_{n}{ext}", n + 1
        with open(out, "xb") as f:
            f.write(got)
        print("Saved", out, "- identical to the original" if got == data else "- DIFFERENT from the original")
        report(len(data), st)
        return

    print("Type a message and press Enter. Leave it empty to stop.\n")
    while True:
        try:
            text = input("send > ")
        except EOFError:
            break
        if not text:
            break
        got, st = link.send(text.encode())
        print("got  >", got.decode() if got is not None else "(did not arrive)")
        report(len(text.encode()) if got is not None else 0, st)


if __name__ == "__main__":
    main()
