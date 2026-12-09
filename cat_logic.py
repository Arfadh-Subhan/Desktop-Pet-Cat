"""The cat's brain: behaviour, physics and animation timing.

Pure Python -- no Qt, no Windows calls -- so it can be simulated and tested anywhere.
The window code (cat_pet.py) feeds it the cursor position + the "platforms" the cat can
stand on, and draws whatever sprite / particles the brain says.

Coordinates are logical screen pixels.  (x, y) is the point between the cat's feet.
"""
import math
import random
from dataclasses import dataclass


# --------------------------------------------------------------------------- tuning
WALK_SPEED = 95.0       # px/s at scale 1.0 (everything below is multiplied by the scale)
RUN_SPEED = 360.0
GRAVITY = 3200.0
EDGE_MARGIN = 8.0
MAX_HOP_UP = 300.0      # highest ledge the cat will try to jump onto
MAX_HOP_DOWN = 520.0
MAX_AIR_SPEED = 560.0


@dataclass
class Platform:
    """A horizontal ledge: the taskbar / screen bottom ("floor") or the top edge of a window."""
    x0: float
    x1: float
    y: float
    key: object = None
    kind: str = "window"      # "floor" | "window"


# name -> (timeline [(frame, ms)], loops?, native facing (+1 = drawn facing right, -1 = left), sheet)
ANIMS = {
    "idle":    ([(0, 1100), (1, 700), (2, 130), (3, 170), (4, 900), (5, 700)], True, 1, "idle"),
    "sit":     ([(0, 1000), (1, 800), (0, 500), (2, 900), (3, 450), (0, 700)], True, 1, "sit"),
    "walk":    ([(i, 115) for i in range(5)], True, 1, "walk"),
    "run":     ([(i, 62) for i in range(5)], True, 1, "run"),
    "sleep":   ([(0, 1200), (1, 1200), (2, 1200), (3, 1200), (2, 1200), (1, 1200)], True, -1, "sleep"),
    "stretch": ([(0, 280), (1, 280), (2, 320), (3, 1200), (4, 800)], False, -1, "stretch"),
    "play":    ([(0, 320), (1, 260), (2, 220), (3, 220), (4, 320), (3, 220), (2, 220), (1, 260)], True, 1, "play"),
    "swat":    ([(2, 150), (3, 240), (2, 150)], False, 1, "play"),
}
JITTER = {"idle", "sit"}            # these get slightly random timing so the cat never looks looped
NATIVE_FACING = {"jump": 1}


class Animator:
    def __init__(self, rng):
        self.rng = rng
        self.name = None
        self.sheet = "idle"
        self.frame = 0
        self.native = 1
        self.loop = True
        self.done = False
        self._seq = []
        self._i = 0
        self._t = 0.0
        self._dur = 1.0

    def play(self, name, restart=False):
        if name == self.name and not restart:
            return
        seq, loop, native, sheet = ANIMS[name]
        self.name, self._seq, self.loop, self.native, self.sheet = name, seq, loop, native, sheet
        self._i, self._t, self.done = 0, 0.0, False
        self._set()

    def hold(self, sheet, idx, native=1):
        """Show one fixed frame (used for the jump phases, being carried, etc.)."""
        key = "hold:%s:%d" % (sheet, idx)
        if self.name == key:
            return
        self.name, self.sheet, self.frame, self.native = key, sheet, idx, native
        self._seq, self.loop, self.done = [], True, False

    def _set(self):
        f, ms = self._seq[self._i]
        self.frame = f
        jitter = self.rng.uniform(0.85, 1.2) if self.name in JITTER else 1.0
        self._dur = ms * jitter

    def update(self, dt_ms):
        if not self._seq or self.done:
            return
        self._t += dt_ms
        while self._t >= self._dur:
            self._t -= self._dur
            if self._i + 1 < len(self._seq):
                self._i += 1
            elif self.loop:
                self._i = 0
            else:
                self.done = True
                return
            self._set()


