# Laser Link in a browser

One page that sends or receives messages, pictures and files with a Laser Link Pico. Nothing to install: no Python, no driver, no app.

<p align="center"><img src="../docs/images/web-page.png" alt="Two browser windows. One sent HELLO EARTH, the other shows HELLO EARTH, arrived by light" width="100%"></p>

**Checked with emulated and stand-in Picos. Not yet run on the real ones: [try it, step by step](try-it.md).** The picture is from a stand-in run.

## Use it on a new computer

1. Get this `web` folder onto the computer: copy it from a USB stick, or [download the project](https://github.com/aryanyaksh-art/laser-link/archive/refs/heads/main.zip) and unzip it.
2. Plug in a Pico that already has the [Laser Link program](../docs/build-guide.md) on it. Use a USB cable that carries data.
3. Open `index.html` in Chrome, Edge or Firefox. It needs no internet.
4. Press **Send** or **Listen**, pick the Pico in the list, and press **Connect**.
5. Two Picos on one computer? Open the page twice, in two windows. Press **Blink** to see which Pico a page is using.
6. To aim, press **Turn laser on** on the sending computer. Move the laser until the listening computer says it is aimed.
7. Type a message and press Enter. Shift+Enter starts a new line. On the other computer, **Copy** copies it.
8. To send a picture or a file, press **+**, drop it on the page, or paste it. It is sent straight away, and **Stop sending** ends it. If you close the page, the laser goes off by itself.
9. On the other computer a picture fills in as it arrives. Press **Save picture** or **Save file** to keep it.

**Never look into the laser or its reflection.**

## If something is wrong

| You see | Try |
|---|---|
| `Some of this page is missing` | The page was opened from inside the zip. Extract the whole folder first |
| `This browser can't reach the Pico` | Use Chrome, Edge or Firefox on a computer, and open `index.html` from the folder or from an `https://` address |
| No Pico in the list | Another USB cable. Some only charge. A new Pico only shows up once it has [MicroPython](../docs/build-guide.md#set-up-once) |
| `Another program or tab is using this Pico` | Close Thonny, the Python pages, or the other tab |
| `This computer has more than one Pico` | After a replug the browser can't tell them apart. Press **Choose the Pico** |
| The laser does not turn on | This page may have the listening Pico. Press **Blink** to check, and **Change** to pick again |
| `This Pico has old Laser Link files` or `no Laser Link program` | On a computer with Python, run `python put_program.py` in the `software` folder, with the Pico plugged in. It puts the newest files on it. Then press **Choose the Pico**. A new Pico needs [MicroPython](../docs/build-guide.md#set-up-once) first |
| `too old for this speed setting` | `faster`, `fastest` and `auto` need the newest two files on the Pico. Run `python put_program.py`, or choose Safe, Quick or Fast |
| `Unplugged` | Plug it back in. The page carries on by itself. Your words are still there, and so is what had arrived |
| Dots in the message, dark parts in a picture, dark squares for a file, or nothing arrives | Something was in the beam. Press **Send again**: only the missing parts are filled in |
| `Too big` | A file can be up to 1 MB. Pictures of any size are made to fit |
| `This browser cannot open that kind of photo` | An iPhone photo (HEIC). Save it as a JPEG first |
| `Light is arriving, but too weak or too shaky to read` | Aim again |

## Which browsers work

The page uses [Web Serial](https://developer.mozilla.org/en-US/docs/Web/API/Web_Serial_API) to reach the Pico. If the browser lacks it, the page says so.

| Browser | Works |
|---|---|
| Chrome, Edge on a computer | From version 89 |
| Opera on a computer | From version 75 |
| Firefox on a computer | From version 151. It may ask to add a permission first |
| Safari, and every browser on an iPhone or iPad | No |

These are the published versions. We ran it in Chrome and Edge on Windows.

## How it works

| File | What it does |
|---|---|
| `index.html` | The page |
| `pico.js` | Talks to the Pico. The only file that knows [its commands](../docs/pico-protocol.md) |
| `oneway.js` | Turns a message into bursts, and bursts back into a message. Same as `software/oneway.py` and `spare.py` |
| `picture.js` | Cuts pictures and files into pieces that each work alone, and puts them together. Same as `software/picture.py` |
| `offline.js` | Keeps the page working without internet, if it was opened from a web address |
| `edgecode.js` | The edge code and its repair. Same as `software/edgecode.py`, `blocks.py`, `finebit.py` and `finer.py` |

- It works with the [Python pages](../docs/two-laptops.md) too: either side can be this page or theirs.
- It sends text up to 5,000 letters and files up to 1 MB. After each message come twice as many [spare parts](../docs/light-format.md#spare-parts), and any of them can fill any hole.
- A picture becomes a JPEG of at most 800 x 608 pixels and 60 KB. Every 16 x 16 square is packed by itself, so one that is missing stays dark and spoils nothing around it.
- A file that arrives is only offered to be saved, once all of it is there and checked. The page never opens it, and takes signs out of its name that could fool somebody.
- **Speed** on the sending page sets the steps: Safe 1.0 µs, Quick 0.4, Fast 0.2, Faster 0.1 and Fastest 0.05. Auto is a fast try first, and spare parts at the safe setting. The listener reads all of them without being told. The page keeps the choice in its address, as `?setting=quick`.
- The code is plain JavaScript. Python in the browser (Pyodide) would add about 14 MB before numpy.

## Check it

Needs Python with numpy and Pillow, Node 22 or newer, and Chrome.

```bash
python tests/web/test_web.py        # the page against the Python code, number for number and byte for byte
node tests/web/test_page.mjs        # from one real browser window to another
```

What they found is in [the results](../tests/RESULTS.md#the-browser-page).

## Could the Pico carry the page itself?

Not with the standard program on it. The Pico can only show up as a USB drive if MicroPython is built specially for it: the option is off in version 1.22, which we use, and in the newest one. It also means a different file system, which wipes the Pico, and the whole Pico pauses whenever the computer writes to the drive. A web address or a USB stick does the same job with no risk to the working link.
