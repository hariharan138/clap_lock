# claplock

Triple-press **fn**, then **clap once** — your screen locks.

The microphone is closed at all times except during the short armed window
(default 8s). No network, no third-party services, and the event tap is
listen-only and reads nothing but fn/F-key press *timing* — never key content.

## Install

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
```

Run it:

```bash
.venv/bin/python claplock.py
```

Tune it safely (prints features, never locks):

```bash
.venv/bin/python claplock.py --debug
```

## Permissions

System Settings → Privacy & Security. Grant these to whatever *launches*
python — your terminal app (Terminal/iTerm) when running by hand, and the venv
python binary itself when running under launchd:

| Pane | Why | If missing |
|---|---|---|
| **Accessibility** | create the CGEventTap | `CGEventTapCreate` returns None → clear error, exit 1 |
| **Input Monitoring** | see fn / F-key events | tap creates but never fires |
| **Microphone** | open the stream when armed | `[error] ...` on arm, no listening |

After granting, quit and relaunch the app — macOS only re-checks at launch.
If the toggle exists but is stale, remove the entry with `−` and re-add it.

Locking is only as good as your lock settings: **System Settings → Lock Screen
→ "Require password after screen saver begins or display is turned off" →
Immediately**. Without it, `pmset displaysleepnow` just blanks the screen.

The fn key normally opens the emoji picker or Spotlight. **System Settings →
Keyboard → "Press 🌐 key to" → Do Nothing**, otherwise a triple-press also
pops that UI up. (Or use `--key f5`.)

## Options

| Flag | Default | Notes |
|---|---|---|
| `--key` | `fn` | or `f1`..`f15` |
| `--presses` | `3` | presses needed to arm |
| `--press-window` | `1.2` | seconds; sliding window |
| `--arm-timeout` | `8.0` | how long the mic stays open |
| `--method` | `sleep` | `sleep` = `pmset displaysleepnow`, `keystroke` = Ctrl+Cmd+Q |
| `--delay` | `0` | grace period before locking |
| `--debug` | off | print features on loud blocks, never lock |

## Threshold tuning

Run `--debug`, clap, and read the printed `rms / floor / crest / hf`. Set each
threshold between what your claps produce and what your room produces.

| Flag | Default | Raise it when | Lower it when |
|---|---|---|---|
| `--sensitivity` | `12` | a noisy room self-triggers (multiple of the adaptive noise floor) | claps in a loud room are missed |
| `--min-rms` | `0.02` | quiet clicks trigger it (absolute floor, mic-gain dependent) | you clap softly or sit far from the mic |
| `--min-crest` | `4.0` | speech or music triggers it — sustained sound has low crest | your clap is short and gets rejected |
| `--min-hf` | `0.35` | door slams, footsteps, desk thumps trigger it — those are bass-heavy | your mic rolls off treble and claps read as low-hf |

Typical clap: crest 8–20, hf 0.5–0.8. Typical speech: crest 2–4, hf 0.1–0.3.
Typical thump: crest can be high, but hf < 0.15 — that's what `--min-hf` is for.

## Run at login

The LaunchAgent is already written to
`~/Library/LaunchAgents/com.hari.claplock.plist` (RunAtLoad + KeepAlive, logs
to `/tmp/claplock.{out,err}.log`).

```bash
launchctl load ~/Library/LaunchAgents/com.hari.claplock.plist
```

Unload with `launchctl unload <same path>`. Under launchd the permission
prompts don't appear — grant Accessibility, Input Monitoring, and Microphone to
`claplock/.venv/bin/python` manually (drag it in with `+`, ⇧⌘G to type the
path), or run it once from the terminal first.

## Self-check

```bash
.venv/bin/python test_claplock.py
```

Covers the sliding press window and the crest/HF discrimination on synthetic
thump-vs-clap signals.
