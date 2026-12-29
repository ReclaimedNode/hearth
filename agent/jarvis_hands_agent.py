#!/usr/bin/env python3
"""JARVIS HANDS AGENT: lets your Jarvis drive THIS computer's screen when you ask it to (macOS and Windows).

It is small on purpose. It never thinks: Jarvis (on your hub) looks at the screenshots and decides; this agent only
  * takes a screenshot of the main display,
  * clicks, types, presses keys and scrolls where Jarvis says,
  * and lets go the moment you move the mouse yourself (more than 90 pixels), or hold Esc for one second.

    python3 jarvis_hands_agent.py install --vm https://jarvis.example   set up (autostart at login) and start
    python3 jarvis_hands_agent.py run                                   run in this session (autostart does this)
    python3 jarvis_hands_agent.py status                                paired? which Jarvis? pairing code?
    python3 jarvis_hands_agent.py uninstall                             stop, remove autostart, forget the pairing

PAIRING (so nobody else on the network can drive this computer):
  The agent and Jarvis agree a secret with a Diffie-Hellman exchange (RFC 3526 group 14) and each shows a 6-digit
  code computed from it. You compare: this computer's code must match the one Jarvis shows, and someone allowed to
  use takeover says yes in Jarvis. A machine in the middle cannot make the two codes match (the agent commits to its
  key before it sees Jarvis's). The secret itself never crosses the network: every later request is signed with it
  (HMAC-SHA256 over method, path, time, a one-time nonce and the body), checked here in constant time, and only from
  the address the first signed request came from. Screenshots are not encrypted on your LAN (plain HTTP).

Python 3.9+, standard library only. On a Mac it also needs pyobjc (Quartz) for the mouse and keyboard, and the
Screen Recording + Accessibility permissions for the Python that runs it. On Windows nothing extra is needed.
"""
import base64
import ctypes
import hashlib
import hmac
import json
import os
import secrets
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

VERSION = "1.1"
IS_MAC = sys.platform == "darwin"
IS_WIN = os.name == "nt"
DEFAULT_PORT = 4711
GRAB_LIMIT = 90            # pixels/points of physical mouse movement that means "sir has taken the wheel"
HANDS_OFF_SECONDS = 10     # after that, every action is refused for this long
MAX_SESSION = 1800         # hard cap on one takeover, whatever Jarvis asks for
SKEW = 90                  # seconds of clock difference allowed in a signed request
PAIR_FAILS_MAX = 5

# ---- the only connection this agent opens: to its Jarvis, on the LAN (audit 2026-10-30)
# No proxy variables (a proxy would see the pairing and every screenshot), no redirects, and the Jarvis address must
# resolve to the local network only (loopback, 10/8, 172.16/12, 192.168/16, link-local, fc00::/7), like languard.py.
class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.URLError(f"refused a {code} redirect to {newurl}")


_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())


