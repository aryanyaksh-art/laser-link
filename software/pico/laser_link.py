"""Laser link for the Raspberry Pi Pico (MicroPython).

GP15 -> laser control (through the transistor level shifter)
GP16 <- receiver output

Data is carried by the time between flashes. Every flash is the same length,
and the gap to the next flash picks one of 2**BITS values. The receiver times
rising edge to rising edge, so it needs no shared clock.
"""
import array
import binascii
import machine
import rp2
import time
import uctypes
from machine import Pin

machine.freq(125_000_000)

TICK_HZ = 5_000_000     # both state machines count in 0.2 us ticks
ON_US = 10              # flash length: the laser is rated for 50 kHz
OFF_US = 10             # shortest dark time

TX_FIFO = 0x50200010    # PIO0 state machine 0
TX_STALL = 0x50200008   # bit 24 is set while it waits for the next flash
TX_SPEED = 0x502000C8   # how many chip cycles it takes for each of its own, times 65536
RX_FIFO = 0x50300020    # PIO1 state machine 0
REC_FIFO = 0x50300024   # PIO1 state machine 1
RUNS_FIFO = 0x50300028  # PIO1 state machine 2
RING = 4096             # light and dark times the listener can hold before the laptop has read them


@rp2.asm_pio(set_init=rp2.PIO.OUT_LOW, out_shiftdir=rp2.PIO.SHIFT_RIGHT)
def _tx():
    # one word per flash: low 16 bits = on ticks, high 16 bits = off ticks
    wrap_target()
    pull(block)
    out(x, 16)
    set(pins, 1)
    label("on")
    jmp(x_dec, "on")
    out(x, 16)
    set(pins, 0)
    label("off")
    jmp(x_dec, "off")
    wrap()


@rp2.asm_pio(in_shiftdir=rp2.PIO.SHIFT_LEFT, fifo_join=rp2.PIO.JOIN_RX)
def _rx():
    # counts 3-cycle loops from one rising edge to the next
    wrap_target()
    mov(x, invert(null))
    label("high")
    jmp(x_dec, "high2")
    label("high2")
    jmp(pin, "high") [1]
    label("low")
    jmp(x_dec, "low2")
    label("low2")
    jmp(pin, "done")
    jmp("low")
    label("done")
    mov(isr, invert(x))
    push(noblock)
    wrap()


@rp2.asm_pio(in_shiftdir=rp2.PIO.SHIFT_RIGHT, autopush=True, push_thresh=32, fifo_join=rp2.PIO.JOIN_RX)
def _rec():
    # records the pin on every cycle, 32 samples to a word, earliest in the lowest bit
    in_(pins, 1)


@rp2.asm_pio(fifo_join=rp2.PIO.JOIN_RX)
def _runs():
    # times every stretch of light and of dark, without a break, in loops of 2 cycles
    # light: pushes n, lasted 2n + 3 cycles. dark: pushes the inverse of n, lasted 2n + 4 cycles
    wrap_target()
    mov(x, invert(null))
    label("dark")
    jmp(pin, "lit")
    jmp(x_dec, "dark")
    label("lit")
    mov(isr, x)
    push(noblock)
    mov(x, invert(null))
    label("light")
    jmp(x_dec, "light2")
    label("light2")
    jmp(pin, "light")
    mov(isr, invert(x))
    push(noblock)
    wrap()


@micropython.viper
def _pack(ring: ptr32, first: int, n: int, out: ptr16):
    # two bytes each: the top bit is 1 for light, the rest is the length, at most 0x7FFF (0.52 ms or more)
    for i in range(n):
        v = ring[(first + i) & 4095]
        lit = 0x8000
        if v < 0:
            v = -1 - v
            lit = 0
        if v > 0x7FFF or v < 0:
            v = 0x7FFF
        out[i] = v | lit


