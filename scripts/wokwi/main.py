from machine import Pin, I2C, PWM
from neopixel import NeoPixel
import framebuf
import time

MESSAGE = "HI SPACE"
SLOT_MS = 250

laser = Pin(15, Pin.OUT)
sensor = Pin(16, Pin.IN, Pin.PULL_DOWN)  # the orange wire stands in for the light beam
slots = [Pin(n, Pin.OUT) for n in (2, 3, 4, 5)]
buzzer = PWM(Pin(14))
beam = NeoPixel(Pin(22), 16)
NOTES = (523, 659, 784, 1047)  # one note per slot


class Screen(framebuf.FrameBuffer):
    def __init__(self):
        self.i2c = I2C(0, sda=Pin(20), scl=Pin(21), freq=400000)
        self.buf = bytearray(1024)
        super().__init__(self.buf, 128, 64, framebuf.MONO_VLSB)
        for c in (0xAE, 0x20, 0x00, 0x40, 0xA1, 0xA8, 63, 0xC8, 0xD3, 0x00,
                  0xDA, 0x12, 0x81, 0xFF, 0xA4, 0xA6, 0x8D, 0x14, 0xAF):
            self.command(c)

    def command(self, c):
        self.i2c.writeto(0x3C, bytes((0x80, c)))

    def show(self):
        for c in (0x21, 0, 127, 0x22, 0, 7):
            self.command(c)
        self.i2c.writevto(0x3C, (b"\x40", self.buf))


screen = Screen()


def draw(lit, bits, got):
    screen.fill(0)
    screen.text("LASER LINK", 24, 0)
    screen.text("SEND " + MESSAGE, 0, 12)
    for i in range(4):
        x = 4 + i * 32
        if i == lit:
            screen.fill_rect(x, 24, 24, 16, 1)
        else:
            screen.rect(x, 24, 24, 16, 1)
    screen.text("BITS " + bits, 0, 44)
    screen.text("GOT  " + got, 0, 56)
    screen.show()


def space(head=-1):
    """Dim blue space, with the red pulse and its tail at 'head'."""
    for i in range(16):
        beam[i] = (0, 0, 6)
    if head >= 0:
        for tail, red in enumerate((255, 80, 20)):
            if 0 <= head - tail < 16:
                beam[head - tail] = (red, 0, 0)
    beam.write()


def send_and_receive(value, bits, got):
    """One flash in one of 4 slots = 2 bits."""
    seen = 0
    for slot in range(4):
        start = time.ticks_ms()
        slots[slot].on()
        fire = slot == value
        laser.value(fire)
        caught = sensor.value()
        if caught:
            seen = slot
            buzzer.freq(NOTES[slot])
            buzzer.duty_u16(32768)
        draw(slot if caught else -1, bits, got)
        if fire:
            for head in range(18):
                space(head)
                time.sleep_ms(6)
        time.sleep_ms(max(0, SLOT_MS - time.ticks_diff(time.ticks_ms(), start)))
        buzzer.duty_u16(0)
        laser.off()
        slots[slot].off()
        space()
    return seen


def celebrate():
    colors = ((255, 0, 0), (255, 120, 0), (255, 255, 0), (0, 255, 0), (0, 120, 255), (160, 0, 255))
    for step in range(40):
        for i in range(16):
            beam[i] = colors[(i + step) % 6]
        beam.write()
        time.sleep_ms(40)
    space()


space()
while True:
    got = ""
    for letter in MESSAGE:
        byte = 0
        bits = ""
        for shift in (6, 4, 2, 0):
            value = (ord(letter) >> shift) & 3
            seen = send_and_receive(value, bits, got)
            byte = (byte << 2) | seen
            bits += "{:02b}".format(seen)
            print(bits)
        got += chr(byte)
        draw(-1, bits, got)
        print("Got:", got)
    celebrate()
    time.sleep(2)
