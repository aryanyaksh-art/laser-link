"""How often could the edge code accept wrong data? Tries hard: beams far too dim, where most blocks fail.

A wrong block must pass an 18-bit check by luck, 1 in 262,144. So besides
counting wrong blocks, this counts how many wrong candidates reach that check.
Takes about a minute.
"""
from concurrent.futures import ProcessPoolExecutor

import edge_light as e
import codec, edgecode

CHECK = 2 ** 18

def job(a):
    step, p, spare, part = a
    edgecode.SPARE = spare
    opened, reached = codec._open_block, [0]
    def count(syms):
        got = opened(syms)
        reached[0] += got is None
        return got
    codec._open_block = count
    ok, wrong, *_ = e.run(step, p, 60, 30, (900 + part,))
    codec._open_block = opened
    return spare, 120, round(ok * 120), wrong, reached[0]

if __name__ == "__main__":
    jobs = [(s, p, spare, k) for s, ps in ((2, (50, 65)), (5, (18, 24))) for p in ps for spare in (0, 1) for k in range(6)]
    tot = {}
    with ProcessPoolExecutor(6) as ex:
        for spare, *row in ex.map(job, jobs):
            tot[spare] = [a + b for a, b in zip(tot.get(spare, [0] * 4), row)]
    for spare, (n, ok, wrong, reached) in tot.items():
        failed = n - ok - wrong
        print(f"parity held back {spare}: {n} blocks, {ok} arrived, {failed} rejected, {wrong} wrong. "
              f"{reached} wrong candidates reached the check: 1 wrong block per {failed * CHECK / max(reached, 1):,.0f} rejected")
