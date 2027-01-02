# Two Picos, two laptops

One laptop sends, the other receives, and only light goes between them. Each laptop has its own Pico and shows its own page. Doing it for the first time? Follow the [hardware day checklist](hardware-day.md).

| | Sender | Receiver |
|---|---|---|
| Board | Pico, laser and its driver | Pico, sensor and amplifier |
| Run in `software` | `python send_page.py` | `python listen_page.py` |
| The page has | A text box, a **+** button for pictures and files, and a laser button for aiming | What arrives, and the sensor's voltage for aiming |

**Never look into the beam or its reflection.**

## 1. Put our program on both Picos

The sender's board is [step 6 of the build guide](build-guide.md#6-sender-board). A new Pico needs MicroPython first, as in [Set up once](build-guide.md#set-up-once). Then plug in both and run this in the `software` folder:

```powershell
python put_program.py
```

Both Picos get the same two files. **A Pico that had our program before needs this again.** It should end with `Every Pico is ready`.

Put a piece of tape on each Pico: SENDER and RECEIVER.

## 2. Try both on one laptop first

Plug in both Picos. Open two terminals in the `software` folder, and run one page in each:

```powershell
python send_page.py
```

```powershell
python listen_page.py
```

Each page asks which Pico it should use. Press **Blink** to make a Pico's green light flash, then press **Use this** on the right one. The browser remembers it. To change it later, press **Pico on COM…** at the bottom of the page.

No hardware yet? Add `--demo` to both commands. They then send simulated light to each other.

## 3. Set up the second laptop

You do this once. It needs the internet only for this.

### Windows

