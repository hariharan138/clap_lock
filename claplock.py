#!/usr/bin/env python3
"""
claplock.py - triple-press a key to arm the mic, then clap to lock your Mac.

The microphone stays closed until you arm it, and closes again the moment
it hears a clap or the arm window expires.

Install:
    pip3 install -r requirements.txt

Run:
    python3 claplock.py                    # fn key x3, then clap
    python3 claplock.py --key f5
    python3 claplock.py --debug            # print detections, never lock

Permissions (System Settings -> Privacy & Security):
    Accessibility     -> your terminal / python  (to see key presses)
    Input Monitoring  -> your terminal / python
    Microphone        -> your terminal / python
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import threading
import time
from typing import Callable

import numpy as np
import sounddevice as sd
import Quartz

SR = 44100
BLOCK = 1024  # ~23 ms

# Virtual keycodes for the top row.
KEYCODES = {
    "f1": 122, "f2": 120, "f3": 99, "f4": 118, "f5": 96, "f6": 97,
    "f7": 98, "f8": 100, "f9": 101, "f10": 109, "f11": 103, "f12": 111,
    "f13": 105, "f14": 107, "f15": 113,
}


# ---------------------------------------------------------------- utilities

def cue(sound: str) -> None:
    """Short system sound so you know what state you're in."""
    subprocess.Popen(
        ["afplay", f"/System/Library/Sounds/{sound}.aiff"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )


def lock_screen(method: str) -> None:
    if method == "sleep":
        subprocess.run(["pmset", "displaysleepnow"], check=False)
    else:
        subprocess.run(
            ["osascript", "-e",
             'tell application "System Events" to keystroke "q" '
             'using {control down, command down}'],
            check=False,
        )


def hf_ratio(x: np.ndarray) -> float:
    """Share of spectral energy above 2 kHz. Claps are broadband; thumps are not."""
    spec = np.abs(np.fft.rfft(x * np.hanning(len(x))))
    freqs = np.fft.rfftfreq(len(x), 1.0 / SR)
    return float(spec[freqs > 2000].sum() / (spec.sum() + 1e-12))


# ------------------------------------------------------------ mic listening

class ClapListener:
    """Opens the mic only while armed, closes it as soon as it is done."""

    def __init__(self, args: argparse.Namespace) -> None:
        self.args = args
        self.busy = threading.Lock()

    def arm(self) -> None:
        if not self.busy.acquire(blocking=False):
            return  # already listening
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self) -> None:
        a = self.args
        try:
            print(f"[armed] mic on for {a.arm_timeout:.0f}s - clap now", flush=True)
            cue("Tink")
            heard = self._listen(a.arm_timeout)

            if heard:
                print("[clap] detected", flush=True)
                if a.debug:
                    print(">>> would lock now (debug mode)", flush=True)
                else:
                    cue("Submarine")
                    if a.delay:
                        time.sleep(a.delay)
                    lock_screen(a.method)
            else:
                print("[timeout] mic off", flush=True)
                cue("Pop")
        except Exception as exc:                       # mic denied, device busy
            print(f"[error] {exc}", file=sys.stderr, flush=True)
        finally:
            self.busy.release()

    def _listen(self, timeout: float) -> bool:
        """Return True if a clap-like transient is heard before the timeout."""
        a = self.args
        deadline = time.monotonic() + timeout
        floor = 0.002
        settle = time.monotonic() + 0.35   # ignore the keypress noise itself

        with sd.InputStream(samplerate=SR, channels=1,
                            blocksize=BLOCK, dtype="float32") as stream:
            while time.monotonic() < deadline:
                data, _ = stream.read(BLOCK)
                x = data[:, 0]

                rms = float(np.sqrt(np.mean(x * x)) + 1e-12)
                peak = float(np.max(np.abs(x)))
                crest = peak / rms

                # Only quiet blocks move the floor, so a clap can't raise it.
                if rms < floor * 4:
                    floor = 0.995 * floor + 0.005 * rms
                floor = max(floor, 1e-5)

                if time.monotonic() < settle:
                    continue

                loud = rms > max(a.min_rms, floor * a.sensitivity)
                if a.debug and loud:
                    print(f"    rms={rms:.4f} floor={floor:.5f} "
                          f"crest={crest:.1f} hf={hf_ratio(x):.2f}", flush=True)

                if loud and crest > a.min_crest and hf_ratio(x) > a.min_hf:
                    return True
        return False


