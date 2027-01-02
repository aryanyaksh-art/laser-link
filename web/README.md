# Laser Link in a browser

One page that sends or receives messages with a Laser Link Pico. Nothing to install: no Python, no driver, no app.

<p align="center"><img src="../docs/images/web-page.png" alt="Two browser windows. One sent HELLO EARTH, the other shows HELLO EARTH, arrived by light" width="100%"></p>

**Checked with emulated and stand-in Picos. Not yet run on the real ones.** The picture is from a stand-in run.

## Use it on a new computer

1. Get this `web` folder onto the computer: copy it from a USB stick, or [download the project](https://github.com/aryanyaksh-art/laser-link/archive/refs/heads/main.zip) and unzip it.
2. Plug in a Pico that already has the [Laser Link program](../docs/build-guide.md) on it. Use a USB cable that carries data.
3. Open `index.html` in Chrome, Edge or Firefox. It needs no internet.
4. Press **Send** or **Listen**, pick the Pico in the list, and press **Connect**.
5. To aim, press **Turn laser on** on the sending computer. Move the laser until the listening computer says it is aimed.
6. Type a message and press **Send**.

**Never look into the laser or its reflection.**

Close any other program that is using the Pico first. Only one can hold it at a time.

## Which browsers work

The page uses [Web Serial](https://developer.mozilla.org/en-US/docs/Web/API/Web_Serial_API) to reach the Pico. If the browser lacks it, the page says so.

| Browser | Works |
|---|---|
| Chrome, Edge on a computer | From version 89 |
| Opera on a computer | From version 75 |
| Firefox on a computer | From version 151. It may ask to add a permission first |
| Safari, and every browser on an iPhone or iPad | No |

These are the published versions. We ran it in Chrome on Windows.

## How it works

| File | What it does |
|---|---|
| `index.html` | The page |
| `pico.js` | Talks to the Pico. The only file that knows its commands |
| `oneway.js` | Turns a message into bursts, and bursts back into a message. Same as `software/oneway.py` |
| `edgecode.js` | The edge code and its repair. Same as `software/edgecode.py`, `blocks.py` and `finebit.py` |

- It works with the Python programs too: either side can be the page or `oneway.py`.
- Every message is sent 3 times. The listener needs each piece once.
- It sends at the safe setting, 1.0 µs steps. Add `?setting=quick` or `?setting=fast` to the address for 0.4 or 0.2 µs. The listener reads all three without being told.
- The code is plain JavaScript. Python in the browser (Pyodide) would add about 14 MB before numpy.

## Check it

Needs Python with numpy, Node 22 or newer, and Chrome.

```bash
python tests/web/test_web.py        # the page against the Python code, number for number
node tests/web/test_page.mjs        # typed text to shown text, in two real browser windows
```

What they found is in [the results](../tests/RESULTS.md#the-browser-page).

## Could the Pico carry the page itself?

Not with the standard program on it. The Pico can only show up as a USB drive if MicroPython is built specially for it: the option is off in version 1.22, which we use, and in the newest one. It also means a different file system, which wipes the Pico, and the whole Pico pauses whenever the computer writes to the drive. A web address or a USB stick does the same job with no risk to the working link.
