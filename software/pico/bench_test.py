"""Run this on the real Pico, with laser_link.py saved on it.

Stage 1: jumper wire from GP15 to GP16.
Stage 2: LED or laser on GP15's driver, receiver output on GP16.
It counts flashes, measures timing wobble, then sends real messages.
"""
import os
try:
    from laser_link import *
    from laser_link import array, time
except ImportError:
    pass            # already pasted in


def flashes(link, n=400):
    """Send evenly spaced flashes. -> (received, average us, wobble ns)"""
    link.start_receive(n)
    words = array.array("I", [link._word(200)] * n)
    link.tx_dma.config(read=words, write=TX_FIFO, count=n, trigger=True,
                       ctrl=link.tx_dma.pack_ctrl(size=2, inc_read=True, inc_write=False, treq_sel=0))
    time.sleep_ms(n * 200000 // TICK_HZ + 5)
    got = link.received()
    link.rx_dma.active(0)
    t = [(3 * c + 2) * 0.008 for c in got[1:]]
    if len(t) < 2:
        return len(got), 0, 0
    mean = sum(t) / len(t)
    return len(got), mean, 1000 * (sum((x - mean) ** 2 for x in t) / len(t)) ** 0.5


def main():
    link = Link()
    n, mean, wobble = flashes(link)
    print("Flashes received:", n, "of 400")
    print("Spacing: %.2f us (should be 40.00), wobble %.0f ns" % (mean, wobble))
    if n != 400:
        print("CHECK: aim, threshold knob, room light, wiring")
        return
    good = 0
    for _ in range(20):
        data = os.urandom(48)
        good += link.loopback(data)[0] == data
    print("Packets correct:", good, "of 20 at", round(bit_rate(link) / 1000), "kbit/s")
    print("Message:", link.loopback(b"HI SPACE")[0])
    print("PASS" if good == 20 else "Try a wider step: Link(bits=6, step=10)")


main()
