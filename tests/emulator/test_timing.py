link = Link()
want = [100, 103, 160, 193, 100, 131, 100, 100]
link.words = array.array("I", [link._word(p) for p in want])
link.encode = lambda d: link.words
link.start_receive(len(want))
link.send(b"")
time.sleep_ms(3)
print("want", want[:-1])
print("got ", [round((3 * x + 2) * TICK_HZ / 125e6, 2) for x in link.received()[1:]])
link = None
link = Link()
print(link.loopback(b"HI SPACE"), "rate", bit_rate(link))
print("ALL DONE")
