#!/usr/bin/env python3
"""THE STUDIO: a finished film out of one sentence, made on this machine. Written for this project.

    "Make me a 20 second ad for my bakery"                  the sentence is all there is
    "Turn my note on the garden plan into a vertical video"  told from a note, a teardown or the week's log

  read_order()   the sentence -> what kind of film: how long, which shape, spoken or silent, told from what
  Film.script    the brain writes the lines and says what is seen with each
  Film.speak     the household voice reads them, one file per line. From then on the voice is the clock
  Film.page      a film is a web page here: an empty one with the length, the shape and the sound in it is prepared ...
  Film.write     ... and an editor (an agent, or the brain in one answer: video_link.py) draws the film into it
  Film.check     HyperFrames looks for mistakes; the editor gets one go at repairing them
  Film.render    HyperFrames takes one picture after the other in the Chrome of this machine, and ffmpeg makes an MP4 of them

HyperFrames (npm `hyperframes`, Apache-2.0) and GSAP are installed by setup_video.py in exactly the versions below. HyperFrames' own network
features (telemetry, updates, installing, publishing) are switched off or never called. The film loads nothing: GSAP lies beside it, and only fonts
of this machine are named, unless video.fonts is "web".

video_link.py is the other half: it lends the brain, the voice and the notes, keeps the finished film, and serves it. Settings: see there.
"""
import collections
import html as html_
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
import time

import languard
import programs

HF_PIN = "0.9.107"                                    # deploy/install.sh reads this line
GSAP_PIN = "3.15.0"
HOME = os.path.expanduser("~/.jarvis-tools/hyperframes")
GSAP = "gsap.min.js"

LONGEST, SHORTEST = 90, 5                             # seconds of film that can be asked for
SHAPES = {"wide": (1920, 1080), "tall": (1080, 1920), "square": (1080, 1080)}
BEFORE, BETWEEN, AFTER = 0.6, 0.45, 1.4               # seconds without a voice: at the start, between two lines, at the end
SPEECH = 2.3                                          # words in a second of ordinary speech
MATERIAL = 7000                                       # letters of a note that go to the brain


class Host:
    """What the hub lends the Studio. video_link.py fills it in; setup_video.py leaves it nearly empty and still can make its test film."""
    cfg = {}
    state = None                                      # a folder HyperFrames may write in (its settings and caches)
    notes = None                                      # the notes folder: a film's note is written there
    missions = None                                   # the folder with one folder per mission
    ask = staticmethod(lambda system, user, most: (None, "no brain"))                  # -> (text, error)
    speak = staticmethod(lambda text: (None, "no voice", ""))                          # -> (sound, error, type)
    voice_name = staticmethod(lambda: "")
    fonts = staticmethod(lambda: [])
    material = staticmethod(lambda order: ("", ""))                                    # -> (text, what it is)


def settings():
    return (Host.cfg or {}).get("video") or {}


# ================================================================ the programs
def _installed(*path):
    p = os.path.join(HOME, "node_modules", *path)
    return p if os.path.isfile(p) else None


def installed_version(package):
    try:
        with open(_installed(package, "package.json") or "", encoding="utf-8") as f:
            return json.load(f).get("version")
    except (OSError, ValueError):
        return None


def installed():
    """Is everything there, in the versions this release was tested with?"""
    return bool(installed_version("hyperframes") == HF_PIN and installed_version("gsap") == GSAP_PIN and hyperframes_js() and gsap_js())


def hyperframes_js():
    return _installed("hyperframes", "bin", "hyperframes.mjs")


def gsap_js():
    return _installed("gsap", "dist", GSAP)


def node():
    return programs.node(Host.cfg)


def node_ok(version):
    return programs.at_least(version, 22)


def ffmpeg():
    return programs.find("ffmpeg", settings().get("ffmpeg"))


def ffprobe():
    return programs.find("ffprobe", settings().get("ffprobe"), beside=ffmpeg())


def diag():
    """What is here, and in words what is missing."""
    have, n, more = installed_version("hyperframes"), node(), "sudo ./deploy/install.sh --with-studio"
    version = programs.node_version(n) if n else ""
    found = {"chrome": programs.chrome(Host.cfg), "ffmpeg": ffmpeg(), "ffprobe": ffprobe()}
    missing = [text for wrong, text in (
        (not hyperframes_js(), f"HyperFrames isn't installed ({more})"),
        (hyperframes_js() and have != HF_PIN, f"HyperFrames {have} is installed, {HF_PIN} is needed ({more})"),
        (not gsap_js(), f"GSAP isn't installed beside HyperFrames ({more})"),
        (not n, "Node.js isn't installed"),
        (n and not node_ok(version), f"HyperFrames needs Node 22 or newer (here: {version or 'unknown'})"),
        (not found["ffmpeg"], f"ffmpeg isn't installed ({more} brings it)"),
        (not found["ffprobe"], "ffprobe isn't installed (it comes with ffmpeg)"),
        (not found["chrome"], "Chrome or Chromium isn't installed (sudo ./deploy/install.sh --with-chromium)"),
        (not (Host.notes and os.path.isdir(Host.notes)), "the notes folder is missing")) if wrong]
    return {"ready": not missing, "problems": missing, "version": have, "pinned": HF_PIN, "node": version, "home": HOME,
            "chrome": bool(found["chrome"]), "ffmpeg": found["ffmpeg"], "ffprobe": found["ffprobe"]}