1. Install [Python](https://www.python.org/downloads/). On its first screen, tick **Add python.exe to PATH**.
2. Download [the project as a ZIP](https://github.com/aryanyaksh-art/laser-link/archive/refs/heads/main.zip). Right-click it and choose **Extract All**.
3. Open the folder that holds `README.md`, right-click an empty spot and choose **Open in Terminal**. Then run:

```powershell
pip install -r requirements.txt
```

```powershell
cd software
```

4. Plug in the Pico and start this laptop's page. For the receiver:

```powershell
python listen_page.py
```

### Mac

1. Install [Python](https://www.python.org/downloads/).
2. Download [the project as a ZIP](https://github.com/aryanyaksh-art/laser-link/archive/refs/heads/main.zip) and double-click it.
3. Open **Terminal**, type `cd` and a space, drag the folder that holds `README.md` onto the window, and press Enter. Then run these one at a time:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cd software
```

4. Plug in the Pico and start this laptop's page. For the receiver:

```bash
python listen_page.py
```

Next time, open Terminal in the same folder and run only `source .venv/bin/activate`, `cd software` and the last command.

## 4. Aim and send

1. Put the test wire on the receiver board from GP26 (pin 31) to op-amp pin 1, as in [step 4 of the build guide](build-guide.md#4-laser).
2. On the sending page, press **Turn laser on**.
3. Move the laser until the receiving page shows more than 3 V and says `Aimed`. Press **Turn laser off**.
4. Type a message and press Enter.

The sender can't know whether a message arrived. So after each one it sends twice as many spare parts, and any spare can stand in for any part that is missing. If the receiving page still says a part is missing, press **Send again**: the parts it already has are kept. With `--setting auto`, all of it goes out at `safe` then.

Spare parts use the same light as sending everything 3 times, and work far better. **Simulated, not measured**, 1,000 pictures of 60 KB each:

| What goes wrong | Sent 3 times | Spare parts |
|---|---|---|
| 1 in 10 bursts lost | 87% arrive | 100% arrive |
| 1 in 3 bursts lost | 1% arrive | 100% arrive |
| A flickering beam, gone a third of the time | 2% arrive | 100% arrive |
| A hand in the beam a third of the time | 100% arrive | 100% arrive, 15% sooner |

To run this yourself: `python compare_repeats.py`.

## 5. Send a picture or a file

Drop it on the sending page, paste it, or press **+**.

- **Pictures** fill in on the receiving page as the light arrives. Big ones are made smaller first, to 800 × 608 pixels and 60 KB at most.
- **Files** arrive exactly as they were, up to 1 MB. The squares show which parts are there. **Save file** appears once all of it has arrived and was checked.

The sender uses the `safe` speed unless you choose another. The receiver notices by itself.

| Setting | Speed of one sending | Timing wobble it can take |
|---|---|---|
| `safe` | 173 kbit/s | 200 ns |
| `quick` | 229 kbit/s | 60 ns |
| `fast` | 290 kbit/s | 35 ns |
| `faster` | 332 kbit/s | 20 ns |
| `fastest` | 395 kbit/s | 9 ns |

These numbers are **simulated, not measured**. With the spare parts, the laser works 3 times as long, but a message is there as soon as enough of it has arrived. The distance test below shows which settings your beam can take.

The laptop reads each burst faster than the light brings it, so the page keeps up at every setting. Timed on our laptop with simulated bursts, at the wobble limit of each setting: 9 of 21 ms at `safe`, and 5 to 8 of 16 ms at the others. With 2% of the flashes lost, `faster` and `fastest` fall a little behind (17 to 18 of 16 ms). Then they catch up afterwards and nothing is lost. The first burst after the training takes about 120 ms, because the laptop then works out how the laser switches.

```powershell
python send_page.py --setting fast
```

**Don't know how steady your beam is? Use `--setting auto`.** It sends everything once at `faster` and the spare parts at `safe`. Either kind fills the holes of the other, and both together use no more light than `safe` alone. **Simulated, not measured**, 18 KB messages:

| Beam | `safe` is done after | `auto` is done after |
|---|---|---|
| Steady, 14 to 18 ns of wobble. Our short test link had 11 to 14 | 850 ms | 546 ms |
| The same, 1 in 3 bursts lost | 1,337 ms | 1,032 ms |
| Unsteady, 60 to 150 ns | 850 ms | 1,398 ms |
| 150 ns, and half of the bursts lost | 1,735 ms, 30 of 30 arrive | 2,242 ms, 25 of 30 arrive |

Every row is 30 messages. In the others all of them arrived.

So `safe` stays the normal setting. To run this yourself: `python compare_auto.py`.

**Stop sending** ends it early. To film a picture filling in slowly, start the sending page with `--slow`. This one takes ten times as long:

```powershell
python send_page.py --slow 0.1
```

## 6. Measure the distance

This tests all five speed settings at each distance and draws a chart. Leave the test wire on GP26, and close both pages first.

1. On the sending laptop, start the test. It repeats until you press Ctrl+C:

```powershell
python distance.py send
```

2. On the receiving laptop:

```powershell
python distance.py listen --note "room light, no film"
```

3. Type the distance in metres. Aim until the signal is as high as it gets, then press Enter. It records for about half a minute.
4. Move the laser, and type the next distance.

With both Picos on one laptop, run only `python distance.py both`.

Each distance is saved in `measurements/` with its raw recording, and the chart is `measurements/distance.png`. Ctrl+C halfway keeps what was recorded, and a later run adds to the chart. `python distance.py again` works everything out again from the raw recordings, so anyone can check it.

## If something is wrong

| You see | Try |
|---|---|
| `Plug the Pico in` | Another USB cable. Some only charge |
| `Another program is using` | Close Thonny, or any other page or check that uses this Pico |
| `This Pico has old files` | Run `python put_program.py`, as in part 1 |
| `There are 2 Picos on this laptop` | That check needs only one. Unplug the other, or add `--port` and the name it shows |
| `This user may not open` (Linux) | Run `sudo usermod -aG dialout $USER`, then log out and in again |
| The laser went off by itself | It does that after 5 minutes, when the laptop slept, and when the page that turned it on is closed. Turn it on again |
| The message does not arrive | Check the voltage: below 0.6 V in the dark, above 3 V with the laser on |
| `This kind of photo cannot be read here` | It is an iPhone HEIC photo. Save it as a JPEG, then send that |
| `bursts of light could not be read` | The light arrives, but too weak or too strong. Aim again |
| The page says `Stopped` | The program was closed. Run the command again |