# ------------------------------------------------------------ hotkey watcher

class MultiPress:
    """Counts presses of one key and fires once N land inside a time window."""

    def __init__(self, count: int, window: float,
                 on_trigger: Callable[[], None], debug: bool = False) -> None:
        self.count = count
        self.window = window
        self.on_trigger = on_trigger
        self.debug = debug
        self.times: list[float] = []

    def press(self, now: float | None = None) -> None:
        now = time.monotonic() if now is None else now
        self.times = [t for t in self.times if now - t <= self.window]
        self.times.append(now)
        if self.debug:
            print(f"  key press {len(self.times)}/{self.count}", flush=True)
        if len(self.times) >= self.count:
            self.times.clear()
            self.on_trigger()


def run_event_tap(key: str, counter: MultiPress) -> None:
    keycode = KEYCODES.get(key)
    fn_was_down = False
    tap = None

    def callback(proxy, type_, event, refcon):
        nonlocal fn_was_down

        if type_ in (Quartz.kCGEventTapDisabledByTimeout,
                     Quartz.kCGEventTapDisabledByUserInput):
            Quartz.CGEventTapEnable(tap, True)
            return event

        if key == "fn" and type_ == Quartz.kCGEventFlagsChanged:
            flags = Quartz.CGEventGetFlags(event)
            fn_down = bool(flags & Quartz.kCGEventFlagMaskSecondaryFn)
            if fn_down and not fn_was_down:      # rising edge only
                counter.press()
            fn_was_down = fn_down

        elif keycode is not None and type_ == Quartz.kCGEventKeyDown:
            code = Quartz.CGEventGetIntegerValueField(
                event, Quartz.kCGKeyboardEventKeycode)
            if code == keycode:
                counter.press()

        return event

    mask = (Quartz.CGEventMaskBit(Quartz.kCGEventFlagsChanged)
            | Quartz.CGEventMaskBit(Quartz.kCGEventKeyDown))

    tap = Quartz.CGEventTapCreate(
        Quartz.kCGHIDEventTap,
        Quartz.kCGHeadInsertEventTap,
        Quartz.kCGEventTapOptionListenOnly,   # never swallows your keystrokes
        mask,
        callback,
        None,
    )
    if tap is None:
        print("Could not create the event tap. Grant Accessibility and Input "
              "Monitoring permission to your terminal, then try again.",
              file=sys.stderr)
        sys.exit(1)

    source = Quartz.CFMachPortCreateRunLoopSource(None, tap, 0)
    Quartz.CFRunLoopAddSource(Quartz.CFRunLoopGetCurrent(), source,
                              Quartz.kCFRunLoopCommonModes)
    Quartz.CGEventTapEnable(tap, True)
    Quartz.CFRunLoopRun()


# -------------------------------------------------------------------- main

def main() -> int:
    p = argparse.ArgumentParser(description="Arm with a key, lock with a clap.")
    p.add_argument("--key", default="fn", help="fn (default) or f1..f15")
    p.add_argument("--presses", type=int, default=3)
    p.add_argument("--press-window", type=float, default=1.2,
                   help="seconds allowed for all presses")
    p.add_argument("--arm-timeout", type=float, default=8.0,
                   help="how long the mic stays open once armed")
    p.add_argument("--method", choices=["sleep", "keystroke"], default="sleep")
    p.add_argument("--delay", type=float, default=0.0,
                   help="grace period before locking")
    p.add_argument("--sensitivity", type=float, default=12.0)
    p.add_argument("--min-rms", type=float, default=0.02)
    p.add_argument("--min-crest", type=float, default=4.0)
    p.add_argument("--min-hf", type=float, default=0.35)
    p.add_argument("--debug", action="store_true")
    args = p.parse_args()

    if args.key != "fn" and args.key not in KEYCODES:
        print(f"Unknown key '{args.key}'. Use fn or one of: "
              f"{', '.join(KEYCODES)}", file=sys.stderr)
        return 2

    listener = ClapListener(args)
    counter = MultiPress(args.presses, args.press_window,
                         listener.arm, args.debug)

    print(f"Ready. Press {args.key} x{args.presses} to arm the mic, "
          f"then clap. Ctrl+C to quit.", flush=True)
    run_event_tap(args.key, counter)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\nStopped.")