# A film's page is written by a brain, from a script that may rest on notes with other people's words in them. HyperFrames hands the page to its browser
# from this machine itself, so that is all the browser needs: everything else goes to a proxy that is not there, and a film can't load from the
# internet or the home network, or carry anything there (audit 2; before, it could).
NO_WAY_OUT = ("--proxy-server=http://127.0.0.1:9", "--force-webrtc-ip-handling-policy=disable_non_proxied_udp")


def film_browser(browser):
    """The browser a film is drawn in: a two-line script in the Studio's own folder that starts `browser` with NO_WAY_OUT. With video.fonts = web the
    browser may have to fetch a font, and where the script can't be written or run the browser itself is used, as before; both are said in the log."""
    if not browser or str(settings().get("fonts") or "").lower() == "web":
        return browser
    path = os.path.join(Host.state or HOME, "film-browser.sh")
    text = "#!/bin/sh\nexec " + shlex.quote(browser) + ' "$@" ' + " ".join(NO_WAY_OUT) + "\n"
    try:
        try:
            with open(path, encoding="utf-8") as f:
                same = f.read() == text
        except OSError:
            same = False
        if not same:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            fd = os.open(path + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o700)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(text)
            os.chmod(path + ".tmp", 0o700)
            os.replace(path + ".tmp", path)
        if os.access(path, os.X_OK):
            return path
    except OSError:
        pass
    sys.stderr.write("[studio] the film's browser could not be shut in (its starter can't be written or run here): it runs as it is\n")
    return browser


def env():
    """The surroundings HyperFrames runs in: Jarvis's bare ones (no keys, no proxy), everything that would use the network off, and told which
    browser and which ffmpeg to use. Without that it downloads a Chrome of its own."""
    own = "HYPERFRAMES_"
    e = languard.child_env({
        **{k: "1" for k in ("CI", "DO_NOT_TRACK", "HF_CLI_TELEMETRY_DISABLED")},
        **{own + k: "1" for k in ("NO_AUTO_INSTALL", "NO_OPTIONAL_INSTALL", "NO_TELEMETRY", "NO_UPDATE_CHECK", "SKIP_SKILLS")},
        **{own + k: os.path.join(Host.state or HOME, folder) for k, folder in (("CACHE_DIR", "cache"), ("CONFIG_DIR", "config"), ("FONT_CACHE_DIR", "fonts"))},
        # it compares two hidden tabs to find pictures it could leave out. A newer Chrome may stop drawing a hidden tab, and it waits for ever (2.0.5)
        "HF_STATIC_DEDUP": "false"})
    browser, probe_, maker = film_browser(programs.chrome(Host.cfg)), ffprobe(), ffmpeg()
    paths = {"CHROME": browser, "PUPPETEER_EXECUTABLE_PATH": browser, own + "BROWSER_PATH": browser, own + "FFMPEG_PATH": maker, own + "FFPROBE_PATH": probe_}
    e.update({k: v for k, v in paths.items() if v})
    e["PATH"] = os.pathsep.join([os.path.dirname(p) for p in (maker, node()) if p] + [e.get("PATH", "")])
    return e


# ================================================================ running HyperFrames
Ran = collections.namedtuple("Ran", "code out err")   # code 124: ended by us, and err says why


class _Progress:
    """HyperFrames writes a line "@hf-progress {...}" at every step. The same line again is not a step."""

    def __init__(self):
        self.line, self.at = "", time.monotonic()

    def read(self, stream, into):
        for line in stream:
            into.append(line)
            if line.startswith("@hf-progress") and line != self.line:
                self.line, self.at = line, time.monotonic()

    def __str__(self):
        try:
            d = json.loads(self.line.partition(" ")[2])
            how_far = f" {d['done']} of {d['total']}" if d.get("total") else ""
            return f"it had reached: {str(d.get('code') or '?').replace('_', ' ')[:40]}{how_far}, {d.get('pct')}%"
        except (ValueError, KeyError, TypeError, AttributeError):
            return "it had not started"