def lan_only(url):
    import ipaddress
    host = urllib.request.urlparse(url).hostname or ""
    try:
        infos = socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
    except OSError as e:
        raise urllib.error.URLError(f"cannot resolve {host}: {e}")
    for i in infos:
        a = ipaddress.ip_address(i[4][0])
        a = getattr(a, "ipv4_mapped", None) or a
        ok = a.is_loopback or a.is_link_local or (a.version == 4 and any(a in ipaddress.ip_network(n) for n in (
            "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))) or (a.version == 6 and a in ipaddress.ip_network("fc00::/7"))
        if not ok:
            raise urllib.error.URLError(f"{host} resolves to {a}, outside the local network: refused")


def vm_open(req, timeout):
    lan_only(req.full_url)
    return _OPENER.open(req, timeout=timeout)


# RFC 3526 group 14 (2048-bit safe prime), generator 2
P = int("FFFFFFFFFFFFFFFFC90FDAA22168C234C4C6628B80DC1CD129024E088A67CC74020BBEA63B139B22514A08798E3404DD"
        "EF9519B3CD3A431B302B0A6DF25F14374FE1356D6D51C245E485B576625E7EC6F44C42E9A637ED6B0BFF5CB6F406B7ED"
        "EE386BFB5A899FA5AE9F24117C4B1FE649286651ECE45B3DC2007CB8A163BF0598DA48361C55D39A69163FA8FD24CF5F"
        "83655D23DCA3AD961C62F356208552BB9ED529077096966D670C354E4ABC9804F1746C08CA18217C32905E462E36CE3B"
        "E39E772C180E86039B2783A2EC07A28FB5C55DF06F4C52C9DE2BCBF6955817183995497CEA956AE515D2261898FA0510"
        "15728E5A8AACAA68FFFFFFFFFFFFFFFF", 16)
G = 2


# ================================================================ crypto shared with Jarvis (computers_link.py)
def dh_keypair():
    a = secrets.randbits(320) | 1
    return a, pow(G, a, P)


def dh_secret(priv, peer_pub):
    if not (2 <= peer_pub <= P - 2):
        raise ValueError("bad public key")
    return hashlib.sha256(pow(peer_pub, priv, P).to_bytes(256, "big")).digest()


def commit(pub, nonce):
    return hashlib.sha256(b"jarvis-hands commit|" + format(pub, "x").encode() + b"|" + nonce.encode()).hexdigest()


def transcript(A, B, na, nb, agent_id):
    return "|".join([format(A, "x"), format(B, "x"), na, nb, agent_id]).encode()


def sas(K, tr):
    return "%06d" % (int.from_bytes(hmac.new(K, b"sas|" + tr, hashlib.sha256).digest()[:8], "big") % 1000000)


def token_of(K, tr):
    return hmac.new(K, b"jarvis-hands token v1|" + tr, hashlib.sha256).hexdigest()


def confirm_proof(token, agent_id):
    return hmac.new(bytes.fromhex(token), b"confirmed|" + agent_id.encode(), hashlib.sha256).hexdigest()


def sign(token, method, path, t, nonce, body):
    msg = "\n".join([method.upper(), path, str(t), nonce, hashlib.sha256(body or b"").hexdigest()]).encode()
    return hmac.new(bytes.fromhex(token), msg, hashlib.sha256).hexdigest()


def sign_response(token, nonce, body):
    return hmac.new(bytes.fromhex(token), b"resp|" + nonce.encode() + b"|" + hashlib.sha256(body).hexdigest().encode(),
                    hashlib.sha256).hexdigest()


# ================================================================ where the agent keeps its one file
def config_dir():
    if IS_WIN:
        return os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "JarvisHands")
    if IS_MAC:
        return os.path.expanduser("~/Library/Application Support/JarvisHands")
    return os.path.expanduser("~/.config/jarvis-hands")


class Store:
    def __init__(self, d):
        self.dir = d
        os.makedirs(d, exist_ok=True)
        self.path = os.path.join(d, "agent.json")
        self.lock = threading.Lock()
        try:
            with open(self.path, encoding="utf-8") as f:
                self.data = json.load(f)
        except (OSError, ValueError):
            self.data = {}
        self.data.setdefault("id", secrets.token_hex(8))
        self.data.setdefault("port", DEFAULT_PORT)
        self.save()

    def get(self, k, d=None):
        return self.data.get(k, d)

    def set(self, **kw):
        with self.lock:
            self.data.update(kw)
            self.save()

    def save(self):
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.data, f, indent=1)
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        os.replace(tmp, self.path)

    def write_code(self, code):
        p = os.path.join(self.dir, "pairing-code.txt")
        if code:
            with open(p, "w", encoding="utf-8") as f:
                f.write(code + "\n")
            try:
                os.chmod(p, 0o600)
            except OSError:
                pass
        else:
            try:
                os.remove(p)
            except OSError:
                pass


# ================================================================ the macOS layer (Quartz + screencapture)
class MacLayer:
    os = "mac"
    KEYCODE = {"return": 36, "enter": 36, "tab": 48, "space": 49, "delete": 51, "backspace": 51, "escape": 53, "esc": 53,
               "left": 123, "right": 124, "down": 125, "up": 126, "home": 115, "end": 119, "pageup": 116, "pagedown": 121,
               "forward_delete": 117, "a": 0, "s": 1, "d": 2, "f": 3, "h": 4, "g": 5, "z": 6, "x": 7, "c": 8, "v": 9, "b": 11,
               "q": 12, "w": 13, "e": 14, "r": 15, "y": 16, "t": 17, "o": 31, "u": 32, "i": 34, "p": 35, "l": 37, "j": 38,
               "k": 40, "n": 45, "m": 46, "1": 18, "2": 19, "3": 20, "4": 21, "5": 23, "6": 22, "7": 26, "8": 28, "9": 25,
               "0": 29, "[": 33, "]": 30, "-": 27, "=": 24, ",": 43, ".": 47, "/": 44, ";": 41, "'": 39, "`": 50,
               "f1": 122, "f2": 120, "f3": 99, "f4": 118, "f5": 96, "f6": 97, "f7": 98, "f8": 100, "f9": 101, "f10": 109,
               "f11": 103, "f12": 111}
    MODS = {"cmd": "kCGEventFlagMaskCommand", "ctrl": "kCGEventFlagMaskControl", "alt": "kCGEventFlagMaskAlternate",
            "shift": "kCGEventFlagMaskShift"}

    def __init__(self):
        import Quartz  # pyobjc-framework-Quartz
        self.Q = Quartz

    def permissions(self, ask=False):
        Q, out = self.Q, {}
        try:
            out["screen"] = bool(Q.CGPreflightScreenCaptureAccess())
            if ask and not out["screen"]:
                Q.CGRequestScreenCaptureAccess()
        except Exception:  # noqa: BLE001
            out["screen"] = None
        try:
            import HIServices  # pyobjc-framework-ApplicationServices
            opts = {HIServices.kAXTrustedCheckOptionPrompt: bool(ask)}
            out["accessibility"] = bool(HIServices.AXIsProcessTrustedWithOptions(opts))
        except Exception:  # noqa: BLE001
            out["accessibility"] = None
        return out

    def size(self):
        b = self.Q.CGDisplayBounds(self.Q.CGMainDisplayID())
        pts = (int(b.size.width), int(b.size.height))
        px = (int(self.Q.CGDisplayPixelsWide(self.Q.CGMainDisplayID())), int(self.Q.CGDisplayPixelsHigh(self.Q.CGMainDisplayID())))
        try:
            mode = self.Q.CGDisplayCopyDisplayMode(self.Q.CGMainDisplayID())
            px = (int(self.Q.CGDisplayModeGetPixelWidth(mode)), int(self.Q.CGDisplayModeGetPixelHeight(mode)))
        except Exception:  # noqa: BLE001
            pass
        return pts, px

    def grab(self, w, h, part=None):
        """The screen as a picture of w x h, or only a part of it: (x, y, wide, high) in points."""
        fd, raw = tempfile.mkstemp(suffix=".jpg")
        os.close(fd)
        small = raw[:-4] + "-s.jpg"
        try:
            r = subprocess.run(["screencapture", "-x", "-o", "-t", "jpg", *(["-R", ",".join(str(int(v)) for v in part)] if part else ["-m"]), raw], capture_output=True, timeout=15)
            if r.returncode != 0 or not os.path.getsize(raw):
                return None, None
            subprocess.run(["sips", "-z", str(h), str(w), raw, "--out", small], capture_output=True, timeout=15)
            with open(small if os.path.exists(small) else raw, "rb") as f:
                return f.read(), "image/jpeg"
        finally:
            for f in (raw, small):
                try:
                    os.remove(f)
                except OSError:
                    pass

    def cursor(self):
        loc = self.Q.CGEventGetLocation(self.Q.CGEventCreate(None))
        return (float(loc.x), float(loc.y))

    def _mouse(self, x, y, etype, button):
        self.Q.CGEventPost(self.Q.kCGHIDEventTap, self.Q.CGEventCreateMouseEvent(None, etype, (x, y), button))

    def move(self, x, y):
        self._mouse(x, y, self.Q.kCGEventMouseMoved, 0)

    def click(self, x, y, button="left", count=1):
        Q = self.Q
        down = {"left": Q.kCGEventLeftMouseDown, "right": Q.kCGEventRightMouseDown, "middle": Q.kCGEventOtherMouseDown}[button]
        up = {"left": Q.kCGEventLeftMouseUp, "right": Q.kCGEventRightMouseUp, "middle": Q.kCGEventOtherMouseUp}[button]
        btn = {"left": 0, "right": 1, "middle": 2}[button]
        self.move(x, y)
        time.sleep(0.03)
        for i in range(count):
            for et in (down, up):
                e = Q.CGEventCreateMouseEvent(None, et, (x, y), btn)
                Q.CGEventSetIntegerValueField(e, Q.kCGMouseEventClickState, i + 1)
                Q.CGEventPost(Q.kCGHIDEventTap, e)
            time.sleep(0.04)

    def drag(self, x1, y1, x2, y2):
        Q = self.Q
        self.move(x1, y1)
        time.sleep(0.03)
        self._mouse(x1, y1, Q.kCGEventLeftMouseDown, 0)
        time.sleep(0.05)
        for i in range(1, 13):
            self._mouse(x1 + (x2 - x1) * i / 12, y1 + (y2 - y1) * i / 12, Q.kCGEventLeftMouseDragged, 0)
            time.sleep(0.012)
        self._mouse(x2, y2, Q.kCGEventLeftMouseUp, 0)

    def scroll(self, dy, dx=0):
        self.Q.CGEventPost(self.Q.kCGHIDEventTap,
                           self.Q.CGEventCreateScrollWheelEvent(None, self.Q.kCGScrollEventUnitLine, 2, int(dy), int(dx)))

    def type_text(self, text):
        Q = self.Q
        for ch in text:
            for down in (True, False):
                e = Q.CGEventCreateKeyboardEvent(None, 0, down)
                Q.CGEventKeyboardSetUnicodeString(e, len(ch), ch)
                Q.CGEventPost(Q.kCGHIDEventTap, e)
            time.sleep(0.008)

    def key(self, combo):
        parts = [p for p in str(combo).lower().split("+") if p]
        if not parts:
            return
        kc = self.KEYCODE.get(parts[-1])
        if kc is None:
            raise ValueError(f"unknown key {parts[-1]}")
        flags = 0
        for m in parts[:-1]:
            m = {"win": "cmd", "super": "cmd", "meta": "cmd", "option": "alt", "control": "ctrl"}.get(m, m)
            if m in self.MODS:
                flags |= getattr(self.Q, self.MODS[m])
        for down in (True, False):
            e = self.Q.CGEventCreateKeyboardEvent(None, kc, down)
            self.Q.CGEventSetFlags(e, flags)
            self.Q.CGEventPost(self.Q.kCGHIDEventTap, e)

    def open_url(self, url):
        subprocess.run(["open", url], capture_output=True, timeout=10)

    def esc_held(self):
        try:
            return bool(self.Q.CGEventSourceKeyState(self.Q.kCGEventSourceStateHIDSystemState, 53))
        except Exception:  # noqa: BLE001
            return False

    def notify(self, title, text):
        t = str(text).replace("\\", "").replace('"', "'")
        subprocess.run(["osascript", "-e", f'display notification "{t}" with title "{title}"'], capture_output=True, timeout=10)

    def indicator(self, on):
        if on:
            self.notify("Jarvis is driving", "Move the mouse or hold Esc to take back control.")
        else:
            self.notify("Jarvis has let go", "You have the controls.")


# ================================================================ the Windows layer (ctypes: SendInput + GDI)
class WinLayer:
    os = "windows"
    VK = {"enter": 0x0D, "return": 0x0D, "tab": 0x09, "space": 0x20, "backspace": 0x08, "delete": 0x2E, "forward_delete": 0x2E,
          "esc": 0x1B, "escape": 0x1B, "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28, "home": 0x24, "end": 0x23,
          "pageup": 0x21, "pagedown": 0x22, "insert": 0x2D, "ctrl": 0x11, "control": 0x11, "shift": 0x10, "alt": 0x12,
          "win": 0x5B, "cmd": 0x11, "meta": 0x5B, "super": 0x5B, "[": 0xDB, "]": 0xDD, "-": 0xBD, "=": 0xBB, ",": 0xBC,
          ".": 0xBE, "/": 0xBF, ";": 0xBA, "'": 0xDE, "`": 0xC0, "\\": 0xDC}
    for _i in range(1, 13):
        VK[f"f{_i}"] = 0x6F + _i

    def __init__(self):
        from ctypes import wintypes
        self.w = wintypes
        self.user32 = ctypes.windll.user32
        self.gdi32 = ctypes.windll.gdi32
        # DPI aware, so sizes, the cursor and SendInput all use real pixels (125% / 150% scaling come out right)
        try:
            self.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))      # PER_MONITOR_AWARE_V2
        except Exception:  # noqa: BLE001
            try:
                ctypes.windll.shcore.SetProcessDpiAwareness(2)
            except Exception:  # noqa: BLE001
                self.user32.SetProcessDPIAware()
        W = wintypes

        class MOUSEINPUT(ctypes.Structure):
            _fields_ = [("dx", W.LONG), ("dy", W.LONG), ("mouseData", W.DWORD), ("dwFlags", W.DWORD),
                        ("time", W.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

        class KEYBDINPUT(ctypes.Structure):
            _fields_ = [("wVk", W.WORD), ("wScan", W.WORD), ("dwFlags", W.DWORD), ("time", W.DWORD),
                        ("dwExtraInfo", ctypes.c_size_t)]

        class HARDWAREINPUT(ctypes.Structure):
            _fields_ = [("uMsg", W.DWORD), ("wParamL", W.WORD), ("wParamH", W.WORD)]

        class _U(ctypes.Union):
            _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]

        class INPUT(ctypes.Structure):
            _fields_ = [("type", W.DWORD), ("u", _U)]
        self.MOUSEINPUT, self.KEYBDINPUT, self.INPUT = MOUSEINPUT, KEYBDINPUT, INPUT

    def permissions(self, ask=False):
        return {"screen": True, "accessibility": True}

    def _screen(self):
        return int(self.user32.GetSystemMetrics(0)), int(self.user32.GetSystemMetrics(1))

    def size(self):
        px = self._screen()
        return px, px                       # DPI aware: points == pixels

    def scale(self):
        try:
            return self.user32.GetDpiForSystem() / 96.0
        except Exception:  # noqa: BLE001
            return 1.0

    def grab(self, w, h, part=None):
        """Primary monitor, scaled straight to w x h with HALFTONE StretchBlt into a 24-bit DIB, returned as PNG."""
        W, u, g = self.w, self.user32, self.gdi32
        sw, sh = self._screen()
        u.GetDC.restype = W.HDC
        g.CreateCompatibleDC.restype = W.HDC
        g.CreateDIBSection.restype = W.HBITMAP
        g.SelectObject.restype = W.HGDIOBJ

        class BITMAPINFOHEADER(ctypes.Structure):
            _fields_ = [("biSize", W.DWORD), ("biWidth", W.LONG), ("biHeight", W.LONG), ("biPlanes", W.WORD),
                        ("biBitCount", W.WORD), ("biCompression", W.DWORD), ("biSizeImage", W.DWORD),
                        ("biXPelsPerMeter", W.LONG), ("biYPelsPerMeter", W.LONG), ("biClrUsed", W.DWORD), ("biClrImportant", W.DWORD)]
        bmi = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), w, -h, 1, 24, 0, 0, 0, 0, 0, 0)
        screen = u.GetDC(None)
        mem = g.CreateCompatibleDC(screen)
        bits = ctypes.c_void_p()
        dib = g.CreateDIBSection(mem, ctypes.byref(bmi), 0, ctypes.byref(bits), None, 0)
        old = g.SelectObject(mem, dib)
        try:
            g.SetStretchBltMode(mem, 4)                       # HALFTONE
            g.SetBrushOrgEx(mem, 0, 0, None)
            if not g.StretchBlt(mem, 0, 0, w, h, screen, *(int(v) for v in part or (0, 0, sw, sh)), 0x00CC0020 | 0x40000000):   # SRCCOPY | CAPTUREBLT
                return None, None
            stride = (w * 3 + 3) & ~3
            raw = ctypes.string_at(bits, stride * h)
        finally:
            g.SelectObject(mem, old)
            g.DeleteObject(dib)
            g.DeleteDC(mem)
            u.ReleaseDC(None, screen)
        return png_from_bgr(raw, w, h, stride), "image/png"

    def cursor(self):
        pt = self.w.POINT()
        self.user32.GetCursorPos(ctypes.byref(pt))
        return (float(pt.x), float(pt.y))

    def _send(self, *inputs):
        arr = (self.INPUT * len(inputs))(*inputs)
        self.user32.SendInput(len(inputs), arr, ctypes.sizeof(self.INPUT))

    def _mouse(self, flags, x=None, y=None, data=0):
        mi = self.MOUSEINPUT(0, 0, data & 0xFFFFFFFF, flags, 0, 0)
        if x is not None:
            sw, sh = self._screen()
            mi.dx = int(round(x * 65535.0 / max(1, sw - 1)))
            mi.dy = int(round(y * 65535.0 / max(1, sh - 1)))
            mi.dwFlags |= 0x0001 | 0x8000                    # MOVE | ABSOLUTE
        inp = self.INPUT(0)
        inp.u.mi = mi
        return inp

    def move(self, x, y):
        self._send(self._mouse(0, x, y))

    def click(self, x, y, button="left", count=1):
        down, up = {"left": (0x0002, 0x0004), "right": (0x0008, 0x0010), "middle": (0x0020, 0x0040)}[button]
        self.move(x, y)
        time.sleep(0.03)
        for _ in range(count):
            self._send(self._mouse(down), self._mouse(up))
            time.sleep(0.05)

    def drag(self, x1, y1, x2, y2):
        self.move(x1, y1)
        time.sleep(0.03)
        self._send(self._mouse(0x0002))
        for i in range(1, 13):
            self._send(self._mouse(0, x1 + (x2 - x1) * i / 12, y1 + (y2 - y1) * i / 12))
            time.sleep(0.012)
        self._send(self._mouse(0x0004))

    def scroll(self, dy, dx=0):
        if dy:
            self._send(self._mouse(0x0800, data=int(dy) * 120))
        if dx:
            self._send(self._mouse(0x1000, data=int(-dx) * 120))

    def _key(self, vk=0, scan=0, flags=0):
        inp = self.INPUT(1)
        inp.u.ki = self.KEYBDINPUT(vk, scan, flags, 0, 0)
        return inp

    def type_text(self, text):
        for unit in struct.unpack("<%dH" % (len(text.encode("utf-16-le")) // 2), text.encode("utf-16-le")):
            if unit == 10:                                   # newline -> Enter
                self._send(self._key(0x0D), self._key(0x0D, flags=0x2))
            else:
                self._send(self._key(0, unit, 0x4), self._key(0, unit, 0x4 | 0x2))     # KEYEVENTF_UNICODE (| KEYUP)
            time.sleep(0.006)

    def key(self, combo):
        parts = [p for p in str(combo).lower().split("+") if p]
        vks = []
        for p in parts:
            if p in self.VK:
                vks.append(self.VK[p])
            elif len(p) == 1 and p.isalnum():
                vks.append(ord(p.upper()))
            else:
                raise ValueError(f"unknown key {p}")
        self._send(*[self._key(v) for v in vks])
        self._send(*[self._key(v, flags=0x2) for v in reversed(vks)])

    def open_url(self, url):
        os.startfile(url)  # noqa: S606 - http(s) only, checked by the caller

    def esc_held(self):
        return bool(self.user32.GetAsyncKeyState(0x1B) & 0x8000)

    def notify(self, title, text):
        _tk_popup(title, text, 6)

    def indicator(self, on):
        _tk_border(on, self._screen())


def png_from_bgr(raw, w, h, stride):
    rows = bytearray()
    for y in range(h):
        row = raw[y * stride: y * stride + w * 3]
        rgb = bytearray(row)
        rgb[0::3], rgb[2::3] = row[2::3], row[0::3]          # BGR -> RGB
        rows += b"\x00" + rgb
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes(rows), 6)) + chunk(b"IEND", b""))