class CatBrain:
    CALM = ("idle", "sit", "walk", "play", "stretch")

    def __init__(self, scale=0.75, rng=None):
        self.rng = rng or random.Random()
        self.s = scale
        self.anim = Animator(self.rng)
        self.platforms = []
        self.bounds = (0.0, 0.0, 1920.0, 1080.0)       # union of the screens' work areas
        self.cursor = (0.0, 0.0)
        self.cur_speed = 0.0
        self._last_cursor_move = -99.0
        self.cursor_active = False

        # user-facing switches
        self.auto_chase = True
        self.follow = False
        self.perch = True

        self.x = self.y = 0.0
        self.vx = self.vy = 0.0
        self.facing = 1
        self.tilt = 0.0
        self.platform = None
        self.ignore_key = None
        self.ignore_until = -1.0

        self.state = "air"
        self.t = 0.0
        self.dur = None
        self.age = 0.0
        self.energy = 0.8
        self.last_sleep = 0.0
        self.chase_cd = 25.0
        self.glance_t = 0.0
        self.goal = None
        self.queued = None
        self.pending = None
        self.running = False
        self.tx = 0.0
        self.speed = 0.0
        self.launch = None
        self.clicks = []
        self.particles = []
        self.perch_since = None
        self._particle_t = 0.0
        self._drag_off = (0.0, 0.0)
        self._drag_v = (0.0, 0.0)
        self._spawned = False
        self.chase_left = 10.0

    # ------------------------------------------------------------------ public api
    def set_scale(self, scale):
        self.s = scale

    def set_platforms(self, platforms, bounds=None):
        self.platforms = list(platforms)
        if bounds:
            self.bounds = tuple(bounds)

    @property
    def sprite(self):
        """(sheet name, frame index, mirrored?)"""
        return self.anim.sheet, self.anim.frame, self.facing != self.anim.native

    def floors(self):
        return [p for p in self.platforms if p.kind == "floor"]

    def spawn(self):
        fl = self.floors() or self.platforms
        if fl:
            p = self.rng.choice(fl)
            self.x = self.rng.uniform(p.x0 + 120 * self.s, max(p.x0 + 121 * self.s, p.x1 - 120 * self.s))
            self.y = p.y - 260 * self.s
        else:
            self.x, self.y = self.bounds[0] + 200, self.bounds[3] - 260
        self.vx = self.vy = 0.0
        self.platform = None
        self._spawned = True
        self._go("air")

    def update(self, dt, cursor):
        dt = max(0.0, min(dt, 0.05))
        if not self._spawned:
            self.spawn()
        self.age += dt
        self.t += dt
        self._track_cursor(dt, cursor)
        self.chase_cd = max(0.0, self.chase_cd - dt)
        self._drain(dt)
        getattr(self, "_s_" + self.state)(dt)
        self._maybe_start_chase(dt)
        self._tick_particles(dt)
        self.anim.update(dt * 1000.0)
        self._clamp()

    # ------------------------------------------------------------------ user interaction
    def click(self):
        if self.state == "drag":
            return
        now = self.age
        self.clicks = [c for c in self.clicks if now - c < 3.0] + [now]
        if len(self.clicks) >= 6:
            self.clicks.clear()
            self._startle(run_away=True)
        elif self.state == "sleep":
            self._startle(wake=True)
        elif self.state in ("air", "prep", "land"):
            self.spawn_hearts(2)
        else:
            self._face_cursor(force=True)
            self.vx = 0
            self._go("pet", dur=1.9)
            self.spawn_hearts(3)

    def double_click(self):
        if self.state in ("drag", "air", "prep", "sleep"):
            return
        self._face_cursor(force=True)
        self._go("play", dur=4.0)
        self.spawn_sparks(5)
        self.spawn_hearts(2)

    def begin_drag(self, cursor):
        self.platform = None
        self.goal = None
        self.queued = None
        self._drag_off = (self.x - cursor[0], self.y - cursor[1])
        self._drag_v = (0.0, 0.0)
        if self.state == "sleep":
            self.spawn_exclaim()
        self._go("drag")

    def drag_to(self, cursor, dt=1 / 60.0):
        nx, ny = cursor[0] + self._drag_off[0], cursor[1] + self._drag_off[1]
        k = 0.35
        ivx, ivy = (nx - self.x) / max(dt, 1e-3), (ny - self.y) / max(dt, 1e-3)
        self._drag_v = (self._drag_v[0] * (1 - k) + ivx * k, self._drag_v[1] * (1 - k) + ivy * k)
        self.x, self.y = nx, ny
        if abs(self._drag_v[0]) > 60:
            self.facing = 1 if self._drag_v[0] > 0 else -1

    def end_drag(self):
        lim = 700.0 * self.s
        self.vx = max(-lim, min(lim, self._drag_v[0] * 0.6))
        self.vy = max(-lim, min(lim, self._drag_v[1] * 0.6))
        self.tilt = 0.0
        self.pending = "dropped"
        self._go("air")

    def command(self, name):
        """Menu / tray commands.  Applied right away when the cat is on the ground, otherwise on landing."""
        if self.state == "drag":
            return
        if self.state in ("air", "prep", "land"):
            self.queued = name
            return
        self.queued = None
        self._face_cursor(force=True)
        if name == "pet":
            self._go("pet", dur=2.2)
            self.spawn_hearts(4)
        elif name == "play":
            self._go("play", dur=6.0)
        elif name == "stretch":
            self._go("stretch")
        elif name == "sleep":
            self.energy = min(self.energy, 0.3)
            self._begin_sleep()
        elif name == "come":
            self.follow = False
            self._begin_chase(forced=True, dur=16.0)
        elif name == "hop":
            self._start_hop()
        elif name == "run":
            self._begin_run()

    # ------------------------------------------------------------------ core helpers
    def _go(self, state, dur=None):
        self.state = state
        self.t = 0.0
        self.dur = dur

    def _rand(self, a, b):
        return self.rng.uniform(a, b)

    def _track_cursor(self, dt, cur):
        px, py = self.cursor
        d = math.hypot(cur[0] - px, cur[1] - py)
        self.cur_speed = 0.85 * self.cur_speed + 0.15 * (d / max(dt, 1e-3))
        if d > 2:
            self._last_cursor_move = self.age
        self.cursor = (float(cur[0]), float(cur[1]))
        self.cursor_active = (self.age - self._last_cursor_move) < 0.4 and self.cur_speed > 150

    def _drain(self, dt):
        rate = {"sleep": -0.018, "run": 0.02, "walk": 0.008, "chase": 0.012, "air": 0.01}.get(self.state, 0.004)
        self.energy = min(1.0, max(0.0, self.energy - rate * dt))

    def _face_cursor(self, force=False):
        dx = self.cursor[0] - self.x
        if abs(dx) > 25 * self.s or force:
            self.facing = 1 if dx >= 0 else -1

    def _glance(self, dt):
        self.glance_t -= dt
        if self.glance_t <= 0:
            self.glance_t = self._rand(1.2, 3.5)
            if self.rng.random() < 0.6 and math.hypot(self.cursor[0] - self.x, self.cursor[1] - self.y) < 700:
                self._face_cursor()

    def _clamp(self):
        l, t, r, b = self.bounds
        if self.state != "drag":
            self.x = min(max(self.x, l + 10), r - 10)

    def _sync_platform(self):
        """Stay on the ledge we are standing on (it may move with a dragged window); fall if it is gone."""
        p = self.platform
        if p is None:
            return False
        for q in self.platforms:
            if q.key == p.key and q.x0 - 10 <= self.x <= q.x1 + 10:
                self.platform = q
                self.y = q.y
                return True
        self._fall()
        return False

    def _grounded(self):
        if self.platform is None or not self._sync_platform():
            return False
        if self.platform.kind != "floor":
            if self.perch_since is None:
                self.perch_since = self.age
        else:
            self.perch_since = None
        return True

    def _fall(self):
        self.platform = None
        self.vx *= 0.3
        self.vy = 0.0
        self.running = False
        self._go("air")

    def _advance(self, dx):
        """Move along the current ledge.  Returns False when the edge is reached."""
        p = self.platform
        nx = self.x + dx
        lo, hi = p.x0 + EDGE_MARGIN, p.x1 - EDGE_MARGIN
        l, _, r, _ = self.bounds
        lo, hi = max(lo, l + 12), min(hi, r - 12)
        if nx < lo or nx > hi:
            self.x = min(max(nx, lo), hi)
            return False
        self.x = nx
        return True

    # ------------------------------------------------------------------ choosing what to do
    def _choose_next(self):
        s, e = self.s, self.energy
        if self.queued:
            q, self.queued = self.queued, None
            self.command(q)
            return
        on_floor = self.platform is not None and self.platform.kind == "floor"
        opts = {"idle": 14, "sit": 14, "walk": 26, "run": 5 + 10 * e, "stretch": 5, "play": 9, "hop": 6 if self.perch else 2}
        since_sleep = self.age - self.last_sleep
        if e < 0.35:
            opts["sleep"] = 30 + (0.35 - e) * 200
        elif since_sleep > 150:
            opts["sleep"] = 3 * (since_sleep - 150) / 30
        if not on_floor:
            opts["hop"] = 12
            if self.perch_since is not None and self.age - self.perch_since > 70:
                opts["seekfloor"] = 40
        names = list(opts)
        pick = self.rng.choices(names, weights=[opts[n] for n in names])[0]
        if pick in ("idle", "sit"):
            self._go(pick, dur=self._rand(3, 8))
        elif pick == "walk":
            self._begin_walk(running=False)
        elif pick == "run":
            self._begin_run()
        elif pick == "stretch":
            self._go("stretch")
        elif pick == "play":
            self._go("play", dur=self._rand(4, 8))
        elif pick == "hop":
            self._start_hop()
        elif pick == "sleep":
            self._begin_sleep()
        elif pick == "seekfloor":
            self.goal = "floor"
            self._go("seekfloor")

    def _begin_walk(self, running):
        s, p = self.s, self.platform
        lo, hi = max(p.x0, self.bounds[0]) + 30 * s, min(p.x1, self.bounds[2]) - 30 * s
        if hi <= lo:
            self._go("idle", dur=self._rand(2, 4))
            return
        for _ in range(6):
            tx = self._rand(lo, hi)
            if abs(tx - self.x) > (200 if running else 60) * s:
                break
        self.tx, self.running = tx, running
        self.speed = (RUN_SPEED if running else WALK_SPEED) * s * self._rand(0.85, 1.15)
        self._go("walk", dur=25.0)

    def _begin_run(self):
        self._begin_walk(running=True)
        self.spawn_dash()

    def _begin_sleep(self):
        if self.platform is not None and self.platform.kind == "floor":
            self.goal = None
            self.last_sleep = self.age
            self._go("sleep", dur=self._rand(40, 110))
        else:
            self.goal = "floor"
            self.pending = "sleep_after_floor"
            self._go("seekfloor")

    def _after_land(self):
        if self.platform is None:
            return
        if self.goal == "floor" and self.platform.kind != "floor":
            self._go("seekfloor")
            return
        if self.pending == "sleep_after_floor" and self.platform.kind == "floor":
            self.pending = None
            self.goal = None
            self.last_sleep = self.age
            self._go("sleep", dur=self._rand(40, 110))
            return
        if self.pending == "swat":
            self.pending = None
            self._go("swat_state", dur=0.55)
            self.spawn_sparks(4)
            return
        if self.pending == "chase_on":
            self.pending = None
            self._go("chase", dur=self.chase_left)
            return
        if self.pending == "dropped":
            self.pending = None
            if self.rng.random() < 0.5:
                self.spawn_exclaim()
            self._go("sit", dur=self._rand(2, 4))
            return
        if self.pending == "wake":
            self.pending = None
        if self.queued:
            self._choose_next()
            return
        self._go(self.rng.choice(["idle", "idle", "sit"]), dur=self._rand(2.5, 6))

    # ------------------------------------------------------------------ jumping
    def _ballistic(self, tx, ty, extra):
        g = GRAVITY * self.s
        dy_up = self.y - ty
        apex = max(dy_up, 0.0) + max(extra, 40 * self.s)
        vy = -math.sqrt(2 * g * apex)
        t1 = -vy / g
        t2 = math.sqrt(max(2 * (apex - dy_up) / g, 1e-6))
        vx = (tx - self.x) / (t1 + t2)
        lim = MAX_AIR_SPEED * self.s
        return max(-lim, min(lim, vx)), vy

    def _jump_to(self, tx, ty, extra=60.0, pending=None):
        s = self.s
        self.launch = (tx, ty, extra * s)
        self.facing = 1 if tx >= self.x else -1
        if pending:
            self.pending = pending
        self._go("prep", dur=0.17)

    def _hop_candidates(self, prefer_x=None, max_dx=380):
        s, out = self.s, []
        for p in self.platforms:
            if self.platform is not None and p.key == self.platform.key:
                continue
            if p.kind != "floor" and not self.perch:
                continue
            dy = self.y - p.y
            if dy > MAX_HOP_UP * s or dy < -MAX_HOP_DOWN * s or abs(dy) < 20 * s:
                continue
            ref = self.x if prefer_x is None else prefer_x
            tx = min(max(ref, p.x0 + 30 * s), p.x1 - 30 * s)
            if abs(tx - self.x) > max_dx * s:
                continue
            out.append((p, tx))
        return out

    def _start_hop(self):
        s = self.s
        cands = self._hop_candidates()
        if cands and self.rng.random() < 0.85:
            weights = [1.0 if p.y < self.y else 3.0 for p, _ in cands]
            p, tx = self.rng.choices(cands, weights=weights)[0]
            self.ignore_key, self.ignore_until = None, -1.0
            self._jump_to(tx, p.y)
        else:  # playful hop on the spot
            p = self.platform
            tx = self.x + self._rand(-130, 130) * s
            tx = min(max(tx, p.x0 + 20 * s), p.x1 - 20 * s)
            self._jump_to(tx, self.y, extra=70.0)

    # ------------------------------------------------------------------ chasing the cursor
    def _maybe_start_chase(self, dt):
        if self.platform is None or self.state not in self.CALM:
            return
        if self.follow:                                   # "always follow my cursor" mode
            self._begin_chase(forced=True, dur=12.0)
        elif self.auto_chase and self.cursor_active and self.chase_cd <= 0 and self.rng.random() < 0.10 * dt:
            self._begin_chase(forced=False, dur=self._rand(6, 12))

    def _begin_chase(self, forced, dur):
        if self.platform is None:
            self.queued = "come" if forced else None
            return
        self.chase_left = dur
        self.spawn_exclaim()
        self._go("chase", dur=dur)

    def _end_chase(self, cooldown=None):
        # after a chase the cat loses interest for a good while, so it never feels needy
        self.chase_cd = cooldown if cooldown is not None else self._rand(45, 90)
        self.running = False
        self._go(self.rng.choice(["idle", "sit"]), dur=self._rand(2.5, 5))

    # ------------------------------------------------------------------ reactions
    def _startle(self, wake=False, run_away=False):
        self.spawn_exclaim()
        self.pending = "wake" if wake else ("flee" if run_away else None)
        self.vx = 0
        self._go("startle", dur=0.45)

    # ------------------------------------------------------------------ states
    def _s_idle(self, dt):
        if not self._grounded():
            return
        self.anim.play(self.state)
        self.vx = 0.0
        self._glance(dt)
        if self.t >= (self.dur or 4.0):
            self._choose_next()

    _s_sit = _s_idle

    def _s_walk(self, dt):
        if not self._grounded():
            return
        self.anim.play("run" if self.running else "walk")
        dx = self.tx - self.x
        if abs(dx) < 3 or self.t > (self.dur or 25):
            self._finish_move(False)
            return
        self.facing = 1 if dx > 0 else -1
        step = min(self.speed * dt, abs(dx))
        self.vx = self.facing * self.speed
        if not self._advance(self.facing * step):
            self._finish_move(True)

    def _finish_move(self, hit_edge):
        self.vx = 0.0
        was_running = self.running
        self.running = False
        p = self.platform
        if hit_edge and p.kind != "floor" and self.rng.random() < 0.5:
            self._step_off(self.facing)
            return
        if hit_edge and was_running and self.rng.random() < 0.5:
            self.facing = -self.facing
        r = self.rng.random()
        if r < 0.25:
            self._begin_walk(False)
        else:
            self._go(self.rng.choice(["idle", "sit"]), dur=self._rand(2.5, 6))

    def _step_off(self, direction, drop=False):
        s = self.s
        self.ignore_key = self.platform.key
        self.ignore_until = self.age + (1.4 if drop else 0.5)
        self.platform = None
        self.facing = direction
        self.vx = direction * WALK_SPEED * 1.4 * s
        self.vy = -140 * s
        self.running = False
        self._go("air")

    def _s_seekfloor(self, dt):
        if not self._grounded():
            return
        p = self.platform
        if p.kind == "floor":
            self.goal = None
            if self.pending == "sleep_after_floor":
                self.pending = None
                self.last_sleep = self.age
                self._go("sleep", dur=self._rand(40, 110))
            else:
                self._go("idle", dur=self._rand(2, 4))
            return
        self.anim.play("run")
        l, _, r, _ = self.bounds
        left, right = max(p.x0, l) + 16, min(p.x1, r) - 16
        tx = left if abs(self.x - left) < abs(right - self.x) else right
        direction = 1 if tx > self.x else -1
        self.facing = direction
        reached = abs(tx - self.x) < 4
        if not reached:
            reached = not self._advance(direction * min(RUN_SPEED * 0.8 * self.s * dt, abs(tx - self.x)))
        if reached or self.t > 25:                     # at the edge (or stuck): hop down
            self._step_off(direction, drop=True)

    def _s_sleep(self, dt):
        if not self._grounded():
            return
        self.anim.play("sleep")
        self.vx = 0.0
        self._particle_t -= dt
        if self._particle_t <= 0:
            self._particle_t = self._rand(1.3, 2.0)
            self.spawn_z()
        if self.t > (self.dur or 60) or (self.energy >= 0.98 and self.t > 20):
            self.energy = max(self.energy, 0.6)
            self._go("stretch")

    def _s_stretch(self, dt):
        if not self._grounded():
            return
        self.anim.play("stretch", restart=(self.t < dt * 1.5))
        if self.anim.done:
            self._go("idle", dur=self._rand(2, 4))

    def _s_play(self, dt):
        if not self._grounded():
            return
        self.anim.play("play")
        if self.t > (self.dur or 5):
            self._go(self.rng.choice(["idle", "sit"]), dur=self._rand(2, 5))

    def _s_swat_state(self, dt):
        if not self._grounded():
            return
        self.anim.play("swat", restart=(self.t < dt * 1.5))
        if self.t > (self.dur or 0.5):
            self._end_chase()

    def _s_pet(self, dt):
        if not self._grounded():
            return
        self.anim.hold("sit", 3)
        self._particle_t -= dt
        if self._particle_t <= 0 and self.t < (self.dur or 2) - 0.3:
            self._particle_t = 0.4
            self.spawn_hearts(1)
        if self.t > (self.dur or 2):
            r = self.rng.random()
            if r < 0.2:
                self._start_hop()
            elif r < 0.4:
                self._go("stretch")
            else:
                self._go("sit", dur=self._rand(2, 4))

    def _s_startle(self, dt):
        if not self._grounded():
            return
        self.anim.hold("idle", 4)
        if self.t > (self.dur or 0.4):
            pend, self.pending = self.pending, None
            if pend == "wake":
                self.energy = max(self.energy, 0.5)
                self.last_sleep = self.age
                self._go("stretch")
            elif pend == "flee":
                l, _, r, _ = self.bounds
                far = r - 60 if self.x < (l + r) / 2 else l + 60
                p = self.platform
                self.tx = min(max(far, p.x0 + 30), p.x1 - 30)
                self.running = True
                self.speed = RUN_SPEED * 1.15 * self.s
                self._go("walk", dur=12.0)
                self.spawn_dash()
            else:
                self._go("idle", dur=2)

    def _s_prep(self, dt):
        if not self._grounded():
            return
        self.anim.hold("jump", 0)
        self.vx = 0.0
        if self.t >= (self.dur or 0.17):
            tx, ty, extra = self.launch
            self.vx, self.vy = self._ballistic(tx, ty, extra)
            self.platform = None
            self._go("air")

    def _s_air(self, dt):
        s = self.s
        self.vy += GRAVITY * s * dt
        nx, ny = self.x + self.vx * dt, self.y + self.vy * dt
        l, t, r, b = self.bounds
        if nx < l + 12 or nx > r - 12:
            nx = min(max(nx, l + 12), r - 12)
            self.vx = 0.0
        if self.vy > 0:
            best = None
            for p in self.platforms:
                if p.key == self.ignore_key and self.age < self.ignore_until:
                    continue
                if p.x0 - 6 <= nx <= p.x1 + 6 and self.y <= p.y + 1.0 and ny >= p.y:
                    if best is None or p.y < best.y:
                        best = p
            if best is not None:
                impact = self.vy
                self.x, self.y = nx, best.y
                self.platform = best
                self.vx = self.vy = 0.0
                self._go("land", dur=0.13 + min(impact / (4000 * s), 0.12))
                return
        self.x, self.y = nx, ny
        # phase of the jump decides the sprite
        if self.vy < -140 * s:
            idx = 1
        elif self.vy < 170 * s:
            idx = 2
        else:
            idx = 3
        self.anim.hold("jump", idx)
        if self.y > b + 500:                          # fell through the world: come back in from above
            self.spawn()

    def _s_land(self, dt):
        if not self._grounded():
            return
        self.anim.hold("jump", 4)
        if self.t >= (self.dur or 0.15):
            self._after_land()

    def _s_drag(self, dt):
        self.anim.hold("jump", 3)
        target = max(-22.0, min(22.0, self._drag_v[0] * 0.025))
        self.tilt += (target - self.tilt) * min(1.0, dt * 10)
        self._drag_v = (self._drag_v[0] * 0.9, self._drag_v[1] * 0.9)

    def _s_chase(self, dt):
        if not self._grounded():
            return
        s = self.s
        cx, cy = self.cursor
        dx, up = cx - self.x, self.y - cy
        self.facing = 1 if dx >= 0 else -1
        if not self.follow and self.t > (self.dur or 10):
            self._end_chase()
            return
        near = abs(dx) < 70 * s
        if near:
            self.vx = 0.0
            if self.follow:                    # companion mode: sit next to the cursor
                self.anim.play("sit")
                return
            elif 40 * s < up < MAX_HOP_UP * s * 1.1 or abs(up) <= 40 * s:
                # POUNCE at the cursor
                self.chase_left = 0.0
                self._jump_to(cx, max(cy, self.y - MAX_HOP_UP * s), extra=50.0, pending="swat")
                return
            elif up >= MAX_HOP_UP * s * 1.1:
                # cursor is high up: try to climb onto a ledge below it
                cands = [(p, tx) for p, tx in self._hop_candidates(prefer_x=cx, max_dx=420) if p.y < self.y]
                if cands:
                    cands.sort(key=lambda c: abs(c[0].y - cy))
                    p, tx = cands[0]
                    self.chase_left = max(2.0, (self.dur or 8) - self.t)
                    self._jump_to(tx, p.y, pending="chase_on")
                    return
                self.anim.play("sit")
                return
            else:                      # cursor below us: look down, wait
                self.anim.play("sit")
                return
        far = abs(dx) > 220 * s
        self.running = far
        self.anim.play("run" if far else "walk")
        speed = (RUN_SPEED if far else WALK_SPEED * 1.6) * s
        self.vx = self.facing * speed
        if not self._advance(self.facing * min(speed * dt, abs(dx))):
            if self.platform.kind != "floor" and cy > self.y + 40 * s:
                self._step_off(self.facing)
            else:
                self.anim.play("sit")
                self.vx = 0.0

    # ------------------------------------------------------------------ particles
    def _add(self, kind, x, y, vx, vy, life, size=1.0):
        if len(self.particles) < 60:
            self.particles.append({"kind": kind, "x": x, "y": y, "vx": vx, "vy": vy,
                                   "age": 0.0, "life": life, "size": size})

    def spawn_hearts(self, n):
        s = self.s
        for _ in range(n):
            self._add("heart", self._rand(-35, 35) * s, -110 * s + self._rand(-10, 10),
                      self._rand(-14, 14), self._rand(-42, -26), self._rand(1.2, 1.8), self._rand(0.8, 1.2))

    def spawn_z(self):
        s = self.s
        self._add("z", 45 * s * self.facing, -48 * s, 14, -22, 2.6, 1.0)

    def spawn_sparks(self, n):
        s = self.s
        for _ in range(n):
            a = self._rand(0, math.tau)
            self._add("spark", math.cos(a) * 30 * s, -70 * s + math.sin(a) * 30 * s,
                      math.cos(a) * 30, math.sin(a) * 30, self._rand(0.4, 0.8), self._rand(0.7, 1.1))

    def spawn_exclaim(self):
        self._add("excl", 0.0, -128 * self.s, 0.0, -10, 0.9, 1.0)

    def spawn_dash(self):
        s = self.s
        for i in range(3):
            self._add("dust", -self.facing * (30 + 14 * i) * s, -6 * s, -self.facing * 40, -8, 0.5, 0.9)

    def _tick_particles(self, dt):
        alive = []
        for p in self.particles:
            p["age"] += dt
            if p["age"] < p["life"]:
                p["x"] += p["vx"] * dt
                p["y"] += p["vy"] * dt
                alive.append(p)
        self.particles = alive
