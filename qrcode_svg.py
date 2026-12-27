#!/usr/bin/env python3
"""A QR code as an SVG picture (1.27.0), for signing a phone in from the Settings page. Standard library only.

    svg("hearth://pair?...") -> '<svg ...>'        matrix(text) -> [[bool, ...], ...]

Byte mode, error correction level M, versions 1 to 20 (up to 666 bytes): plenty for an address and a one-time code.
Made here so that nothing about a sign-in ever goes to a QR website.
"""

MAX_VERSION = 20
# level M, index = version: error correction bytes per block, and how many blocks
_ECC = [0, 10, 16, 26, 18, 24, 16, 18, 22, 22, 26, 30, 22, 22, 24, 24, 28, 28, 26, 26, 26]
_BLOCKS = [0, 1, 1, 1, 2, 2, 4, 4, 4, 5, 5, 5, 8, 9, 9, 10, 10, 11, 13, 14, 16]
_LEVEL_M = 0                                       # the two format bits for level M


# ---------------------------------------------------------------------------------------------- Reed-Solomon
def _mul(x, y):
    """Multiply in GF(256) with the QR polynomial 0x11D."""
    z = 0
    for i in range(7, -1, -1):
        z = (z << 1) ^ ((z >> 7) * 0x11D)
        z ^= ((y >> i) & 1) * x
    return z


def _divisor(degree):
    out = [0] * (degree - 1) + [1]
    root = 1
    for _ in range(degree):
        for j in range(degree):
            out[j] = _mul(out[j], root)
            if j + 1 < degree:
                out[j] ^= out[j + 1]
        root = _mul(root, 2)
    return out


def _remainder(data, divisor):
    out = [0] * len(divisor)
    for b in data:
        factor = b ^ out.pop(0)
        out.append(0)
        for i, c in enumerate(divisor):
            out[i] ^= _mul(c, factor)
    return out


# ---------------------------------------------------------------------------------------------- sizes
def _raw_modules(ver):
    """Modules left for data and error correction once the fixed patterns are drawn."""
    n = (16 * ver + 128) * ver + 64
    if ver >= 2:
        k = ver // 7 + 2
        n -= (25 * k - 10) * k - 55
        if ver >= 7:
            n -= 36
    return n


def _data_bytes(ver):
    return _raw_modules(ver) // 8 - _ECC[ver] * _BLOCKS[ver]


def _alignment(ver):
    if ver == 1:
        return []
    k = ver // 7 + 2
    step = (ver * 4 + k * 2 + 1) // (k * 2 - 2) * 2
    out = [ver * 4 + 10 - i * step for i in range(k - 1)]
    return [6] + out[::-1]


# ---------------------------------------------------------------------------------------------- the code words
def _codewords(data):
    for ver in range(1, MAX_VERSION + 1):
        count_bits = 8 if ver < 10 else 16
        if 4 + count_bits + 8 * len(data) <= 8 * _data_bytes(ver):
            break
    else:
        raise ValueError("too long for one QR code")
    bits = [0, 1, 0, 0] + [(len(data) >> i) & 1 for i in range(count_bits - 1, -1, -1)]
    for b in data:
        bits += [(b >> i) & 1 for i in range(7, -1, -1)]
    room = 8 * _data_bytes(ver)
    bits += [0] * min(4, room - len(bits))
    bits += [0] * (-len(bits) % 8)
    words = [int("".join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits), 8)]
    pad = (0xEC, 0x11)
    for i in range(_data_bytes(ver) - len(words)):
        words.append(pad[i % 2])
    return ver, words


def _interleave(ver, words):
    blocks_n, ecc_n = _BLOCKS[ver], _ECC[ver]
    raw = _raw_modules(ver) // 8
    short_n = blocks_n - raw % blocks_n
    short_len = raw // blocks_n
    div, blocks, k = _divisor(ecc_n), [], 0
    for i in range(blocks_n):
        part = words[k:k + short_len - ecc_n + (0 if i < short_n else 1)]
        k += len(part)
        ecc = _remainder(part, div)
        blocks.append((part, ecc))
    out = []
    for i in range(max(len(p) for p, _ in blocks)):
        out += [p[i] for p, _ in blocks if i < len(p)]
    for i in range(ecc_n):
        out += [e[i] for _, e in blocks]
    return out


