"""How often could the edge code accept wrong data? Tries hard: beams far too dim, where most blocks fail.

A wrong block must pass a 16-bit check by luck, 1 in 65,536. So besides counting
wrong blocks, this counts how many wrong candidates get past the repair and
reach that check. Takes about a minute.
"""
from concurrent.futures import ProcessPoolExecutor

import edge_light as e
import blocks

CHECK = 2 ** 16

def job(a):
    step, p, part = a
    opened, reached = blocks._open_body, [0]
    def count(body, payload):
        got = opened(body, payload)
        reached[0] += got is None
        return got
    blocks._open_body = count
    ok, wrong, *_ = e.run(step, p, 60, 60, (900 + part,))
    blocks._open_body = opened
    n = 60 * e.BLOCKS
    return n, round(ok * n), wrong, reached[0]

if __name__ == "__main__":
    jobs = [(s, p, k) for s, ps in ((1, (100, 140, 180)), (2, (50, 65, 80)), (5, (18, 24, 27))) for p in ps for k in range(6)]
    with ProcessPoolExecutor(6) as ex:
        n, ok, wrong, reached = (sum(x) for x in zip(*ex.map(job, jobs)))
    failed = n - ok - wrong
    print(f"{n} blocks, {ok} arrived, {failed} rejected, {wrong} wrong. {reached} wrong candidates reached the check, "
          f"so 1 wrong block is expected per {'more than ' if not reached else ''}{failed * CHECK / max(reached, 1):,.0f} rejected")