# ---- Windows visuals with tkinter (ships with python.org Python); quietly skipped without it
_TK = {"thread": None, "stop": None}


def _tk_border(on, size):
    if not on:
        if _TK["stop"]:
            _TK["stop"].set()
        return
    try:
        import tkinter  # noqa: F401
    except Exception:  # noqa: BLE001
        return
    stop = threading.Event()
    _TK["stop"] = stop

    def run():
        import tkinter as tk
        root = tk.Tk()
        root.withdraw()
        w, h = size
        t = 6
        bars = []
        for geo in (f"{w}x{t}+0+0", f"{w}x{t}+0+{h - t}", f"{t}x{h}+0+0", f"{t}x{h}+{w - t}+0"):
            b = tk.Toplevel(root)
            b.overrideredirect(True)
            b.attributes("-topmost", True)
            b.configure(bg="#ff2a2a")
            b.geometry(geo)
            bars.append(b)

        def check():
            if stop.is_set():
                root.destroy()
            else:
                root.after(200, check)
        root.after(200, check)
        root.mainloop()
    th = threading.Thread(target=run, daemon=True, name="border")
    _TK["thread"] = th
    th.start()


def _tk_popup(title, text, seconds):
    def run():
        try:
            import tkinter as tk
            root = tk.Tk()
            root.title(title)
            root.attributes("-topmost", True)
            tk.Label(root, text=text, font=("Segoe UI", 16), padx=24, pady=18).pack()
            root.after(int(seconds * 1000), root.destroy)
            root.mainloop()
        except Exception:  # noqa: BLE001
            pass
    threading.Thread(target=run, daemon=True, name="popup").start()