# ---------------------------------------------------------------------------------------------- drawing
_MASKS = (lambda x, y: (x + y) % 2 == 0, lambda x, y: y % 2 == 0, lambda x, y: x % 3 == 0, lambda x, y: (x + y) % 3 == 0,
          lambda x, y: (x // 3 + y // 2) % 2 == 0, lambda x, y: x * y % 2 + x * y % 3 == 0,
          lambda x, y: (x * y % 2 + x * y % 3) % 2 == 0, lambda x, y: ((x + y) % 2 + x * y % 3) % 2 == 0)


class _Drawing:
    def __init__(self, ver):
        self.ver, self.size = ver, ver * 4 + 17
        self.m = [[False] * self.size for _ in range(self.size)]
        self.fixed = [[False] * self.size for _ in range(self.size)]

    def put(self, x, y, dark):
        self.m[y][x] = bool(dark)
        self.fixed[y][x] = True

    def patterns(self):
        n = self.size
        for i in range(n):
            self.put(6, i, i % 2 == 0)
            self.put(i, 6, i % 2 == 0)
        for cx, cy in ((3, 3), (n - 4, 3), (3, n - 4)):
            for dy in range(-4, 5):
                for dx in range(-4, 5):
                    x, y = cx + dx, cy + dy
                    if 0 <= x < n and 0 <= y < n:
                        self.put(x, y, max(abs(dx), abs(dy)) not in (2, 4))
        at = _alignment(self.ver)
        last = len(at) - 1
        for i, cx in enumerate(at):
            for j, cy in enumerate(at):
                if (i, j) in ((0, 0), (0, last), (last, 0)):
                    continue
                for dy in range(-2, 3):
                    for dx in range(-2, 3):
                        self.put(cx + dx, cy + dy, max(abs(dx), abs(dy)) != 1)
        self.format_bits(0)
        if self.ver >= 7:
            rem = self.ver
            for _ in range(12):
                rem = (rem << 1) ^ ((rem >> 11) * 0x1F25)
            bits = self.ver << 12 | rem
            for i in range(18):
                a, b = n - 11 + i % 3, i // 3
                self.put(a, b, (bits >> i) & 1)
                self.put(b, a, (bits >> i) & 1)

    def format_bits(self, mask):
        n, data = self.size, _LEVEL_M << 3 | mask
        rem = data
        for _ in range(10):
            rem = (rem << 1) ^ ((rem >> 9) * 0x537)
        bits = (data << 10 | rem) ^ 0x5412

        def bit(i):
            return (bits >> i) & 1
        for i in range(6):
            self.put(8, i, bit(i))
        self.put(8, 7, bit(6))
        self.put(8, 8, bit(7))
        self.put(7, 8, bit(8))
        for i in range(9, 15):
            self.put(14 - i, 8, bit(i))
        for i in range(8):
            self.put(n - 1 - i, 8, bit(i))
        for i in range(8, 15):
            self.put(8, n - 15 + i, bit(i))
        self.put(8, n - 8, True)

    def data(self, words):
        i, n = 0, self.size
        for right in range(n - 1, 0, -2):
            if right <= 6:
                right -= 1
            for vert in range(n):
                for j in range(2):
                    x = right - j
                    y = n - 1 - vert if (right + 1) & 2 == 0 else vert
                    if not self.fixed[y][x] and i < len(words) * 8:
                        self.m[y][x] = bool((words[i >> 3] >> (7 - (i & 7))) & 1)
                        i += 1

    def mask(self, k):
        f = _MASKS[k]
        for y in range(self.size):
            for x in range(self.size):
                if not self.fixed[y][x] and f(x, y):
                    self.m[y][x] = not self.m[y][x]

    def penalty(self):
        n, score = self.size, 0
        lines = ["".join("1" if c else "0" for c in row) for row in self.m]
        lines += ["".join("1" if self.m[y][x] else "0" for y in range(n)) for x in range(n)]
        for line in lines:
            run = 1
            for a, b in zip(line, line[1:] + "x"):
                if a == b:
                    run += 1
                else:
                    if run >= 5:
                        score += run - 2
                    run = 1
            padded = "0000" + line + "0000"
            for pat in ("10111010000", "00001011101"):
                at = padded.find(pat)
                while at >= 0:
                    score += 40
                    at = padded.find(pat, at + 1)
        for y in range(n - 1):
            for x in range(n - 1):
                if self.m[y][x] == self.m[y][x + 1] == self.m[y + 1][x] == self.m[y + 1][x + 1]:
                    score += 3
        dark = sum(sum(row) for row in self.m)
        return score + (abs(dark * 20 - n * n * 10) + n * n - 1) // (n * n) * 10 - 10


def matrix(text):
    """The QR code for `text` as rows of True (dark) and False, without the quiet border."""
    ver, words = _codewords(text.encode("utf-8"))
    d = _Drawing(ver)
    d.patterns()
    d.data(_interleave(ver, words))
    best = None
    for k in range(8):
        d.mask(k)
        d.format_bits(k)
        p = d.penalty()
        if best is None or p < best[0]:
            best = (p, k)
        d.mask(k)                                  # masking twice undoes it
    d.mask(best[1])
    d.format_bits(best[1])
    return d.m


def svg(text, border=4):
    """The code as one SVG: dark on white whatever the page's colours, so every camera reads it."""
    m = matrix(text)
    n = len(m) + 2 * border
    path = "".join(f"M{x + border},{y + border}h1v1h-1z" for y, row in enumerate(m) for x, dark in enumerate(row) if dark)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {n} {n}" shape-rendering="crispEdges">'
            f'<rect width="{n}" height="{n}" fill="#fff"/><path d="{path}" fill="#000"/></svg>')
