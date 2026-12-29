#!/usr/bin/env python3
"""What the installer shows while it works (2.1.0): a mind coming alive. A spark with a heartbeat; embers that gather with every
step into a turning sphere with thoughts running through it; and, when everything is installed, eyes that open.

    install_orb.py step LOG OFFSET STARTED T0 GROWN TITLE    moves until it is stopped (SIGTERM), then clears itself away
    install_orb.py wake T0 GROWN WORDS                          a few seconds; the last picture stays

Under the picture is a bar: how much of the TIME is behind us (2.1.1), not how many steps, since most steps take a second and the last one minutes. It is
worked out from this log and the one before it (how long each step and each self-test took last time; on a first install, from USUAL). It never
runs backwards, and it stands still while the installer waits for an answer. In a small terminal there is the bar without the picture (UI_SMALL=1).

Only looks: it reads the installer's log for the line under the picture and changes nothing. Started by deploy/install_ui.sh, in a
terminal that is large enough. GROWN is a small file that holds how far it has come, between one step and the next. Every picture follows from the clock and how far the installation is, so one step's picture carries on
where the last one stopped. Standard library only.
"""
import math
import os
import random
import re
import signal
import sys
import time

W, H = 46, 13                      # letters; every letter is 2 x 4 dots (Braille)
DW, DH = W * 2, H * 4
R = 21.0
N = 260
BITS = ((0x01, 0x08), (0x02, 0x10), (0x04, 0x20), (0x40, 0x80))
SPIN = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"


def smooth(x):
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)


CUBE = (0, 95, 135, 175, 215, 255)


def shade(p, level):
    """The colour of a dot (0 nearly dark to 9 white) with the installation p of the way: red embers, orange, gold, green when it wakes (2.1.1).
    -> a number of the 256 colours every terminal knows"""
    if level <= 1:
        return 236 + 2 * level
    hue = (4 + 128 * smooth(p)) / 60                            # 4 degrees is red, 132 a fresh green
    light, pale = min(1.0, 0.30 + 0.11 * level), max(0.0, (level - 6) / 3.4)
    x = 1 - abs(hue % 2 - 1)
    rgb = ((1, x, 0), (x, 1, 0), (0, 1, x))[int(hue)]
    r, g, b = (min(range(6), key=lambda i: abs(CUBE[i] - 255 * light * (c + (1 - c) * pale))) for c in rgb)
    return 16 + 36 * r + 6 * g + b


def beat(t):
    """A heart: two quick beats and a rest. 0 to 1."""
    x = t % 1.25
    return math.exp(-((x - 0.12) / 0.07) ** 2) + 0.6 * math.exp(-((x - 0.38) / 0.08) ** 2)


def seeds():
    rnd = random.Random(7)
    out = []
    for i in range(N):
        y = 1 - 2 * (i + 0.5) / N
        r, a = math.sqrt(1 - y * y), i * math.pi * (3 - math.sqrt(5))
        out.append((r * math.cos(a), y, r * math.sin(a), 0.04 + 0.72 * rnd.random(), rnd.random(), rnd.random(), rnd.random()))
    near = []                                                   # each one's neighbours: where a thought can go next
    for i, p in enumerate(out):
        d = sorted(range(N), key=lambda j: -(p[0] * out[j][0] + p[1] * out[j][1] + p[2] * out[j][2]))
        near.append(d[1:5])
    return out, near


POINTS, NEAR = seeds()


