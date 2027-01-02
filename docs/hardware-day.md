# Hardware day checklist

From one Pico to two laptops, in order. Each step ends with what you should see. If you see something else, the program says what to try.

**Never look into the beam or its reflection.**

Run everything in the `software` folder, with Thonny closed. Only one program can use a Pico at a time, so close a page before you run a check.

## Before

- [ ] Get the newest files: `git pull`, or download [the ZIP](https://github.com/aryanyaksh-art/laser-link/archive/refs/heads/main.zip) again.
- [ ] `pip install -r requirements.txt`
- [ ] Have ready: the second Pico, breadboard, laser and USB cable, the driver parts from [step 6](build-guide.md#6-sender-board), and tape.

## A. Last test with one Pico

`compare_codes.py`, `talk.py` and `photo.py` need the laser and the sensor on the **same** Pico. So do this before the laser gets its own board.

- [ ] `python put_program.py` → `Every Pico is ready`
- [ ] `python check_parts.py laser` → `PASS`
- [ ] `python compare_codes.py --rounds 50 --note "___ cm, no film, room light, session 1"` → a new file in `measurements/`
- [ ] Aim again and repeat it as session 2, 3 and so on. Six sessions on two days count most of all. [What to measure next](next-measurements.md) has the rest, in order

## B. Two Picos

- [ ] Put [MicroPython](build-guide.md#set-up-once) on the new Pico: hold BOOTSEL, plug it in, drop the `.uf2` file on it.
- [ ] Plug in both Picos. `python put_program.py` → `Every Pico is ready`
- [ ] Mark them SENDER and RECEIVER with tape, then unplug both.
- [ ] Build the [sender board](build-guide.md#6-sender-board). No wire may go from one board to the other.
- [ ] Point the laser at paper. Plug in **only the sender**. It should stay dark.
- [ ] `python check_parts.py sender` → `PASS`

## C. Aim, on one laptop

- [ ] Put the receiver's test wire from GP26 (pin 31) to op-amp pin 1, and plug in both Picos.
- [ ] Open two terminals: `python send_page.py` in one, `python listen_page.py` in the other. Pick the right Pico on each page. **Blink** shows which is which.
- [ ] Press **Turn laser on**. Move the laser until the other page says `Aimed` (above 3 V). Press **Turn laser off**.
- [ ] Type a message and press Enter → it shows up on the other page.
- [ ] Close both pages.
- [ ] `python check_parts.py pair` → `PASS`, and the fastest setting that works

## D. Measure

- [ ] `python distance.py both --passes 15 --note "room light, no film"`. Type the distance in metres, press Enter once to measure and wait a minute → five lines with how much arrived
- [ ] Move the laser, aim again and type the next distance. Do the first distance again at the end. Press only Enter to stop → the chart is `measurements/distance.png`

## E. Second laptop

- [ ] [Set it up](two-laptops.md#3-set-up-the-second-laptop). This needs the internet.
- [ ] Move the sender's Pico to it. There: `python send_page.py`. On the first laptop: `python listen_page.py`
- [ ] Aim again, as in C, and send a message → it arrives with only light between the laptops
- [ ] Send a picture. To film it filling in: `python send_page.py --slow 0.1`

## If it stops you

| You see | Do this |
|---|---|
| `No Pico found on USB` | Another cable: some only charge. A new Pico needs MicroPython first |
| `Another program is using the Pico` | Close Thonny, both pages and any check that is still running |
| `This Pico has old files` | `python put_program.py` |
| `There are 2 Picos on this laptop` | That check needs one. Unplug the other |
| `The two Picos were mixed up` | Nothing to do: the check goes on the right way round. Fix the tape |
| `NO SIGNAL` or `No light reached the sensor` | Aim again, as in C |
| The message arrives only partly | Press **Send again**. The parts it already has are kept |

More is in [Two Picos, two laptops](two-laptops.md#if-something-is-wrong).
