import os
def trial(bits, step, frames, size=48):
    link = Link(bits, step)
    ok = bad = us = 0
    for _ in range(frames):
        d = os.urandom(size)
        got, dt = link.loopback(d)
        us += dt
        if got == d: ok += 1
        elif got is not None: bad += 1
    print("bits", bits, "step_us", step * 1e6 / TICK_HZ, "frames ok", ok, "of", frames,
          "wrong data accepted", bad, "raw kbit/s", round(bit_rate(link) / 1000, 1),
          "delivered kbit/s", round(ok * size * 8 / us * 1000, 1))
    for d in (link.tx_dma, link.rx_dma): d.close()
    for m in (link.tx, link.rx): m.active(0)
    for n in (0, 1): rp2.PIO(n).remove_program()
for b, st in SETTINGS: trial(b, st, 12)
print("ALL DONE")