def hyperframes(args, folder, timeout=120, stall=None, started=None):
    """One command -> Ran. started(process): for whoever may want to cancel it.
    stall: seconds without a new step after which it counts as stuck. A slow machine that keeps moving is left alone until the timeout."""
    program, script = node(), hyperframes_js()
    if not program or not script:
        return Ran(127, "", "HyperFrames is not installed")
    languard.note_spawn(program, f"studio: hyperframes {args[0]}", "nothing: telemetry, updates and installs are off and the film uses fonts of this machine. With video.fonts = web "
                        "a font named in the film is fetched once from fonts.googleapis.com and fonts.gstatic.com")
    try:
        p = subprocess.Popen([program, script, *args], cwd=folder, env=env(), text=True, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except OSError as e:
        return Ran(126, "", f"it could not be started: {e}")
    if started:
        started(p)
    progress, out, err = _Progress(), [], []
    readers = [threading.Thread(target=progress.read, args=pair, daemon=True) for pair in ((p.stdout, out), (p.stderr, err))]
    for t in readers:
        t.start()
    began, why = time.monotonic(), ""
    while not why:
        try:
            p.wait(0.25)
            break
        except subprocess.TimeoutExpired:
            t = time.monotonic()
            if stall and t - progress.at > stall:
                why = f"stuck: nothing moved for {int(stall)} s ({progress})"
            elif t - began > timeout:
                why = f"too slow: not finished after {int(timeout)} s ({progress})"
    if why:
        p.kill()
        p.wait()
    for t in readers:
        t.join(5)
    return Ran(124, "", why) if why else Ran(p.returncode, "".join(out), "".join(err))


def _last_words(ran):
    """The last line that is not one of its own notes."""
    lines = [ln.strip() for ln in f"{ran.out}\n{ran.err}".splitlines()]
    return next((ln[:220] for ln in reversed(lines) if ln and not ln.startswith(("@hf-", "[INFO]"))), f"it ended with code {ran.code}")


# ================================================================ what was asked for
Order = collections.namedtuple("Order", "text shape seconds spoken source about days sort")
# text: the sentence. shape: wide, tall, square. source: order (nothing but the sentence), note, teardown, week. about: which note or teardown.
# days: how far back the week goes. sort: intro, ad, explainer, clip.

NUMBERS = {w: n for n, w in enumerate("zero one two three four five six seven eight nine ten".split())}
NUMBERS.update({w: 10 * n for n, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}, **{"fifteen": 15, "forty-five": 45})
NUMBERS_RE = "|".join(sorted(NUMBERS, key=len, reverse=True))


def _said(words):
    return re.compile(rf"\b(?:{words})\b").search


_tall = _said(r"9\s*(?:x|:|by)\s*16|ig|insta(?:gram)?|portrait|reels?|shorts?|stor(?:y|ies)|tik ?tok|vertical")
_square = _said(r"1\s*(?:x|:|by)\s*1|square")
_silent = _said(r"music only|no (?:narration|speech|talking|voice(?: ?over)?)|silent|text only|without (?:a |any |your )?(?:narration|voice)")
_told = _said(r"explain\w*|in your voice|narrat\w*|(?:speak|talk) over|voice[- ]?over|walk (?:me|them|us) through|your voice")
_teardown = _said(r"reverse[\s-]?engineer\w*|take(?:n)? apart|tear ?down|took apart")
_note = _said(r"from my (?:brain|galaxy|second brain|vault)|my notes?|(?:a|that|the) note")
_lately = _said(r"last week|past (?:\d+ |few )?days|recap|this (?:month|week)|today|what (?:i|we|you) (?:built|did|made|shipped|worked on)|yesterday")
_intro = _said(r"bumper|intro|logo|sting|teaser|title card")
_ad = _said(r"ad|advert|commercial|launch|promo|spot|trailer")
_explainer = _said(r"explain\w*|how it works|tutorial\w*|walk\w*")
_seconds = re.compile(rf"\b(\d{{1,3}}|{NUMBERS_RE})[\s-]*(?:s|secs?|seconds?)\b").search
_minutes = re.compile(r"\b(a|half a|one|two|three|\d{1,2})[\s-]*minutes?\b").search
_past_days = re.compile(r"\bpast (\d+) days\b").search


def _length(low, source):
    m = _minutes(low)
    if m:
        n = m.group(1)
        return 30 if n == "half a" else 60 * (int(n) if n.isdigit() else NUMBERS.get(n, 1))
    m = _seconds(low)
    if m:
        return int(m.group(1)) if m.group(1).isdigit() else NUMBERS[m.group(1)]
    return 10 if _intro(low) else 30 if source != "order" or _told(low) else 20


def _about(text):
    """"Turn my note on the garden plan into a vertical video" -> "the garden plan" """
    text = re.sub(r"\b(?:as|into) (?:an? )?(?:[\w-]+ ){0,5}?(?:ad|clip|explainer|promo|reel|short|video)\b.*$", "", text, flags=re.I)
    m = re.search(r"\b(?:about|called|for|from|named|of|on|titled)\s+(.+)$", text, re.I)
    about = re.sub(r"\s+(?:in|with) your voice.*$", "", m.group(1), flags=re.I) if m else ""
    about = re.sub(r"^(?:(?:last|latest|my|previous|recent|that|the|this) )*(?:notes?|tear ?down)\b(?: (?:about|of|on)\b)?", "", about.strip(), flags=re.I)
    return about.strip(" .,!?")


def read_order(text):
    text = (text or "").strip()
    low = text.lower()
    source = "teardown" if _teardown(low) else "note" if _note(low) else "week" if _lately(low) else "order"
    past = _past_days(low)
    days = min(60, max(1, int(past.group(1)))) if past else 1 if _said("today")(low) else 2 if _said("yesterday")(low) else 30 if _said("this month")(low) else 7
    always = {"always": True, "never": False}.get(str(settings().get("narrate") or "").lower())
    return Order(text=text, shape="square" if _square(low) else "tall" if _tall(low) else "wide", seconds=min(LONGEST, max(SHORTEST, _length(low, source))),
                 spoken=always if always is not None else not _silent(low), source=source, about=_about(text) if source in ("note", "teardown") else "", days=days,
                 sort="intro" if _intro(low) else "ad" if _ad(low) else "explainer" if source != "order" or _explainer(low) else "clip")


# ================================================================ the script
SCRIPT = """You write the voice-over scripts of short films. Answer with one JSON object and nothing else:
{"title": "two to five words", "look": "one line: three colours as hex, the character of the lettering, the world the film plays in", "lines": [{"say": "...", "show": "..."}, ...]}

say   one sentence that is spoken aloud: 16 words at most, everyday words, no emoji, no hashtags.
show  one line on what is seen meanwhile. Think of a picture and not of a slide: an object, a figure that arrives, a drawing that grows with the sentence, how it was
      and how it is now, or simply a few words set large. No lists, no rows of little cards, no icons in circles.

Use only what the material says. A price, a name or a number that is not in it does not exist. The last line is the thought people take home.
"""
NARRATOR = "The speaker talks to whoever is watching, calm and sure. No \"sir\", nothing about Jarvis or about how the film was made."
BUTLER = "The speaker is Jarvis himself, a courteous British butler with a dry sense of humour, telling his employer (\"sir\") what the two of them got done. Warm and brief, with one aside at most."


def json_in(text):
    """The first { to the last }, when that is JSON."""
    a, b = (text or "").find("{"), (text or "").rfind("}")
    try:
        return json.loads(text[a:b + 1]) if 0 <= a < b else None
    except ValueError:
        return None


def _one_line(value, most):
    return re.sub(r"\s+", " ", str(value or "")).strip()[:most]


_FILLER = set("a about an and clip create for from in into make me my of on please produce reel render second seconds short the turn video voice with your".split())


def _plain_script(order):
    """Without a brain the sentence itself is the film: one line, set large. Not much, but it is a film."""
    title = [w for w in re.findall(r"[a-z][a-z0-9'-]*", order.text.lower()) if w not in _FILLER][:4]
    return {"title": " ".join(title).title() or "Untitled", "look": "", "lines": [{"say": order.text[:120], "show": "the sentence, set large"}]}


def write_script(order, material=""):
    lines = min(14, max(2, round(order.seconds / 4.6)))
    ask = [f"The order: {order.text}", f"The material:\n{material}" if material else "",
           f"The film is about {order.seconds} seconds long. Write exactly {lines} lines, about {int(order.seconds * SPEECH)} spoken words in all.",
           "It is watched on a phone held upright, so the first line has to stop somebody who is scrolling." if order.shape == "tall" else "It is watched on a wide screen."]
    text, _error = Host.ask(SCRIPT + (BUTLER if order.source == "week" else NARRATOR), "\n\n".join(filter(None, ask)), 1400)
    got = json_in(text)
    written = got.get("lines") if isinstance(got, dict) else None
    script = [{"say": _one_line(ln.get("say"), 220), "show": _one_line(ln.get("show"), 220)} if isinstance(ln, dict) else {"say": _one_line(ln, 220), "show": ""}
              for ln in (written if isinstance(written, list) else [])[:16]]
    script = [ln for ln in script if ln["say"]]
    if not script:
        return _plain_script(order)
    return {"title": _one_line(re.sub(r"[^\w\s'&-]", "", str(got.get("title") or "")), 48) or "Untitled", "look": _one_line(got.get("look"), 300), "lines": script}


# ================================================================ sound
def _quietly(command, seconds):
    """ffmpeg or ffprobe on files of this machine -> what it printed, or None. The files are ours, and "file" is the only thing they may open."""
    try:
        r = subprocess.run(command, capture_output=True, text=True, timeout=seconds, env=languard.child_env())
        return r.stdout if r.returncode == 0 else None
    except (OSError, TypeError, subprocess.SubprocessError):
        return None


def measure(path):
    """{duration, width, height, codec} of a film or a sound; {} when it cannot be read."""
    if not ffprobe() or not os.path.isfile(path):
        return {}
    try:
        d = json.loads(_quietly([ffprobe(), "-v", "error", "-protocol_whitelist", "file", "-of", "json", "-show_entries", "stream=codec_name,height,width:format=duration", path], 30))
        picture = next((s for s in d.get("streams") or [] if s.get("width")), None)
        return dict({"duration": float((d.get("format") or {}).get("duration") or 0)},
                    **({"width": picture["width"], "height": picture["height"], "codec": picture.get("codec_name")} if picture else {}))
    except (ValueError, TypeError, AttributeError):
        return {}


def make_music(seconds, path):
    """Three soft notes far in the background, made here out of nothing: no recording, so nobody's rights."""
    if not ffmpeg() or not settings().get("bed", True):
        return False
    seconds = max(2.0, float(seconds))
    notes = [98.0, 146.83, 220.0]                     # G, D, A: two open fifths, neither happy nor sad
    sources = [x for hz in notes for x in ("-f", "lavfi", "-i", f"sine=frequency={hz}:duration={seconds:.2f}")]
    mix = f"amix=inputs={len(notes)}:normalize=0,lowpass=f=480,tremolo=f=0.12:d=0.3,volume=0.05,afade=t=in:d=2,afade=t=out:st={max(0.0, seconds - 2.5):.2f}:d=2.5"
    done = _quietly([ffmpeg(), "-v", "error", "-y", "-protocol_whitelist", "file", *sources, "-filter_complex", mix, "-ac", "2", "-ar", "44100", "-c:a", "pcm_s16le", path], 60)
    return done is not None and os.path.isfile(path)


def poster(film, picture, at):
    done = _quietly([ffmpeg(), "-v", "error", "-y", "-protocol_whitelist", "file", "-ss", f"{at:.2f}", "-i", film, "-frames:v", "1", "-q:v", "3", picture], 60)
    return done is not None and os.path.isfile(picture)


# ================================================================ the page the film is drawn on
WEB_FONTS = ["Archivo Black", "EB Garamond", "IBM Plex Mono", "Inter", "JetBrains Mono", "Lato", "League Gothic", "Montserrat", "Nunito", "Open Sans", "Oswald", "Outfit", "Playfair Display",
             "Poppins", "Roboto", "Source Code Pro", "Space Mono"]      # the ones HyperFrames knows where to fetch


def fonts():
    return WEB_FONTS if str(settings().get("fonts") or "").lower() == "web" else Host.fonts()


PAGE = """<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8">
    <script src="@GSAP@"></script>
    <title>@TITLE@</title>
    <style>
      html, body, h1 { margin: 0; }
      body { background: #10141a; width: @W@px; height: @H@px; overflow: hidden; }
      #root { position: relative; width: 100%; height: 100%; color: #f5f2ea; font-family: @FONT@; }
      #root > .clip { position: absolute; inset: 0; }
      h1 { position: absolute; left: 8%; right: 8%; top: 40%; font-size: @BIG@px; line-height: 1.1; }
    </style>
  </head>
  <body>
    <div id="root" data-composition-id="main" data-start="0" data-duration="@LONG@" data-width="@W@" data-height="@H@" data-fps="@FPS@">
      <!-- the scenes: one .clip for each line of the script, in place of this one -->
      <div id="opening" class="clip" data-start="0" data-duration="@LONG@" data-track-index="1"><h1 id="opening-title">@TITLE@</h1></div>
      <!-- the sound: leave it as it is, everything else follows it -->
@SOUND@
    </div>
    <script>
      const film = gsap.timeline({ paused: true });
      film.fromTo("#opening-title", { opacity: 0, y: 24 }, { opacity: 1, y: 0, duration: 0.4, ease: "power3.out" }, 0.2);
      window.__timelines["main"] = film;
      film.seek(0);
    </script>
  </body>
</html>
"""


def _sound(name, src, start, long, track, volume, more=""):
    return (f'      <audio id="{name}" class="clip" src="{src}" data-start="{start:.2f}" data-duration="{long:.2f}" data-track-index="{track}" data-volume="{volume}"{more}></audio>')


def prepare_page(folder, title, width, height, fps, seconds, spoken=(), music=None):
    """index.html with everything fixed that must not move (length, shape, sound), and what it needs beside it."""
    os.makedirs(folder, exist_ok=True)
    if gsap_js():
        shutil.copyfile(gsap_js(), os.path.join(folder, GSAP))
    with open(os.path.join(folder, "hyperframes.json"), "w", encoding="utf-8") as f:
        json.dump({"paths": {"components": "compositions/components", "blocks": "compositions", "assets": "assets"}, "media": {"autoProxy": True}}, f)
    sound = [_sound(f"voice-{n}", c["file"], c["start"], c["dur"], 8, 1) for n, c in enumerate(spoken, 1)]
    if music:
        sound.append(_sound("music", music, 0, seconds, 9, 0.55, ' data-fade-in="1.5" data-fade-out="2"'))
    first = (fonts() or [""])[0]
    fill = {"TITLE": html_.escape(title), "GSAP": GSAP, "W": width, "H": height, "FPS": fps, "LONG": f"{seconds:.2f}", "BIG": int(height * 0.07), "SOUND": "\n".join(sound),
            "FONT": f"'{first}', sans-serif" if first else "sans-serif"}
    with open(os.path.join(folder, "index.html"), "w", encoding="utf-8") as f:
        f.write(re.sub(r"@([A-Z]+)@", lambda m: str(fill[m.group(1)]), PAGE))


# ================================================================ the editor's instructions
EDITOR = """You are the EDITOR: you draw a short film for the user, from beginning to end. First print 'STAGE: WRITE'.

THE FILM: "@ORDER@"
Title: @TITLE@. @W@ x @H@ pixels, @FPS@ pictures a second, exactly @LONG@ seconds.
@LOOK@

@SCRIPT@
YOUR FILE is index.html in the current directory. The frame of the film is there already: the root element with its size and length, and the sound. The sound decides when things happen, so
every <audio> tag and the root's data-duration stay exactly as they are. Put your film in place of the opening scene. Everything goes into index.html (one css or js file beside it is
allowed, sub-compositions and folders are not).

HOW THE RENDERER WORKS. It sets the clock to a moment, takes a picture, and goes on to the next one. So each picture may depend on that moment and on nothing else:
- One paused GSAP timeline holds all movement. When it is complete: window.__timelines["main"] = film; film.seek(0). Never play it.
- Give every tween its absolute time as the third argument, and use fromTo, not from.
- Not allowed: Date.now(), Math.random() without a seed, timers, requestAnimationFrame, fetch, CSS animations and transitions, repeat: -1.
- A scene is an element with class="clip", data-start and data-duration (seconds). It is on the screen from start to start + duration, so whatever has to arrive arrives before that. What lies in
  front is decided by z-index; data-track-index is only a lane.
- Move what is inside a clip. Leave the clip itself alone (its opacity may change), and never animate display, visibility or autoAlpha.
- Animate x, y, scale and rotation, not left, top, width or height, and don't put a CSS transform on something GSAP moves.
- Don't touch sound: no play(), pause() or seeking, no new <audio>, none moved.
- Nothing comes from the network, and there are no pictures or videos to use: draw with CSS, SVG, HTML, canvas (synchronously) or your own WebGL. The only library is the gsap.min.js that is
  linked already. No emoji as pictures, and nobody's logo.
- Fonts that exist here: @FONTS@. No @font-face, no linked fonts.
- Everything stays inside the frame, long text wraps, and no lettering is smaller than 28 px. @SAFE@

WHAT MAKES IT GOOD:
- Show what the line says, as a picture: an object, a number that arrives, a drawing that gains a piece with every thought, before and after, or a few words set large (4 to 9 % of the height, one of
  them in the accent colour). Show each thing when the voice comes to it, not before.
- Things arrive in 0.3 to 0.6 seconds and settle gently (expo.out, power4.out). They leave in about half that time, gathering speed (power3.in). Let the next one start while the last is still settling.
  Words of a line follow each other by 60 to 120 ms.
- What has arrived stands still until it goes. No floating, no breathing, no bouncing letters.
- Give scenes different entrances, and let one grow out of the other where you can: a shape becomes the next place, a colour fills the screen. Straight cuts for a third of them at most.
- It should not look like slides: no lists, no icons in circles, no rows of cards. A background that changes slowly is welcome.
- The first picture already shows something, and the last line stays for two seconds or more. @TALL@

You may read about the format here: @REFS@

You have about eight minutes. Think the whole film through, then write index.html once, complete. Print 'STAGE: CHECK' and read the file once from top to bottom: ids are unique, every tween finds its
element, every clip ends within the film, nothing from the list above slipped in. Repair what is wrong and stop there; the checker and the renderer run without you, and real mistakes come back to you.
Don't ask questions. Your last message is one line: the title, and what is seen.
"""
TALL = "It is watched upright on a phone: nothing in the top 170 px, words and subject between 170 and 1330 px, only background below that. Letters a third larger than usual, five words at a time at most, "\
       "the first line readable in the very first picture, and something new every 2 to 4 seconds."
REPAIR = """The checker found mistakes in index.html in the current directory:
@ERRORS@

Repair each of them in the file. The rules are the same as before: the <audio> tags and the root's data-duration stay as they are, and nothing comes from the network. Print 'STAGE: CHECK' while you
look it over again, and stop when it is done. Your last message is one line on what you repaired.
"""


def refs():
    """HyperFrames' own notes on its format, for an editor that can read files. video_link.py puts copies where its editor may look."""
    return "nothing here, go by the rules above"


def editors_orders(order, script, spoken, seconds, fps):
    if spoken:
        plan = ["THE SCRIPT. The voice says each line at its time; what belongs to it is seen in just that time:"]
        plan += [f'  {n}. {c["start"]:.2f} to {c["end"]:.2f} s: "{c["say"]}"  Seen: {c["show"] or "the sentence, set large"}' for n, c in enumerate(spoken, 1)]
        plan.append(f"  Nobody speaks before {BEFORE:.1f} s and after {spoken[-1]['end']:.2f} s: a quiet first picture, and a last one that stays.")
    else:
        plan, each = ["THE SCRIPT. Nobody speaks, so the lines are read: ten words at a time at most, each for half a second and 0.3 seconds a word."], max(2.0, (seconds - 1.0) / len(script["lines"]))
        for n, ln in enumerate(script["lines"]):
            at = 0.4 + n * each
            plan.append(f'  {n + 1}. {at:.1f} to {min(seconds, at + each):.1f} s: "{ln["say"]}"  Seen: {ln["show"]}')
    w, h = SHAPES[order.shape]
    fill = {"ORDER": order.text.replace('"', "'"), "TITLE": script["title"], "W": w, "H": h, "FPS": fps, "LONG": f"{seconds:.2f}", "SCRIPT": "\n".join(plan) + "\n", "REFS": refs(),
            "LOOK": f"The look: {script['look']}" if script["look"] else "The look is yours to choose: one set of colours, one typeface for the large words.",
            "FONTS": ", ".join(fonts()) or "only the general ones (sans-serif, serif, monospace)", "SAFE": "" if order.shape == "tall" else "Keep words within the middle 80 %.", "TALL": TALL if order.shape == "tall" else ""}
    return re.sub(r"@([A-Z]+)@", lambda m: str(fill[m.group(1)]), EDITOR)


# ================================================================ checking and rendering
def check(folder, started=None):
    """-> {ok, errors, warnings, seconds, answered}. The errors are sentences an editor can work with."""
    began = time.monotonic()
    ran = hyperframes(["check", "--json", "--no-contrast", "--timeout", "20000"], folder, timeout=240, started=started)
    report = json_in(ran.out)
    findings = [dict(f, part=part) for part in ("lint", "runtime", "layout") for f in ((report or {}).get(part) or {}).get("findings") or []]
    errors = []
    for f in findings:
        if str(f.get("severity")).lower() != "error":
            continue
        where, repair = ":".join(str(f[k]) for k in ("sourceFile", "selector") if f.get(k)), str(f.get("fix") or f.get("suggestion") or "")[:160]
        text = f"{f.get('code') or f['part']}: {str(f.get('message') or f.get('code') or '')[:200]}" + (f" ({where})" if where else "") + (f" Try: {repair}" if repair else "")
        if text not in errors:
            errors.append(text)
    if report is None:
        errors = ["the checker gave no answer: " + _last_words(ran)]
    return {"ok": not errors, "errors": errors[:14], "warnings": sum(str(f.get("severity")).lower() == "warning" for f in findings), "seconds": round(time.monotonic() - began, 1), "answered": report is not None}


def render(folder, film, fps, quality=None, timeout=900, stall=180, started=None):
    """-> {ok, seconds, error}"""
    began = time.monotonic()
    os.makedirs(os.path.dirname(film), exist_ok=True)
    ran = hyperframes(["render", "--quality", quality or str(settings().get("quality") or "looks"), "--fps", str(int(fps)), "-o", film], folder, timeout=timeout, stall=stall, started=started)
    ok = ran.code == 0 and os.path.isfile(film) and os.path.getsize(film) > 1000
    return {"ok": ok, "seconds": round(time.monotonic() - began, 1), "error": "" if ok else _last_words(ran)}


# ================================================================ one film
class Cancelled(Exception):
    """Somebody pressed Cancel."""


class Failed(Exception):
    """It cannot go on; the text says why."""


class Film:
    """A mission of the kind "video". desk is the missions' board (missions_link.py) and the editor: get, mdir, emit, fail, finish, edit, keep, announce."""

    def __init__(self, mid, desk):
        self.mid, self.desk, self.mission = mid, desk, desk.get(mid)
        self.folder = os.path.join(desk.mdir(mid), "app")
        self.fps = int(settings().get("fps") or 30)
        self.spoken, self.voice, self.repaired = [], "", 0

    def tell(self, kind, text, who="JARVIS"):
        self.desk.emit(self.mid, who, kind, text)

    def started(self, process):
        self.mission.setdefault("procs", []).append(process)             # Cancel ends whatever is in this list

    def go_on(self):
        if self.mission.get("cancelled") or self.mission.get("status") == "cancelled":
            raise Cancelled

    def make(self):
        try:
            ready = diag()
            if not ready["ready"]:
                raise Failed("the studio isn't ready, sir: " + "; ".join(ready["problems"])[:160])
            self.tell("stage", "SCRIPT")
            self.script()
            self.speak()
            self.page()
            self.write()
            self.check()
            self.render()
            self.deliver()
        except Cancelled:
            pass
        except Failed as e:
            self.desk.fail(self.mid, str(e))

    def script(self):
        o = self.order = read_order(self.mission["brief"])
        self.size = SHAPES[o.shape]
        self.tell("read", f"{o.sort}, {self.size[0]}x{self.size[1]}, about {o.seconds} s, {'narrated' if o.spoken else 'silent'}")
        text, name = Host.material(o) if o.source != "order" else ("", "")
        if text:
            self.tell("read", f"told from: {name or o.source}"[:80])
        elif o.source != "order":
            self.tell("error", f"I found no {'log of these days' if o.source == 'week' else o.source} for it, so your sentence has to do")
        self.lines = write_script(o, text[:MATERIAL])
        self.tell("say", f"{self.lines['title']}: {len(self.lines['lines'])} lines")

    def speak(self):
        """One sound file per line, one after the other. A film whose voice breaks off is worse than a silent one, so it is all of them or none."""
        self.seconds = float(self.order.seconds)
        if not self.order.spoken:
            return
        sounds, at, clips = os.path.join(self.folder, "assets"), BEFORE, []
        os.makedirs(sounds, exist_ok=True)
        for n, line in enumerate(self.lines["lines"], 1):
            self.go_on()
            sound, error, kind = Host.speak(line["say"])
            if not sound:
                self.tell("error", f"the voice failed at line {n} ({str(error)[:60]}), so it will be a silent film")
                return
            name = f"voice-{n:02d}.{'wav' if 'wav' in (kind or '') else 'mp3'}"
            with open(os.path.join(sounds, name), "wb") as f:
                f.write(sound)
            long = measure(os.path.join(sounds, name)).get("duration") or max(1.2, len(line["say"].split()) / SPEECH)
            clips.append({"file": f"assets/{name}", "start": round(at, 2), "dur": round(long, 2), "end": round(at + long, 2), **line})
            at += long + BETWEEN
        self.spoken, self.voice, self.seconds = clips, Host.voice_name(), at - BETWEEN + AFTER
        self.tell("tool", f"{len(clips)} lines spoken ({self.voice or 'voice'}), {self.seconds:.1f} s")

    def page(self):
        self.seconds = round(min(LONGEST + 30.0, max(SHORTEST, self.seconds)), 2)
        music = "assets/music.wav"
        os.makedirs(os.path.join(self.folder, "assets"), exist_ok=True)
        if not make_music(self.seconds, os.path.join(self.folder, music)):
            music = None
        prepare_page(self.folder, self.lines["title"], *self.size, self.fps, self.seconds, self.spoken, music)

    def edit(self, orders, seconds, repair=False):
        began = []

        def on_write(kind, _what):
            if kind == "write" and not began and not repair:
                began.append(True)
                self.tell("stage", "WRITE", "EDITOR")
        _said_, error = self.desk.edit(self.mid, orders, self.folder, seconds, on_write, repair)
        self.go_on()
        return error

    def write(self):
        error = self.edit(editors_orders(self.order, self.lines, self.spoken, self.seconds, self.fps), 900)
        if not os.path.isfile(os.path.join(self.folder, "index.html")):
            raise Failed(error or "the editor left no film behind, sir")

    def check(self):
        self.tell("stage", "CHECK")
        self.tell("read", "looking for mistakes…")
        r = check(self.folder, self.started)
        self.go_on()
        if r["errors"] and r["answered"]:
            before = len(r["errors"])
            self.tell("error", f"{before} mistake{'' if before == 1 else 's'}, back to the editor")
            for e in r["errors"][:4]:
                self.tell("error", e[:120])
            self.edit(REPAIR.replace("@ERRORS@", "\n".join(f"- {e}" for e in r["errors"][:12])), 420, repair=True)
            r = check(self.folder, self.started)
            self.go_on()
            self.repaired = max(0, before - len(r["errors"]))
        left, small = len(r["errors"]), r["warnings"]
        self.tell("done" if r["ok"] else "error", ("no mistakes" if r["ok"] else f"{left} left, rendering it all the same") + (f" ({small} warning{'' if small == 1 else 's'})" if small else ""))
        self.checked = r

    def render(self):
        self.tell("stage", "RENDER")
        self.tell("tool", f"{self.size[0]}x{self.size[1]}, {self.fps} pictures a second…")
        self.film, self.poster = (os.path.join(self.folder, "renders", name) for name in ("video.mp4", "poster.jpg"))
        r = render(self.folder, self.film, self.fps, started=self.started)
        self.go_on()
        if not r["ok"]:
            raise Failed("the render failed, sir: " + r["error"][:140])
        self.facts = measure(self.film)
        long = self.facts.get("duration") or 0.0
        self.tell("done", f"rendered in {r['seconds']:.0f} s: {long:.1f} s of film")
        if not poster(self.film, self.poster, min(1.0, max(0.2, long / 3))):
            self.poster = None

    def deliver(self):
        kept, mid, title, r = self.desk.keep(self), self.mid, self.lines["title"], self.checked
        card = {"id": mid, "brief": self.mission["brief"], "title": title, "note": kept["label"], "url": f"/video/file/{mid}", "poster": f"/video/poster/{mid}" if self.poster else None,
                "duration": float(self.facts.get("duration") or 0), "width": self.facts.get("width"), "height": self.facts.get("height"), "path": kept["path"], "downloads": None, "rel": kept["rel"],
                "ts": int(time.time()), "ok": r["ok"], "narrated": bool(self.spoken), "voice": self.voice}
        with open(os.path.join(self.desk.mdir(mid), "video.json"), "w", encoding="utf-8") as f:
            json.dump(card, f)
        words = self.desk.announce(f"A film the user asked for is finished: \"{title}\", {card['duration']:.0f} seconds, {'upright' if self.order.shape == 'tall' else self.order.shape}"
                                   f"{', spoken in your voice' if self.spoken else ''}. {'The checker found nothing wrong.' if r['ok'] else 'The checker still complains about ' + str(len(r['errors'])) + ' things.'} It is filed "
                                   "with their notes and can be played on the page. Say so in ONE short, dry sentence with its title in it.", f"Your film is ready, sir: {title}.")
        self.desk.finish(mid, dict(card, summary=words, label=kept["label"], concept=kept["concept"], idx=kept["idx"], anchor_idx=kept["anchor_idx"],
                                   test={"ok": r["ok"], "errors": r["errors"], "warnings": r["warnings"], "fixed": self.repaired}), words)


# ================================================================ the films there are
def films():
    """Every finished film that is still there, the newest first: video.json in its mission's folder."""
    found = []
    try:
        missions = os.listdir(Host.missions or "")
    except OSError:
        return found
    for mid in missions:
        try:
            with open(os.path.join(Host.missions, mid, "video.json"), encoding="utf-8") as f:
                card = dict(json.load(f), id=mid)
            if os.path.isfile(card.get("path") or ""):
                found.append(card)
        except (OSError, ValueError, TypeError):
            pass
    return sorted(found, key=lambda c: c.get("ts") or 0, reverse=True)


_SMALL_TALK = set("a ad again ahead an and bring built clip created cut film finished go he it jarvis just last latest made me movie my new newest now one open play please produced promo pull recently "
                  "reel rendered run short show that the this trailer up video watch you".split())


def pick(words=None, mid=None):
    """"Play the bakery ad you made" -> the film with most of these words in its title, its order or its note; the newest when none has any."""
    all_ = films()
    if mid:
        return next((c for c in all_ if c["id"] == mid), None)
    wanted = [w for w in re.findall(r"[a-z0-9]+", (words or "").lower()) if w not in _SMALL_TALK]
    hits = [sum(w in f"{c.get('title')} {c.get('brief')} {c.get('note')}".lower() for w in wanted) for c in all_]
    return all_[hits.index(max(hits))] if all_ else None


# ================================================================ the test film
def smoke(seconds=1.5):
    """A tiny silent film, really checked and really rendered: for the installer and for preflight. -> {ok, problems, check_s, render_s, duration, took_s}"""
    began, result = time.monotonic(), {"ok": False, "problems": [], "check_s": None, "render_s": None, "duration": None}
    ready = diag()
    if not ready["ready"]:
        return dict(result, problems=ready["problems"])

    def problem():
        with tempfile.TemporaryDirectory(prefix="jarvis-video-smoke-", ignore_cleanup_errors=True) as folder:
            film = os.path.join(folder, "renders", "smoke.mp4")
            prepare_page(folder, "Test film", 640, 360, 30, float(seconds))
            c = check(folder)
            result["check_s"] = c["seconds"]
            if not c["ok"]:
                return "check: " + "; ".join(c["errors"])[:200]
            r = render(folder, film, 30, quality="draft", timeout=600, stall=90)
            result["render_s"] = r["seconds"]
            if not r["ok"]:
                return "render: " + r["error"]
            result["duration"] = measure(film).get("duration")
            return "" if abs((result["duration"] or 0) - seconds) <= 0.25 else f"it is {result['duration']} s long and should be {seconds:.1f} s"
    wrong = problem()
    return dict(result, ok=not wrong, problems=[wrong] if wrong else [], took_s=round(time.monotonic() - began, 1))
