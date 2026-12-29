import os
link = Link()
cases = [b"", b"A", b"HI SPACE", bytes(40), b"\xff" * 40, bytes(range(200)), os.urandom(251)]
for d in cases:
    print(len(d), "bytes:", "ok" if link.loopback(d)[0] == d else "FAIL")
print("ALL DONE")
