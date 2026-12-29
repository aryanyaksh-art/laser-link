import os
link = Link()
ok = lost = wrong = 0
for _ in range(60):
    d = os.urandom(24)
    g = link.loopback(d)[0]
    if g == d: ok += 1
    elif g is None: lost += 1
    else: wrong += 1
print("ok", ok, "rejected", lost, "wrong data accepted", wrong)
print("ALL DONE")
