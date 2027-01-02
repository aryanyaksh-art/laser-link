# Build guide

Build it in five steps, and a sixth for a link between two laptops. Each step adds one thing and ends with one check, so if a check fails, the problem is in what you just added.

**Laser safety: never look into the beam or its reflection.** It is Class IIIa, 5 mW: looking into it can hurt your eyes.

## Parts

Prices are in CAD before tax, checked on 2026-12-29. All of it was in stock.

| Buy | Part | Used for | Each |
|---|---|---|---|
| 2 | [Raspberry Pi Pico H](https://www.digikey.ca/en/products/detail/raspberry-pi/SC0917/16608257) (one spare) | Sends and receives | $7.53 |
| 2 | [Micro-USB data cable, 1 m](https://www.digikey.ca/en/products/detail/cvilux-usa/DH-20M50055/13175849) (one spare) | Connects the Pico | $2.54 |
| 2 | [Laser, Adafruit 1056](https://www.digikey.ca/en/products/detail/adafruit-industries-llc/1056/7035009) (one spare) | The beam | $30.41 |
| 1 | [Laser mounting stand, Adafruit 1094](https://www.digikey.ca/en/products/detail/adafruit-industries-llc/1094/9685335) | Keeps the laser aimed | $7.94 |
| 2 | [SFH 213](https://www.digikey.ca/en/products/detail/ams-osram-ag/SFH-213/607286) (one spare) | Light sensor | $1.54 |
| 2 | [MCP6022-I/P](https://www.digikey.ca/en/products/detail/microchip-technology/MCP6022-I-P/417828) (one spare) | Receiver amplifier | $3.02 |
| 4 | [PN2222ABU](https://www.digikey.ca/en/products/detail/onsemi/PN2222ABU/6534) (two spare) | Laser driver, Q1 and Q2 | $0.51 |
| 1 | [BOJACK electronics kit](https://www.amazon.ca/dp/B099MQV8ZW) | Breadboard, wires and small parts | $26.99 |

With 13% tax, it comes to about $144. DigiKey shipping is free over $100. One of each part is enough to build the link, plus two PN2222ABU transistors. The spares and a second breadboard make the sender board in step 6.

The kit's USB cable has a full-size plug on both ends, so it does not fit the Pico.

These small parts come from the kit:
- One red LED and one potentiometer
- Resistors: one 100 ohm, one 220 ohm, four 1k, one 5k, two 10k, one 100k
- Capacitors: one 22 pF, three 100 nF

![Which leg is which](images/wiring-legs.svg)

**Transistors:** read the print on the flat side. PN2222A and P2N2222A look the same, but their legs are in opposite order. The PN2222ABU on the list has the PN2222A order. The kit's transistors may only say 2N2222, which does not tell you the order, so use the PN2222ABU ones for the laser.

## Set up once

You can do steps 1 and 2 before the parts arrive.

1. Install [Python](https://www.python.org/downloads/), and download [MicroPython 1.22.0 for the Pico](https://micropython.org/resources/firmware/RPI_PICO-20231227-v1.22.0.uf2), the version all our tests used. The program needs 1.22 or newer.
2. On the laptop, in the project folder:

```powershell
pip install -r requirements.txt
```

```powershell
cd software
```

3. Put MicroPython on the Pico. Hold its BOOTSEL button while you plug it in, then let go. It shows up as a drive called `RPI-RP2`. Drag the `.uf2` file onto it. The drive disappears by itself when it is done.
4. Put our program on the Pico:

```powershell
python put_program.py
```

It copies both files to every Pico that is plugged in, checks them and starts them. **You should see** `Ready`. From now on the program starts by itself. Run this again whenever the files in `software/pico/` have changed.

<details>
<summary>By hand, with Thonny</summary>

1. Install [Thonny](https://thonny.org) and open it. At the bottom right, choose **MicroPython (Raspberry Pi Pico)**. The Shell should show `>>>`.
2. Open `software/pico/laser_link.py`, choose **File > Save copy**, then **Raspberry Pi Pico**, and keep the same name.
3. Do the same with `software/pico/main.py`.
4. Close Thonny, unplug the Pico and plug it back in.

</details>

Run every check below from the `software` folder, with Thonny closed. **Unplug the Pico before you change any wires.** The one exception is the test wire in step 2.

Each check prints `PASS`, or the name of the problem and what to try, most likely first.

## 1. One wire

![One wire from GP15 to GP16](images/wiring-wire.svg)

1. Join GP15 (pin 20) to GP16 (pin 21) with one wire.
2. Plug in the Pico and run:

```powershell
python check_parts.py wire
```

**You should see** `Flashes seen: 100%`, a length near 10 us, and `PASS`.

**If not:**
- `No Pico found on USB`: try another cable. Some only charge.
- `Another program is using the Pico`: close Thonny.
- `NO SIGNAL`: check the wire is on pins 20 and 21, and pushed in fully.

Then take the wire out.

## 2. Receiver

![Receiver wiring](images/wiring-receiver.svg)

1. Put the MCP6022 across the middle gap of the breadboard, notch at the top.
2. Power it from **3V3 (pin 36), not VBUS**. Pico pins are not 5 V safe.
3. Add the parts one pin at a time:

| MCP6022 pin | Goes to |
|---|---|
| 8 | 3V3 |
| 4 | GND |
| 8 to 4 | 100 nF, close to the chip |
| 2 | Sensor's short leg. Its long leg goes to GND |
| 1 to 2 | 10k and 22 pF, side by side |
| 3 | 10k to 3V3, 1k to GND, 100 nF to GND |
| 1 to 5 | 1k |
| 7 to 5 | 100k |
| 6 | Potentiometer's middle pin, and 100 nF to GND |
| 7 | 100 ohm, then GP16 (pin 21) |

4. Connect the potentiometer's outer pins to 3V3 and GND.
5. You don't need a meter: the Pico can read voltages itself. Push one end of a spare wire into GP26 (pin 31). This is the test wire. **Never touch it to VBUS (pin 40)**, because 5 V can damage the Pico.
6. Plug in the Pico and run:

```powershell
python check_parts.py receiver
```

It tells you where to put the other end of the test wire, and when to turn the knob, shade the sensor and shine your phone's light at it.

**You should see** about 0.30 V on pin 3, 0.25 to 0.60 V on pin 1 in the shade, more than 1.2 V in bright light, and `PASS`.

**If not:**
- `THE KNOB NEVER REACHED 1.0 V`: check the knob's outer pins, and that the test wire is on its middle pin.
- `WRONG VOLTAGE ON PIN 3`: check the 10k goes to 3V3 and the 1k to GND.
- `WRONG VOLTAGE ON PIN 1`: shade the sensor, then turn it around.
- `THE SENSOR DOES NOT SEE THE LIGHT`: hold the light closer, then turn the sensor around.
- `PIN 7 DOES NOT FOLLOW THE LIGHT`: check the wires on pins 5, 6 and 7.

To read any voltage up to 3.3 V later, run `python check_parts.py volts`. To watch it live in the browser with a graph, run `python dashboard.py`. Close the page before you run a check, because only one program can use the Pico.

## 3. LED

![LED held against the sensor](images/wiring-led.svg)

1. Connect GP15 (pin 20) to the LED's long leg.
2. Connect its short leg to 220 ohm, then to GND.
3. Hold the LED against the sensor, tip to tip, and run:

```powershell
python check_parts.py led
```

**You should see** nearly all flashes seen, a length between 8 and 13 us, and `PASS`.

**If not:**
- `NO SIGNAL`: line up the LED. Some LEDs are dim, so then turn the knob down to 0.6 V (`python check_parts.py volts`, test wire on the knob's middle pin).
- `STUCK HIGH`: shade the sensor, then check the 1.0 V.
- `FLASHES TOO SHORT`: move the LED closer.
- `FLASHES TOO LONG`: move it back a little.

## 4. Laser

![Laser driver wiring](images/wiring-laser.svg)

1. Take out the LED and its 220 ohm resistor. Leave the receiver as it is. If you turned the knob down for the LED, set it back to 1.0 V.
2. Build the driver:

| From | To |
|---|---|
| GP15 (pin 20) | 1k, then Q1 base |
| Q1 collector | Q2 base, and 5k to VBUS |
| Q2 collector | Laser yellow wire, and 1k to VBUS |
| Q1 and Q2 emitters | GND |
| Laser red wire | VBUS (pin 40) |
| Laser black wire | GND |

3. Point the laser at a wall or paper, away from faces, then plug in the Pico. It should stay **off**.
4. Fix the laser and sensor down, a few cm apart. Put the test wire from GP26 on op-amp pin 1, then run:

```powershell
python dashboard.py
```

5. Pick **Op-amp pin 1** and press **Turn laser on**. The laser stays on while you aim. Find the spot with a piece of paper, then move the laser until the voltage is above 3 V (about 3.29 V is the most it reaches) and the page says `Aimed`. Press **Turn laser off**. It also goes off by itself when you close the page.
6. Close the page, then run:

```powershell
python check_parts.py laser
```

**You should see** the same as with the LED, and `PASS`.

**If not:**
- Laser always on or never on: check the transistor legs first.
- `UPSIDE DOWN`: one transistor is missing or bypassed.
- `NO SIGNAL`: aim again, as in step 5.
- `FLASHES TOO LONG`: too much light. Put tinted film in the way.
- `TOO MANY LOST FLASHES`: fix both ends down so nothing moves.

## 5. Block the beam

![A hand blocking the beam](images/wiring-block.svg)

This shows the data really travels by light, and does not leak through the wires.

1. Leave everything as it is and run:

```powershell
python check_parts.py block
```

2. When it says `BLOCK the beam now`, put your hand in front of the sensor and hold it there.
3. When it says `CLEAR the beam now`, take your hand away.

**You should see** `Good, nothing gets through`, then `Messages arrive again` and `PASS`.

**If not:**
- `STILL ARRIVING`: block it again with something solid. If it still arrives, move GP15's wires away from GP16's.
- `THE SIGNAL DID NOT COME BACK`: something was knocked. Aim again and repeat step 4.

## 6. Sender board

![Sender board wiring](images/wiring-sender.svg)

Until now one Pico did both jobs. Here the laser gets its own Pico and its own breadboard, so the two ends share nothing but light and can sit on two laptops. The board you already built becomes the receiver. Leave it as it is: its Pico keeps its own laser off while it listens.

You need a second breadboard and Pico H, the spare laser, two PN2222ABU, two 1k and one 5k.

1. Put MicroPython on the second Pico, as in [Set up once](#set-up-once). Then plug in both Picos and run `python put_program.py`. The first one needs it too: the files have changed since the first five steps. Mark the Picos SENDER and RECEIVER with tape.
2. Build the same driver as in step 4, in the same rows:

| From | To |
|---|---|
| GP15 (pin 20) | 1k, then Q1 base |
| Q1 collector | Q2 base, and 5k to VBUS |
| Q2 collector | Laser yellow wire, and 1k to VBUS |
| Q1 and Q2 emitters | GND |
| Laser red wire | VBUS (pin 40) |
| Laser black wire | GND |

3. Check that no wire goes from one board to the other.
4. Point the laser at paper, away from faces. Plug in only the sender's Pico and run:

```powershell
python check_parts.py sender
```

It turns the laser on for 4 seconds and asks what you see on the paper.

5. Plug in the receiver's Pico too, with its test wire from GP26 to op-amp pin 1. Aim the new laser at the sensor with the two pages, as in [Two Picos, two laptops](two-laptops.md). Close both pages, then run:

```powershell
python check_parts.py pair
```

It blinks the green light on one Pico and asks whether that is the sender. Then it sends test flashes and messages from one Pico to the other.

**You should see** nearly all flashes seen, a length between 8 and 13 us, `Messages arrive` and `PASS`.

**If not:**
- `THE LASER IS ON WHEN IT SHOULD BE OFF`: check Q2's legs first, then its 5k.
- `THE LASER DOES NOT COME ON`: check the red and yellow wires, then Q1.
- `NO SIGNAL`: aim again. Check you did not mix up the two Picos.

To move the sender to another laptop, follow [Two Picos, two laptops](two-laptops.md).

With the laser parts off the receiver's board, the light sensor can get [its own space](receiver-layout.md).

## Send something

```powershell
python talk.py
```

Type a message and press Enter. It goes out through the laser and comes back through the sensor.

To watch a picture arrive, slowly enough to film:

```powershell
python photo.py --file ../docs/images/planet.png --slow 0.1
```

## Measure it

This sends the edge code, the gap code, on-off keying and PPM in turn, and saves the results in `measurements/`. These are the first real numbers, so put the distance, film and room light in the note.

```powershell
python compare_codes.py --rounds 50 --note "distance, film, room light"
```

## Where the pins come from

The wiring is the circuit that passed in [tests/RESULTS.md](../tests/RESULTS.md). The pins were checked against the makers' pages:

- [Raspberry Pi Pico datasheet](https://datasheets.raspberrypi.com/pico/pico-datasheet.pdf), figure 2
- [Microchip MCP6022 datasheet](https://ww1.microchip.com/downloads/aemDocuments/documents/MSLD/ProductDocuments/DataSheets/MCP6021-Data-Sheet-DS20001685.pdf), page 1
- [Osram SFH 213 datasheet](https://docs.rs-online.com/f594/0900766b814f568d.pdf), page 5
- [Adafruit 1056 laser](https://www.adafruit.com/product/1056)
- [PN2222A](https://www.onsemi.com/pdf/datasheet/pn2222a-d.pdf) and [P2N2222A](https://www.onsemi.com/download/data-sheet/pdf/p2n2222a-d.pdf) datasheets

The pictures are drawn by [make_wiring.py](images/make_wiring.py).
