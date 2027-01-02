# Try the page on a real Pico

About 20 minutes. The page has never been run on a real Pico, so go in this order and stop at the first thing that looks different.

**Never look into the laser or its reflection.** Point it at paper first.

## 1. Get ready

- [ ] The page is not in the main download yet. Get [this ZIP](https://github.com/aryanyaksh-art/laser-link/archive/refs/heads/claude/web-page-2ffff1.zip), right-click it and choose **Extract All**.
- [ ] Close Thonny, the Python pages and any check that is running. Only one program can use a Pico at a time.
- [ ] Plug in the Pico, or both of them. Open a terminal in the `software` folder you just extracted and run this. It should end with `Every Pico is ready`:

```powershell
python put_program.py
```

- [ ] If it says that `serial` is missing, run `pip install pyserial` and then the same again.
- [ ] Open `index.html` in the `web` folder with Chrome or Edge.

## 2. One Pico

Use the Pico with the laser on it.

| Do this | You should see |
|---|---|
| Press **Send**, pick the Pico, press **Connect** | `Ready to send` within a few seconds |
| Press **Blink** | The green light on the Pico blinks for 1.5 seconds |
| Press **Turn laser on** | The laser is on and steady |
| Press **Turn laser off** | It goes off in about a quarter of a second |
| Double-click **Turn laser on**, then double-click **Turn laser off** | Each double click counts as one. At the end the laser is off |
| Turn the laser on, then close the tab | The laser goes off in about a quarter of a second |
| Open the page again, connect, and unplug the Pico | `Unplugged`. Plug it in again: `Ready to send`, without a click |

**If the laser ever stays on, unplug the Pico** and write down what you pressed last.

## 3. Two Picos on one computer

- [ ] On the sensor's board, put the test wire from GP26 (pin 31) on op-amp pin 1. It gives the voltage for aiming.
- [ ] Plug in both. Open the page twice, in two windows side by side. Press **Send** in one and **Listen** in the other. **Blink** shows which Pico each one has.

| Do this | You should see on the listening page |
|---|---|
| Nothing yet | `Waiting for a message`, and the sensor's voltage, which changes a little |
| Turn the laser on and aim | The voltage goes up. Above 3 V it says `Aimed` |
| Turn the laser off, type `HELLO EARTH`, press Enter | `HELLO EARTH`, with `1 block, checked` |
| Put a card in the beam and send again | Nothing new. This shows that it comes by light |
| Take the card out and press **Send again** | The message |
| Send a photo with **+** | It fills in, and ends with `all checked` |
| Send a photo and hold a card in the beam for about 2 seconds | It still gets there whole. If not, the missing parts stay dark and **Send again** fills them |
| Send a small file, save it and open it | The same file |

## 4. Two computers

- [ ] Copy the `web` folder to the other computer. It needs no Python and no internet, only Chrome, Edge or Firefox.
- [ ] Plug one Pico into each, aim again and send a message. No wire goes between the computers.

## 5. Faster

Add one of these to the address of the **sending** page, and press Enter. The listening page needs no change.

| Address ends with | What to look for |
|---|---|
| `index.html?setting=quick`, then `fast`, `faster` and `fastest` | The fastest one that still arrives every time |
| `index.html?setting=auto` | A photo arrives sooner than at the normal setting if the beam is good, and still arrives if it is not |

## Write down

For each step: did it do what the table says, which setting, how far apart, and the room's light. If something went wrong, take a screenshot and note the small text under the big words.

More problems and what to do: [the list in the README](README.md#if-something-is-wrong).