class Link:
    TX_OVERHEAD = 7     # tick cost of the non-loop instructions per flash

    def __init__(self, bits=6, step=5, tx_pin=15, rx_pin=16):
        self.bits = bits            # bits carried by each gap
        self.step = step            # ticks between neighbouring gap values
        self.n = 1 << bits
        self.on = ON_US * TICK_HZ // 1_000_000
        self.base = (ON_US + OFF_US) * TICK_HZ // 1_000_000
        self.sync = self.base + self.n * step + 20      # longer than any data gap
        self.tx = rp2.StateMachine(0, _tx, freq=TICK_HZ, set_base=Pin(tx_pin))
        pin = Pin(rx_pin, Pin.IN, Pin.PULL_DOWN)
        self.rx = rp2.StateMachine(4, _rx, freq=125_000_000, jmp_pin=pin)
        self.rx_pin = pin
        self.tx_dma = rp2.DMA()
        self.rx_dma = rp2.DMA()
        self.tx.active(1)
        self.halvings = 0
        self.sending = False        # transmit() started the last flashes

    def _word(self, period):
        on = self.on - 3            # setting the pin and leaving the loop cost 3 ticks
        return ((period - on - self.TX_OVERHEAD) << 16) | on

    def encode(self, data):
        """bytes -> pulse words: sync, length, data, CRC32, closing flash."""
        body = bytes([len(data)]) + data
        body += binascii.crc32(body).to_bytes(4, "big")
        words = [self._word(self.base), self._word(self.sync)]
        acc = have = 0
        for b in body:
            acc = (acc << 8) | b
            have += 8
            while have >= self.bits:
                have -= self.bits
                words.append(self._word(self.base + (acc >> have) * self.step))
                acc &= (1 << have) - 1
        if have:
            words.append(self._word(self.base + (acc << (self.bits - have)) * self.step))
        words.append(self._word(self.base))
        return array.array("I", words)

    def decode(self, counts):
        """edge-to-edge counts -> bytes, or None if the frame is damaged."""
        # the counter loop is 3 cycles, plus 2 to get in and out of it
        ticks10 = [((3 * c + 2) * 10 * TICK_HZ + 62_500_000) // 125_000_000 for c in counts]
        start = -1
        for i, t in enumerate(ticks10):
            if abs(t - self.sync * 10) < 80:
                start = i + 1
                break
        if start < 0:
            return None
        out = bytearray()
        acc = have = 0
        s10 = self.step * 10
        need = None
        for t in ticks10[start:]:
            v = (t - self.base * 10 + s10 // 2) // s10
            if v < 0 or v >= self.n:
                return None
            acc = (acc << self.bits) | v
            have += self.bits
            while have >= 8:
                have -= 8
                out.append(acc >> have)
                acc &= (1 << have) - 1
            if out and need is None:
                need = out[0] + 5
            if need and len(out) >= need:
                body = bytes(out[:need - 4])
                if binascii.crc32(body) == int.from_bytes(out[need - 4:need], "big"):
                    return body[1:]
                return None
        return None

    def start_receive(self, n):
        """Capture n edge-to-edge times in the background with DMA."""
        rx = self.rx
        rx.active(0)
        while rx.rx_fifo():
            rx.get()
        rx.restart()
        self.buf = array.array("I", bytearray(4 * n))
        d = self.rx_dma
        # treq 12 = PIO1 state machine 0 receive
        d.config(read=RX_FIFO, write=self.buf, count=n, trigger=True,
                 ctrl=d.pack_ctrl(size=2, inc_read=False, inc_write=True, treq_sel=12))
        rx.active(1)

    def received(self):
        """Edge times captured so far."""
        return self.buf[:len(self.buf) - self.rx_dma.count]

    def send(self, data):
        """Send one frame. Returns while DMA is still feeding the laser."""
        self.words = self.encode(data)
        d = self.tx_dma
        # treq 0 = PIO0 state machine 0 transmit
        d.config(read=self.words, write=TX_FIFO, count=len(self.words), trigger=True,
                 ctrl=d.pack_ctrl(size=2, inc_read=True, inc_write=False, treq_sel=0))
        return len(self.words)

    def reserve(self, words=1700, samples=409600):
        """Set aside memory once, at start-up. Asking for it on every burst fails after a while."""
        self.words = array.array("I", bytearray(4 * words))
        self.samples = array.array("I", bytearray(samples // 8))
        self.out, self.turn = (bytearray(4 * 800), bytearray(4 * 800)), 0

    def wait(self):
        """Until every flash has been handed to the laser's state machine"""
        t0 = time.ticks_ms()
        while self.tx_dma.active():
            if time.ticks_diff(time.ticks_ms(), t0) > 1000:
                raise OSError("the last burst did not finish")

    def tick(self, halvings):
        """Count in ticks of 0.2 us, halved this many times. Waits until the last flash is over before it changes."""
        if halvings == self.halvings:
            return
        if not 0 <= halvings <= 2:
            raise ValueError("ticks that short are not possible")
        t0 = time.ticks_ms()
        stalled = False
        while self.tx_dma.active() or not stalled:
            if not self.tx_dma.active():
                machine.mem32[TX_STALL] = 1 << 24       # clears it. It comes straight back if there is nothing to send
                time.sleep_us(5)
                stalled = machine.mem32[TX_STALL] & 1 << 24
            if time.ticks_diff(time.ticks_ms(), t0) > 1000:
                raise OSError("the last burst did not finish")
        machine.mem32[TX_SPEED] = (25 << 16) >> halvings
        self.halvings = halvings

    def record(self, count, microseconds, rate, halvings=0):
        """Send the first `count` pulses in self.words and record the receiver pin.
        rate: samples per second. -> bytes, 8 samples each"""
        n = microseconds * (rate // 1000) // 32000 + 1
        buf = self.samples
        if n > len(buf) or not 0 < count <= len(self.words):
            raise ValueError("burst too long, or empty")
        self.tick(halvings)
        if self.sending:            # new flashes would push out what is left of that burst
            self.wait()
            self.sending = False
        rec = rp2.StateMachine(5, _rec, freq=rate, in_base=self.rx_pin)
        d = self.rx_dma
        # treq 13 = PIO1 state machine 1 receive
        d.config(read=REC_FIFO, write=buf, count=n, trigger=True,
                 ctrl=d.pack_ctrl(size=2, inc_read=False, inc_write=True, treq_sel=13))
        rec.active(1)
        t = self.tx_dma
        t.config(read=self.words, write=TX_FIFO, count=count, trigger=True,
                 ctrl=t.pack_ctrl(size=2, inc_read=True, inc_write=False, treq_sel=0))
        t0 = time.ticks_us()
        while d.active() and time.ticks_diff(time.ticks_us(), t0) < microseconds + 20000:
            pass
        late = d.active()
        rec.active(0)
        d.active(0)
        if late:                    # the buffer still holds the burst before
            raise OSError("recording did not finish")
        return memoryview(buf)[:n]

    # ---- two Picos: one only sends, the other only listens
    def transmit(self, pulses, halvings=0):
        """Send pulse words (bytes, 4 for each flash). Returns once they are on their way, so the next burst
        can be loaded while this one is in the air. End each burst with a long dark time to keep them apart."""
        if not 0 < len(pulses) <= 4 * 800:
            raise ValueError("burst too long, or empty")
        self.tick(halvings)
        self.turn ^= 1
        buf = self.out[self.turn]
        buf[:len(pulses)] = pulses
        self.wait()
        self.sending = True
        d = self.tx_dma
        d.config(read=buf, write=TX_FIFO, count=len(pulses) // 4, trigger=True,
                 ctrl=d.pack_ctrl(size=2, inc_read=True, inc_write=False, treq_sel=0))

    def listen(self):
        """Start timing the light in the background. It goes on by itself, around and around in a ring."""
        at = uctypes.addressof(self.samples)
        skip = (-at % (4 * RING)) // 4              # the chip needs the ring to start at a multiple of its size
        self.ring = memoryview(self.samples)[skip:skip + RING]
        self.ears = rp2.StateMachine(6, _runs, freq=125_000_000, jmp_pin=self.rx_pin)
        d = self.rx_dma
        # treq 14 = PIO1 state machine 2 receive
        d.config(read=RUNS_FIFO, write=self.ring, count=0x3FFFFFFF, trigger=True,
                 ctrl=d.pack_ctrl(size=2, inc_read=False, inc_write=True, ring_sel=True, ring_size=14, treq_sel=14))
        self.ears.active(1)

    def heard(self):
        """How many light and dark times there have been since listen()"""
        return 0x3FFFFFFF - self.rx_dma.count

    def deaf(self):
        self.ears.active(0)
        self.rx_dma.active(0)

    def loopback(self, data):
        """Send a frame and receive it on the same Pico. -> (data, microseconds)"""
        n = len(self.encode(data))
        self.start_receive(n)
        self.send(data)
        t0 = time.ticks_us()
        while self.rx_dma.active() and time.ticks_diff(time.ticks_us(), t0) < 200 * n + 5000:
            pass
        dt = time.ticks_diff(time.ticks_us(), t0)
        got = self.received()
        self.rx_dma.active(0)
        return self.decode(got[1:]), dt


def bit_rate(link):
    """average payload bits per second for random data"""
    mean = link.base + (link.n - 1) * link.step / 2
    return link.bits * TICK_HZ / mean