def platform_layer():
    if IS_MAC:
        return MacLayer()
    if IS_WIN:
        return WinLayer()
    raise SystemExit("Jarvis Hands runs on macOS and Windows")


# ================================================================ the agent
class HandsOff(Exception):
    pass


class Agent:
    def __init__(self, layer, store, vm=None, bind="0.0.0.0", port=None, name=None):
        self.L, self.S = layer, store
        if vm:
            self.S.set(vm=vm.rstrip("/"))
        self.bind = bind
        self.port = int(port if port is not None else (self.S.get("port") or DEFAULT_PORT))
        self.name = name or self.S.get("name") or machine_name()
        self.S.set(name=self.name, port=self.port)
        self.nonces = {}
        self.nlock = threading.Lock()
        self.pair = None                           # {"a", "A", "na", "B", "nb", "K", "sas", "tr"} while pairing
        self.pair_fails = 0
        self.session = None                        # {"until", "expect"}
        self.blocked_until = 0.0
        self.act_lock = threading.Lock()
        self.httpd = None
        self.stopping = threading.Event()

    # ---------------- pairing
    @property
    def paired(self):
        return bool(self.S.get("token"))

    def start_pairing(self):
        a, A = dh_keypair()
        na = secrets.token_hex(16)
        self.pair = {"a": a, "A": A, "na": na}
        return {"id": self.S.get("id"), "name": self.name, "os": self.L.os, "port": self.port, "ip": self.local_ip(),
                "commit": commit(A, na), "version": VERSION}

    def vm_post(self, path, body, timeout=10):
        req = urllib.request.Request(self.S.get("vm") + path, data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"}, method="POST")
        with vm_open(req, timeout) as r:
            return json.load(r)

    def vm_get(self, path, timeout=10):
        with vm_open(urllib.request.Request(self.S.get("vm") + path), timeout) as r:
            return json.load(r)

    def pair_once(self):
        """hello (commit) -> Jarvis's key -> reveal -> both show the same 6-digit code."""
        hello = self.start_pairing()
        r = self.vm_post("/api/computers/hello", hello)
        B, nb = int(r["vm_pub"], 16), str(r["nonce"])
        p = self.pair
        K = dh_secret(p["a"], B)
        tr = transcript(p["A"], B, p["na"], nb, self.S.get("id"))
        p.update(B=B, nb=nb, K=K, tr=tr, sas=sas(K, tr))
        self.vm_post("/api/computers/reveal", {"id": self.S.get("id"), "pub": format(p["A"], "x"), "nonce": p["na"]})
        self.S.write_code(p["sas"])
        self.say_code(p["sas"])
        return p["sas"]

    def say_code(self, code):
        spaced = " ".join(code)
        print(f"\n   Pairing code for {self.name}:  {code[:3]} {code[3:]}\n"
              f"   Jarvis shows a code too. If they match, say yes in Jarvis (Tools -> Computers -> Pair).\n", flush=True)
        try:
            self.L.notify("Jarvis pairing code", f"{code[:3]} {code[3:]}  (compare it with Jarvis)")
        except Exception:  # noqa: BLE001
            pass
        return spaced

    def complete(self, proof):
        """Jarvis's confirmation (pushed to /pair/complete, or picked up by polling /api/computers/check)."""
        p = self.pair
        if not p or "K" not in p:
            return False
        token = token_of(p["K"], p["tr"])
        if not hmac.compare_digest(str(proof or ""), confirm_proof(token, self.S.get("id"))):
            self.pair_fails += 1
            return False
        self.S.set(token=token, vm_ip=None, paired_at=time.time())
        self.S.write_code(None)
        self.pair = None
        try:
            self.L.notify("Jarvis Hands", f"{self.name} is paired with Jarvis.")
        except Exception:  # noqa: BLE001
            pass
        print("   Paired. Jarvis can now drive this computer when you ask it to (and only then).", flush=True)
        return True

    def pairing_loop(self):
        """Until paired: say hello, show the code, wait for the yes (polling covers a firewall that blocks Jarvis)."""
        while not self.stopping.is_set() and not self.paired:
            if self.pair_fails >= PAIR_FAILS_MAX:
                print("   Too many wrong pairing attempts: restart Jarvis Hands to try again.", flush=True)
                return
            try:
                if not self.pair or "sas" not in self.pair:
                    self.pair_once()
                r = self.vm_get(f"/api/computers/check?id={self.S.get('id')}")
                if r.get("state") == "paired" and r.get("proof"):
                    self.complete(r["proof"])
                elif r.get("state") in ("unknown", "expired", "refused"):
                    self.pair = None                          # start again with fresh keys (and a new code)
            except Exception as e:  # noqa: BLE001
                sys.stderr.write(f"[hands] waiting for Jarvis at {self.S.get('vm')}: {str(e)[:120]}\n")
            self.stopping.wait(5)

    # ---------------- signed requests
    def verify(self, method, path, headers, body, ip):
        token = self.S.get("token")
        if not token:
            return "not paired"
        try:
            parts = dict(kv.split("=", 1) for kv in str(headers.get("X-Jarvis-Auth") or "").split(","))
            t, n, s = int(parts["t"]), parts["n"], parts["s"]
        except Exception:  # noqa: BLE001
            return "unsigned"
        if abs(time.time() - t) > SKEW:
            return "stale"
        if not hmac.compare_digest(s, sign(token, method, path, t, n, body)):
            return "bad signature"
        with self.nlock:
            now = time.time()
            for k in [k for k, v in self.nonces.items() if now - v > 2 * SKEW]:
                del self.nonces[k]
            if n in self.nonces:
                return "replayed"
            self.nonces[n] = now
        pinned = self.S.get("vm_ip")
        if pinned and ip != pinned:
            return "not from the paired Jarvis"
        if not pinned:
            self.S.set(vm_ip=ip)                     # the first genuinely signed request pins Jarvis's address
        return None

    # ---------------- sessions and the hands-off watch
    def begin(self, seconds):
        seconds = max(10.0, min(float(seconds or 300) + 30, MAX_SESSION))
        if time.time() < self.blocked_until:
            raise HandsOff("You took the wheel a moment ago, sir; give it a few seconds.")
        self.session = {"until": time.time() + seconds, "expect": self.L.cursor(), "esc_since": None}
        try:
            self.L.indicator(True)
        except Exception:  # noqa: BLE001
            pass
        threading.Thread(target=self.watch, daemon=True, name="hands-watch").start()

    def end(self, why=None):
        if self.session is None:
            return
        self.session = None
        try:
            self.L.indicator(False)
        except Exception:  # noqa: BLE001
            pass

    def abort(self, why):
        self.blocked_until = time.time() + HANDS_OFF_SECONDS
        self.end(why)
        self.last_abort = why

    def watch(self):
        while self.session is not None:
            s = self.session
            if s is None:
                break
            if time.time() > s["until"]:
                self.abort("time")
                break
            if not self.act_lock.locked():
                cx, cy = self.L.cursor()
                ex, ey = s["expect"]
                if ((cx - ex) ** 2 + (cy - ey) ** 2) ** 0.5 > GRAB_LIMIT:
                    self.abort("mouse")
                    break
                held = self.L.esc_held()
                if held:
                    s["esc_since"] = s["esc_since"] or time.time()
                    if time.time() - s["esc_since"] >= 1.0:
                        self.abort("esc")
                        break
                else:
                    s["esc_since"] = None
            time.sleep(0.1)

    def act(self, a):
        if time.time() < self.blocked_until:
            raise HandsOff({"mouse": "You've taken the wheel, sir; I'll step back.", "esc": "Stopped at the keyboard, sir.",
                            "time": "That has taken long enough, sir; I'll pause here."}.get(getattr(self, "last_abort", ""),
                                                                                             "Hands off for a moment, sir."))
        if self.session is None:
            raise HandsOff("No takeover is running on this computer.")
        k = a.get("action")
        with self.act_lock:
            if k == "click":
                self.L.click(float(a["x"]), float(a["y"]), a.get("button") or "left", int(a.get("count") or 1))
            elif k == "move":
                self.L.move(float(a["x"]), float(a["y"]))
            elif k == "drag":
                self.L.drag(float(a["x1"]), float(a["y1"]), float(a["x2"]), float(a["y2"]))
            elif k == "type":
                self.L.type_text(str(a.get("text") or "")[:2000])
            elif k == "key":
                self.L.key(str(a.get("combo") or ""))
            elif k == "scroll":
                self.L.scroll(int(a.get("dy") or 0), int(a.get("dx") or 0))
            elif k == "open_url":
                url = str(a.get("url") or "")
                if not url.lower().startswith(("http://", "https://")):
                    raise ValueError("only http(s) addresses")
                self.L.open_url(url)
            else:
                raise ValueError(f"unknown action {k}")
            time.sleep(0.05)
            if self.session is not None:
                self.session["expect"] = self.L.cursor()

    # ---------------- HTTP
    def info(self):
        pts, px = self.L.size()
        scale = getattr(self.L, "scale", lambda: px[0] / max(1, pts[0]))()
        return {"name": self.name, "os": self.L.os, "points": list(pts), "pixels": list(px), "scale": round(float(scale), 3),
                "version": VERSION, "closeup": True, "permissions": self.L.permissions(False), "session": self.session is not None}

    def serve(self):
        agent = self

        class H(BaseHTTPRequestHandler):
            server_version = "JarvisHands/" + VERSION
            sys_version = ""

            def log_message(self, *a):
                pass

            def _out(self, code, obj, nonce=None):
                body = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                if nonce and agent.S.get("token"):
                    self.send_header("X-Jarvis-Sig", sign_response(agent.S.get("token"), nonce, body))
                self.end_headers()
                self.wfile.write(body)

            def _body(self):
                n = int(self.headers.get("Content-Length") or 0)
                if n > 65536:
                    raise ValueError("too big")
                return self.rfile.read(n) if n else b""

            def handle_any(self, method):
                path = self.path.split("?")[0]
                ip = self.client_address[0]
                try:
                    body = self._body()
                except ValueError:
                    return self._out(413, {"error": "too big"})
                if path == "/pair/status" and method == "GET":
                    return self._out(200, {"paired": agent.paired, "pairing": bool(agent.pair and "sas" in agent.pair),
                                           "os": agent.L.os, "name": agent.name, "version": VERSION})
                if path == "/pair/complete" and method == "POST":
                    if agent.paired:
                        return self._out(409, {"error": "already paired"})
                    if agent.pair_fails >= PAIR_FAILS_MAX:
                        return self._out(429, {"error": "too many attempts; restart the agent"})
                    try:
                        proof = json.loads(body or b"{}").get("proof")
                    except ValueError:
                        proof = None
                    ok = agent.complete(proof)
                    return self._out(200 if ok else 403, {"paired": ok})
                why = agent.verify(method, path, self.headers, body, ip)
                if why:
                    return self._out(401 if why in ("not paired", "unsigned", "bad signature", "stale", "replayed") else 403, {"error": why})
                nonce = dict(kv.split("=", 1) for kv in self.headers.get("X-Jarvis-Auth").split(","))["n"]
                try:
                    p = json.loads(body or b"{}")
                    if path == "/info" and method == "GET":
                        return self._out(200, agent.info(), nonce)
                    if path == "/cursor" and method == "GET":
                        return self._out(200, {"cursor": list(agent.L.cursor())}, nonce)
                    if path == "/screen" and method == "POST":
                        w, h = int(p.get("w") or 1288), int(p.get("h") or 728)
                        if not (28 <= w <= 4096 and 28 <= h <= 4096):
                            return self._out(400, {"error": "bad size"}, nonce)
                        part = p.get("part")
                        if part is not None:
                            pw, ph = agent.L.size()[0]
                            if not (isinstance(part, list) and len(part) == 4 and all(isinstance(v, (int, float)) for v in part) and part[0] >= 0 and part[1] >= 0 and part[2] >= 20 and part[3] >= 20
                                    and part[0] + part[2] <= pw + 1 and part[1] + part[3] <= ph + 1):
                                return self._out(400, {"error": "bad part"}, nonce)
                        data, mime = agent.L.grab(w, h, part) if part else agent.L.grab(w, h)
                        if not data:
                            return self._out(503, {"error": "no screen", "permissions": agent.L.permissions(False)}, nonce)
                        return self._out(200, {"b64": base64.b64encode(data).decode(), "mime": mime}, nonce)
                    if path == "/session" and method == "POST":
                        if p.get("end"):
                            agent.end("vm")
                            return self._out(200, {"ended": True}, nonce)
                        agent.begin(p.get("seconds"))
                        return self._out(200, {"started": True}, nonce)
                    if path == "/act" and method == "POST":
                        agent.act(p)
                        return self._out(200, {"ok": True, "cursor": list(agent.L.cursor())}, nonce)
                    if path == "/unpair" and method == "POST":
                        agent.end("unpair")
                        agent.S.set(token=None, vm_ip=None)
                        threading.Thread(target=agent.pairing_loop, daemon=True).start()
                        return self._out(200, {"unpaired": True}, nonce)
                except HandsOff as e:
                    return self._out(409, {"error": str(e), "hands_off": True}, nonce)
                except (ValueError, KeyError) as e:
                    return self._out(400, {"error": str(e)[:200]}, nonce)
                except Exception as e:  # noqa: BLE001
                    return self._out(500, {"error": str(e)[:200]}, nonce)
                return self._out(404, {"error": "not found"}, nonce)

            def do_GET(self):
                self.handle_any("GET")

            def do_POST(self):
                self.handle_any("POST")

        self.httpd = ThreadingHTTPServer((self.bind, self.port), H)
        self.httpd.daemon_threads = True
        if self.httpd.server_address[1] != self.port:       # port 0 (tests): keep the one we really got
            self.port = self.httpd.server_address[1]
            self.S.set(port=self.port)
        threading.Thread(target=self.httpd.serve_forever, daemon=True, name="hands-http").start()
        return self.httpd.server_address[1]

    def local_ip(self):
        try:
            host = urllib.request.urlparse(self.S.get("vm") or "").hostname or "192.168.1.1"
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect((host, 9))                  # no packet is sent: this only picks the outgoing interface
            ip = s.getsockname()[0]
            s.close()
            return ip
        except Exception:  # noqa: BLE001
            return ""

    def stop(self):
        self.stopping.set()
        self.end("stop")
        if self.httpd:
            self.httpd.shutdown()


def machine_name():
    if IS_MAC:
        try:
            return subprocess.run(["scutil", "--get", "ComputerName"], capture_output=True, text=True, timeout=5).stdout.strip() or socket.gethostname()
        except Exception:  # noqa: BLE001
            pass
    return os.environ.get("COMPUTERNAME") or socket.gethostname().split(".")[0]


# ================================================================ install / uninstall (autostart in the user's session)
LABEL = "com.jarvis.hands"
TASK = "Jarvis Hands"


def _python_for_autostart():
    exe = sys.executable
    if IS_WIN:
        w = os.path.join(os.path.dirname(exe), "pythonw.exe")
        return w if os.path.exists(w) else exe
    return exe


def install(vm):
    if not vm or not vm.startswith(("http://", "https://")):
        raise SystemExit("install needs --vm http(s)://your-jarvis")
    d = config_dir()
    store = Store(d)
    store.set(vm=vm.rstrip("/"))
    here = os.path.abspath(__file__)
    target = os.path.join(d, "jarvis_hands_agent.py")
    if here != target:
        with open(here, "rb") as f, open(target, "wb") as g:
            g.write(f.read())
    py = _python_for_autostart()
    if IS_MAC:
        la = os.path.expanduser(f"~/Library/LaunchAgents/{LABEL}.plist")
        os.makedirs(os.path.dirname(la), exist_ok=True)
        log = os.path.expanduser("~/Library/Logs/JarvisHands.log")
        plist = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>{LABEL}</string>
  <key>ProgramArguments</key><array><string>{_x(py)}</string><string>{_x(target)}</string><string>run</string></array>
  <key>RunAtLoad</key><true/><key>KeepAlive</key><true/><key>ProcessType</key><string>Interactive</string>
  <key>StandardOutPath</key><string>{_x(log)}</string><key>StandardErrorPath</key><string>{_x(log)}</string>
</dict></plist>
"""
        with open(la, "w", encoding="utf-8") as f:
            f.write(plist)
        uid = str(os.getuid())
        subprocess.run(["launchctl", "bootout", f"gui/{uid}", la], capture_output=True)
        r = subprocess.run(["launchctl", "bootstrap", f"gui/{uid}", la], capture_output=True, text=True)
        if r.returncode != 0:
            subprocess.run(["launchctl", "load", "-w", la], capture_output=True)
        print(f"   autostart: {la}")
    elif IS_WIN:
        tr = f'"{py}" "{target}" run'
        r = subprocess.run(["schtasks", "/Create", "/F", "/SC", "ONLOGON", "/RL", "LIMITED", "/TN", TASK, "/TR", tr],
                           capture_output=True, text=True)
        if r.returncode == 0:
            print(f"   autostart: Task Scheduler task '{TASK}' (at logon)")
        else:                                       # no rights for an at-logon task: the per-user Run key needs none
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_SET_VALUE) as k:
                winreg.SetValueEx(k, "JarvisHands", 0, winreg.REG_SZ, tr)
            print("   autostart: your Startup list (HKCU Run), since a logon task needed rights this account doesn't have")
        subprocess.Popen([py, target, "run"], creationflags=0x00000008 | 0x00000200, close_fds=True)   # DETACHED | NEW_GROUP
    else:
        raise SystemExit("macOS and Windows only")
    print("   started. Waiting for the pairing code...", flush=True)
    code_file = os.path.join(d, "pairing-code.txt")
    for _ in range(60):
        if os.path.exists(code_file):
            code = open(code_file, encoding="utf-8").read().strip()
            print(f"\n   PAIRING CODE:  {code[:3]} {code[3:]}\n   Open Jarvis -> Tools -> Computers. If it shows the same code, press Pair and say yes.\n")
            return
        if Store(d).get("token"):
            print("   Already paired with Jarvis.")
            return
        time.sleep(1)
    print(f"   No code yet: is Jarvis reachable at {vm}? The agent keeps trying; see 'status' later.")


def _x(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def uninstall():
    d = config_dir()
    if IS_MAC:
        la = os.path.expanduser(f"~/Library/LaunchAgents/{LABEL}.plist")
        subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}", la], capture_output=True)
        subprocess.run(["launchctl", "unload", "-w", la], capture_output=True)
        try:
            os.remove(la)
        except OSError:
            pass
    elif IS_WIN:
        subprocess.run(["schtasks", "/Delete", "/F", "/TN", TASK], capture_output=True)
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_SET_VALUE) as k:
                winreg.DeleteValue(k, "JarvisHands")
        except OSError:
            pass
        pidf = os.path.join(d, "agent.pid")
        try:
            subprocess.run(["taskkill", "/F", "/PID", open(pidf).read().strip()], capture_output=True)
        except OSError:
            pass
    for f in ("agent.json", "pairing-code.txt", "agent.pid", "jarvis_hands_agent.py"):
        try:
            os.remove(os.path.join(d, f))
        except OSError:
            pass
    try:
        os.rmdir(d)
    except OSError:
        pass
    print("Jarvis Hands is removed from this computer. (Unpair it in Jarvis too: Tools -> Computers.)")


def status():
    d = config_dir()
    s = Store(d)
    code = ""
    try:
        code = open(os.path.join(d, "pairing-code.txt")).read().strip()
    except OSError:
        pass
    print(json.dumps({"vm": s.get("vm"), "paired": bool(s.get("token")), "name": s.get("name"), "port": s.get("port"),
                      "pairing_code": code or None, "config": d}, indent=1))


def run_forever():
    store = Store(config_dir())
    if not store.get("vm"):
        raise SystemExit("not installed: run 'install --vm https://your-jarvis' first")
    layer = platform_layer()
    try:
        perms = layer.permissions(ask=True)               # macOS shows its permission prompts for THIS python
        if IS_MAC and not all(perms.values()):
            print(f"   permissions: {perms} (turn on Screen Recording and Accessibility for this Python)", flush=True)
    except Exception:  # noqa: BLE001
        pass
    agent = Agent(layer, store)
    try:
        with open(os.path.join(store.dir, "agent.pid"), "w") as f:
            f.write(str(os.getpid()))
    except OSError:
        pass
    port = agent.serve()
    print(f"Jarvis Hands {VERSION} on port {port}, for {store.get('vm')} ({'paired' if agent.paired else 'not paired yet'})", flush=True)
    if not agent.paired:
        threading.Thread(target=agent.pairing_loop, daemon=True, name="pairing").start()
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        agent.stop()


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    cmd = argv[0] if argv else "run"
    if cmd == "install":
        vm = argv[argv.index("--vm") + 1] if "--vm" in argv else ""
        install(vm)
    elif cmd == "uninstall":
        uninstall()
    elif cmd == "status":
        status()
    elif cmd == "run":
        run_forever()
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
