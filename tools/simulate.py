"""Headless stress test for the cat's brain.  Run:  python tools/simulate.py
Simulates ~40 virtual minutes with random cursor movement, clicks, drags, menu commands,
vanishing windows and scale changes, checking invariants on every frame."""
import math
import os
import random
import sys
from collections import Counter

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from cat_logic import ANIMS, CatBrain, Platform  # noqa: E402

FRAMES = {"idle": 6, "walk": 5, "run": 5, "sit": 4, "sleep": 4, "jump": 5, "play": 5, "stretch": 5}
GROUND_STATES = {"idle", "sit", "walk", "play", "stretch", "sleep", "seekfloor", "swat_state",
                 "pet", "startle", "prep", "land", "chase"}


def make_platforms(t, rng):
    pl = [Platform(0, 1920, 1040, key="floor0", kind="floor")]
    pl.append(Platform(300, 900, 740, key="w1"))
    if int(t / 120) % 3 != 2:                                  # window w2 closes now and then
        pl.append(Platform(1100 + 40 * math.sin(t / 7), 1700 + 40 * math.sin(t / 7), 860, key="w2"))
    return pl


def run(seed, minutes=40, scale=0.75):
    rng = random.Random(seed)
    cat = CatBrain(scale=scale, rng=random.Random(seed + 1000))
    cat.set_platforms(make_platforms(0, rng), (0, 0, 1920, 1080))
    cur = [960.0, 500.0]
    tgt = [960.0, 500.0]
    visited, anims = Counter(), Counter()
    dt, steps = 1 / 60.0, int(minutes * 60 * 60)
    dragging = False
    for i in range(steps):
        t = i * dt
        if i % 30 == 0:
            cat.set_platforms(make_platforms(t, rng))
        # cursor: bursts of motion, long rests
        if rng.random() < 0.004:
            tgt = [rng.uniform(50, 1870), rng.uniform(100, 1040)]
        if rng.random() < 0.002:
            tgt = cur[:]
        cur[0] += (tgt[0] - cur[0]) * 0.08
        cur[1] += (tgt[1] - cur[1]) * 0.08

        r = rng.random()
        if not dragging:
            if r < 0.0006:
                cat.click()
            elif r < 0.0008:
                cat.double_click()
            elif r < 0.0010:
                cat.command(rng.choice(["pet", "play", "stretch", "sleep", "come", "hop", "run"]))
            elif r < 0.00115:
                cat.begin_drag((cat.x, cat.y - 40))
                dragging, drag_end = True, i + rng.randint(5, 120)
            elif r < 0.00118:
                cat.follow = False
            elif r < 0.00120:
                cat.set_scale(rng.choice([0.45, 0.75, 1.0, 1.3]))
            elif r < 0.00122:
                cat.perch = not cat.perch
        else:
            cat.drag_to((cur[0], cur[1]), dt)
            if i >= drag_end:
                cat.end_drag()
                dragging = False

        cat.update(dt, tuple(cur))

        # ------- invariants
        assert all(math.isfinite(v) for v in (cat.x, cat.y, cat.vx, cat.vy)), (i, cat.x, cat.y)
        l, tp, rr, b = cat.bounds
        if cat.state != "drag":
            assert l <= cat.x <= rr, (i, cat.x, cat.state)
        assert cat.y < b + 700, (i, cat.y, cat.state)
        if cat.state in GROUND_STATES:
            assert cat.platform is not None, (i, cat.state)
            assert abs(cat.y - cat.platform.y) < 1e-6, (i, cat.state, cat.y, cat.platform.y)
        sheet, idx, flip = cat.sprite
        assert sheet in FRAMES and 0 <= idx < FRAMES[sheet], (i, cat.state, sheet, idx)
        assert isinstance(flip, bool)
        assert len(cat.particles) <= 60
        assert 0.0 <= cat.energy <= 1.0
        visited[cat.state] += 1
        anims[sheet] += 1
    return visited, anims


if __name__ == "__main__":
    total_v, total_a = Counter(), Counter()
    for seed in range(6):
        v, a = run(seed)
        total_v.update(v)
        total_a.update(a)
        print("seed %d ok" % seed)
    print("\nstate time (frames):")
    for k, n in sorted(total_v.items(), key=lambda kv: -kv[1]):
        print("  %-11s %8d" % (k, n))
    print("sprite sheets used:", dict(total_a))
    missing = set(FRAMES) - set(total_a)
    assert not missing, "never used: %s" % missing
    needed = {"idle", "sit", "walk", "sleep", "stretch", "play", "chase", "pet", "air", "land",
              "prep", "startle", "drag", "seekfloor", "swat_state"}
    assert needed <= set(total_v), "states never reached: %s" % (needed - set(total_v))
    print("\nALL CHECKS PASSED")