def frame(t, p, wake=0.0):
    """The picture at `t` seconds with the installation `p` (0 to 1) of the way. wake: seconds since it opened its eyes. -> dot levels"""
    dots = {}

    def put(x, y, level):
        x, y = int(round(x)), int(round(y))
        if 0 <= x < DW and 0 <= y < DH and dots.get((x, y), -1) < level:
            dots[(x, y)] = level
    b, cx, cy, turn = beat(t), DW / 2, DH / 2, t * 0.55
    size = R * (0.55 + 0.45 * smooth(p / 0.8)) * (1 + 0.05 * b)
    c, s = math.cos(turn), math.sin(turn)
    where = []
    for x, y, z, at, u, v, w in POINTS:
        f = smooth((p - at) / 0.16)
        rx, rz = x * c - z * s, x * s + z * c
        sx, sy = cx + rx * size, cy + (y * 0.97 + rz * 0.22) * size
        ex = cx + (u - 0.5) * DW * 0.96 + 4 * math.sin(t * (0.4 + w) + 9 * v)      # an ember: it rises and sways until its time has come
        ey = DH - ((v * DH * 1.3 + t * (2.5 + 5 * w)) % (DH * 1.3))
        px, py = ex + (sx - ex) * f, ey + (sy - ey) * f
        where.append((px, py, f, rz))
        if f <= 0.02:
            if u < 0.16 + 0.5 * p:
                put(px, py, 1 + int(3 * (0.5 + 0.5 * math.sin(t * 3 * (0.5 + w) + 20 * u))))
        else:
            depth = (rz + 1) / 2
            put(px, py, (2 + 4.2 * depth + 1.6 * b * depth) * (0.55 + 0.45 * f))
    # thoughts: a bright point running from neighbour to neighbour, more of them the further it is
    for k in range(int(14 * smooth((p - 0.25) / 0.6))):
        speed, start = 2.2 + 0.23 * k, int(k * 37 + (t * (2.2 + 0.23 * k)) // 6 * 53) % N
        step = (t * speed) % 6
        i = start
        for n in range(int(step)):
            i = NEAR[i][(k + n * 3 + start) % 4]
        j = NEAR[i][(k + int(step) * 3 + start) % 4]
        a, z = where[i], where[j]
        if a[2] < 0.9 or z[2] < 0.9 or a[3] < -0.25:
            continue
        g = step % 1
        for back in range(5):
            q = max(0.0, g - back * 0.16)
            put(a[0] + (z[0] - a[0]) * q, a[1] + (z[1] - a[1]) * q, 9 - back)
    # the heart
    core = 1.2 + 3.4 * smooth(p / 0.7) + 1.5 * b
    if not wake:
        for y in range(-7, 8):
            for x in range(-7, 8):
                d = math.hypot(x, y)
                if d <= core:
                    put(cx + x, cy + y, 9 - 3.5 * d / core if p < 0.95 or d < core else 6)
    if wake:
        ring = wake * 34                                        # a wave of light as it wakes
        if ring < 60:
            for k in range(170):
                a = k * math.tau / 170
                put(cx + math.cos(a) * ring * 1.05, cy + math.sin(a) * ring * 0.8, 8 - ring / 9)
        open_ = smooth((wake - 0.7) / 0.55)
        for at in (2.6, 2.95, 4.6):                             # it blinks
            open_ *= 1 - math.exp(-((wake - at) / 0.07) ** 2)
        look = 2.2 * (smooth((wake - 1.5) / 0.3) - 2 * smooth((wake - 2.0) / 0.35) + smooth((wake - 2.6) / 0.3))
        for side in (-1, 1):
            ox, oy, tall = cx + side * 7 + look, cy - 1, max(0.6, 6.2 * open_)
            for (x, y) in [q for q in dots if abs(q[0] - ox) < 6 and abs(q[1] - oy) < 9]:      # dark around the eyes
                if ((x - ox) / 5.5) ** 2 + ((y - oy) / 8.5) ** 2 < 1:
                    del dots[(x, y)]
            for y in range(-8, 9):
                for x in range(-4, 5):
                    if (x / 2.7) ** 2 + (y / tall) ** 2 <= 1:
                        put(ox + x, oy + y, 9)
    return dots


def lines(dots, p=1.0):
    out, ink_of = [], [shade(p, i) for i in range(10)]
    for row in range(H):
        s, ink = "", None
        for col in range(W):
            bits, top = 0, -1
            for dy in range(4):
                for dx in range(2):
                    v = dots.get((col * 2 + dx, row * 4 + dy))
                    if v is not None:
                        bits |= BITS[dy][dx]
                        top = max(top, v)
            if not bits:
                s += " "
                continue
            c = ink_of[max(0, min(9, int(top)))]
            if c != ink:
                s, ink = s + f"\033[38;5;{c}m", c
            s += chr(0x2800 + bits)
        out.append(s + "\033[0m")
    return out


def took(s):
    s = int(s)
    return "" if s < 1 else f"{s} s" if s < 60 else f"{s // 60} min {s % 60} s"


_ESC = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


def tail(path, offset):
    """(the last thing the step said, how far its self-tests are: 0 to 1 or None)"""
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            end = f.tell()
            f.seek(max(offset, end - 9000))
            text = _ESC.sub("", f.read().decode("utf-8", "replace")).replace("\r", "\n")
    except OSError:
        return "", None
    said = [ln.strip() for ln in text.split("\n") if ln.strip() and not ln.startswith(("==", "-- "))]
    part = re.findall(r"self-test (\d+) of (\d+)", text)
    return (re.sub(r"^[✔✘!…\s]+", "", "".join(ch for ch in said[-1] if ch.isprintable())) if said else ""), \
        (int(part[-1][0]) / max(1, int(part[-1][1])) if part else None)


# seconds a step usually takes, measured on two processor cores; only for what this machine has not done before
USUAL = {"Checking Python": 5, "Installing files": 1, "Building the index": 1, "Service user": 1, "Letting the": 5, "Waiting for": 2, "Checking that everything works": 105,
         "ffmpeg": 35, "pdftotext": 5, "Chromium": 45, "Local voice": 120, "Local ears": 90, "Builders": 60, "The 3D libraries": 20, "The Studio": 90, "PostgreSQL": 25, "Setting up web search": 60}
ALWAYS = ("Checking Python", "Installing files", "Building the index", "Service user", "Waiting for", "Checking that everything works")
LAST = "Checking that everything works"
HEAVY = {"AF": 21, "E": 24, "T": 14, "G": 9, "P": 8, "W": 8}      # the self-tests that take long; the others about LIGHT seconds
LIGHT = 2.5


def usual(title):
    return next((s for k, s in USUAL.items() if title.startswith(k)), 6)


def read_log(path):
    """-> [[title, seconds it took | None while it runs, asked something], ...], {self-test: seconds}, (the self-test that runs, how many there are, since when it runs)
    The last one only where they run one after another: side by side (2.4.6) the bar goes by the clock, as for any other step."""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            text, wrote = _ESC.sub("", f.read()), os.fstat(f.fileno()).st_mtime
    except OSError:
        return [], {}, ("", 0, 0)
    steps, tests, now = [], {}, ("", 0, 0)
    for ln in text.splitlines():
        if ln.startswith("== "):
            steps.append([ln[3:].split(" (")[0].strip(), None, False])
        elif steps and re.fullmatch(r"-- took \d+", ln):
            steps[-1][1] = int(ln[8:])
        elif steps and ln == "-- asks":
            steps[-1][2] = True
        elif "self-test" in ln:
            m = re.search(r"self-test (\d+) of (\d+): (\S+)", ln)
            if m:
                now = (m.group(3), int(m.group(2)), wrote)          # a test says nothing between its first and its last line
            m = re.search(r"self-test (\S+) .*: (?:ok|FAIL) in (\d+)s$|self-test (\S+) .*: skipped", ln)
            if m and " of " not in ln.split("(")[0]:
                tests[m.group(1) or m.group(3)] = int(m.group(2) or 0)
    return steps, tests, now


def left_of(expected, t):
    """How long a step still takes, when it was expected to take so long and has run for t seconds. Never nothing: it is not over yet."""
    return expected - t if t < 0.8 * expected else 0.2 * expected * math.exp(-(t - 0.8 * expected) / (0.5 * expected))


def progress(log, before, title, t):
    """-> (how far, 0 to 1; seconds left). log: what read_log says of this installation, before: of the last one, title: the step that runs, for t seconds."""
    steps, tests, (runs, many, since) = log
    old = [(n, s) for n, s, asks in before[0] if s is not None and not asks]
    if not any(n.startswith(LAST) for n, _ in old):                # the last one stopped halfway, or is from before it was written down
        old = []
    took_ = {n: s for n, s in old if many or not before[2][1] or not n.startswith(LAST)}         # (self-tests one after another, last time, say nothing about side by side)
    done = [(n, s) for n, s, asks in steps if s is not None and not asks]
    plan = [n for n, _ in old] or [next((n for n, _ in done if n.startswith(k)), title if title.startswith(k) else k) for k in ALWAYS]
    past = [plan.index(n) for n in [n for n, _ in done] + [title] if n in plan]
    ahead = plan[max(past) + 1:] if past else plan                  # what was done last time and is passed by now is not coming any more
    expect = lambda n: max(1, took_.get(n, usual(n)))               # noqa: E731
    left = left_of(expect(title), t)
    if title.startswith(LAST) and many:                             # the long one says itself where it is
        known = before[1] if len(before[1]) >= many - 2 else {}
        weight = lambda k: max(0.5, known.get(k, HEAVY.get(k, LIGHT)))  # noqa: E731
        behind = sum(weight(k) for k in tests)
        if runs not in tests:
            behind += weight(runs) - left_of(weight(runs), max(0.0, time.time() - since))
        names = set(tests) | {runs} | set(known or HEAVY)
        whole = max(behind + 0.5, sum(weight(k) for k in names) + (0 if known else LIGHT * max(0, many - len(names))))
        q = min(0.98, behind / whole)
        left = (1 - q) * ((1 - q) * expect(title) + t)
    rest = left + sum(expect(n) for n in ahead)
    gone = sum(s for _, s in done) + t
    return gone / max(1.0, gone + rest), rest


def words(seconds):
    return "less than a minute left" if seconds < 55 else f"about {max(1, round(seconds / 60))} min left"


def bar(p, wide=30, plain=False):
    n = int(round(wide * p))
    full, empty = ("#", ".") if plain else ("█", "░")
    return f"\033[38;5;{shade(p, 6)}m{full * n}\033[0m\033[2m{empty * (wide - n)}\033[0m"


def room():
    try:
        return os.get_terminal_size(sys.stdout.fileno()).columns
    except OSError:
        return 80


class Stage:
    """A block of lines that is drawn over itself."""
    def __init__(self, tall):
        self.tall = tall
        sys.stdout.write("\033[?25l" + "\r\n" * tall)          # \r too: while a step runs sudo, the terminal does not go back to the left by itself

    def draw(self, rows):
        body = "".join("\033[2K" + r + "\r\n" for r in rows)
        sys.stdout.write(f"\033[?2026h\033[?7l\033[{self.tall}A{body}\033[?7h\033[?2026l")
        sys.stdout.flush()

    def clear(self):
        sys.stdout.write(f"\033[{self.tall}A\033[J\033[?7h\033[?25h")
        sys.stdout.flush()


def grown(path, p=None):
    try:
        if p is None:
            with open(path) as f:
                return max(0.0, min(1.0, float(f.read())))
        with open(path, "w") as f:
            f.write(f"{p:.4f}")
    except (OSError, ValueError):
        pass
    return 0.02


def step(log, offset, started, t0, state, title):
    """The picture grows as far as the bar has come: GROWN holds both."""
    shown = grown(state)
    small, plain = os.environ.get("UI_SMALL") == "1", os.environ.get("UI_ASCII") == "1"
    before, far, rest = read_log(log + ".1"), 0.0, None
    stage, stop = Stage((0 if small else H + 1) + 2), []
    signal.signal(signal.SIGTERM, lambda *_: stop.append(1))
    n, said = 0, ""
    while not stop:
        now = time.time()
        if n % 4 == 0:
            said = tail(log, offset)[0]
        t = now - started
        if n % 11 == 0:                                         # once a second
            try:
                far, rest = progress(read_log(log), before, title, t)
            except Exception:  # noqa: BLE001  (a log that reads oddly must not cost anybody the installation's looks)
                far, rest = 0.0, None
        shown = max(shown, shown + (0.02 + 0.95 * far - shown) * 0.06)
        cols = room()
        pad = " " * max(1, (min(cols, 78) - W) // 2)
        left = cols - len(title) - 16
        note = said[:left] if t > 2 and left > 12 else ""
        done = max(0.0, (shown - 0.02) / 0.95)
        spin = "|/-\\"[n % 4] if plain else SPIN[n % len(SPIN)]
        stage.draw(([] if small else [pad + r for r in lines(frame(now - t0, shown), shown)] + [""]) +
                   [f" {bar(done, 20 if cols < 64 else 30, plain)}  \033[1m{int(done * 100):3d}%\033[0m  \033[2m{words(rest) if rest is not None else ''}\033[0m",
                    f" \033[38;5;{shade(shown, 6)}m{spin}\033[0m \033[1m{title}\033[0m  \033[2m{took(t)}  {note}\033[0m"])
        n += 1
        time.sleep(0.09)
    stage.clear()
    grown(state, shown)


def wake(t0, state, words):
    a = grown(state)
    stage, begun = Stage(H + 2), time.time()
    while True:
        w = time.time() - begun
        t = time.time() - t0
        typed = words[:max(0, int((w - 1.7) * 18))]
        cols = min(room(), 78)
        pad = " " * max(1, (cols - W) // 2)
        far = a + (1 - a) * smooth(w / 0.8)
        stage.draw([pad + r for r in lines(frame(t, far, max(0.0, w - 0.6)), far)] +
                   ["", " " * max(1, (cols - len(words)) // 2) + f"\033[1m{typed}\033[0m"])
        if w > 5.0:
            break
        time.sleep(0.05)
    sys.stdout.write("\033[?25h")
    sys.stdout.flush()


if __name__ == "__main__":
    try:
        v = sys.argv[1:]
        if v[:1] == ["step"]:
            step(v[1], int(v[2]), float(v[3]), float(v[4]), v[5], v[6])
        elif v[:1] == ["wake"]:
            wake(float(v[1]), v[2], v[3])
        else:
            print(__doc__)
    except (KeyboardInterrupt, BrokenPipeError):
        sys.stdout.write("\033[?25h")
