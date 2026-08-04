#!/usr/bin/env python3
"""Self-check: run `python3 test_claplock.py` (no framework, just asserts)."""

import numpy as np

from claplock import SR, BLOCK, MultiPress, hf_ratio


def test_multipress() -> None:
    fired = []
    mp = MultiPress(3, 1.2, lambda: fired.append(1))

    for t in (0.0, 0.3, 0.6):            # three presses inside the window
        mp.press(t)
    assert fired == [1], "3 fast presses should fire once"

    for t in (10.0, 12.0, 14.0):         # same count, spread too far apart
        mp.press(t)
    assert fired == [1], "slow presses must not fire"

    for t in (20.0, 20.4, 21.0, 21.4):   # stale ones age out, then 3 land
        mp.press(t)
    assert fired == [1, 1], "sliding window should fire on the 4th press"


def test_features() -> None:
    t = np.arange(BLOCK) / SR
    rng = np.random.default_rng(0)

    bass = np.sin(2 * np.pi * 120 * t).astype("float32")
    clap = (rng.standard_normal(BLOCK) * np.exp(-t * 400)).astype("float32")

    assert hf_ratio(bass) < 0.05, "a 120 Hz thump is not broadband"
    assert hf_ratio(clap) > 0.35, "a decaying noise burst is broadband"

    crest = lambda x: float(np.max(np.abs(x)) / (np.sqrt(np.mean(x * x)) + 1e-12))
    assert crest(bass) < 2.0 < crest(clap), "clap is peakier than a steady tone"


if __name__ == "__main__":
    test_multipress()
    test_features()
    print("ok")
