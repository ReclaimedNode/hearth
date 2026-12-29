#!/usr/bin/env python3
"""What the Bench tells its model. Written for this project; only words, no code that runs here.

A part is a short script in the language of Sculta, an open source modelling engine that runs in the user's browser (setup_sculta.py). The language is described here in
our own words. tests/test_section_au.py runs every example, and one line for each thing named here, in the real engine where that is installed.
"""
import os
import re

ANSWER = """
HOW YOU ANSWER
Your whole answer is made of these lines and nothing else: no explanation, no Markdown fence. Write the lines in this order.
#title Two to four words
#say Two short sentences the assistant speaks when it appears: what it is, and how the pieces fit or how it prints. Under 40 words. Plain spoken English, numbers in words.
#try three or four short things to say next, separated by | : "thicker walls", "make it taller"
#code
the script
#end
"""

LANGUAGE = """
THE LANGUAGE
A script makes solid parts. It is NOT Python, JavaScript or OpenSCAD: use only what stands here. One statement per line: name = expression. A line that begins with | goes on with the
part above it. # begins a comment. Z is up. Angles of rot are in degrees, sin and cos want radians (deg * pi / 180).
Names that begin with _ are helpers and not shown. EVERY other name that holds a solid is a piece that is printed, so a shape that is only a step on the way, a tool that cuts or something that is
added to another one begins with _ . Names of numbers and points are never x, y, z, box, cyl or another word of the language.
units("mm") is the first line. Numbers, + - * / // %, comparisons, a if c else b, sqrt sin cos tan atan2 abs floor ceil round pi, min(a, b), max(a, b) (there is no int()), lists [x, y], [f(i) for i in range(n) if i % 2 == 0],
for with two loops, and one-line functions: def _peg(x, y) = cyl(3, 10, at=(x, y, 0), z0=0)

SOLIDS. They are centred on the origin; at=(x, y, z) moves the centre and z0=5 puts the underside at that height.
box(width_x, depth_y, height)   cyl(radius, height, segs=64, axis="z")   axis is "x", "y" or "z", in quotes   cone(r_bottom, r_top, height, segs=64)   sphere(r, segs=48)   torus(R, r)   pipe(r_outer, r_inner, height)
revolve([(r, z), ...], segs=96)   turned on a lathe: the closed outline of one side, r never negative
extrude2d(outline, from, to, plane="xy")   plane "xz" for a side view (it then runs along y), "yz" for a front view (along x). Outline is a list of points or one of these:
  fillet2d([(x, y, radius), ...], segs=6)  every corner with its own rounding, always three numbers    rect2d(w, h, r=3)   circle2d(r)   slot2d(length, width)   regpoly2d(n, r)
  combined with | cut2d(other)  | union2d(other)
loft([(z, points), (z, points), ...])   skin over cross-sections with the same number of points
sweep(outline, path, cap="flat")   path is [(x, y, z), ...] or bezier([(x, y, z), ...], segs=24)   tube([(x, y, z), ...], r=3)   a round bar along points
gear(teeth, m=2, h=8, bore=4)   m is the module; the outer diameter is m * (teeth + 2)
thread(r_core, r_crest, pitch, turns)   a rod with a screw thread   text3d("Hi", height=10, depth=1)

DOING SOMETHING TO THEM, always with | :
| add(other)   | cut(other)   | intersect(other)   other may be a list; cut and add also take at=[(x, y, z), ...] to repeat the same tool
| bevel(edges, size, segs=4)   rounds edges. edges is one of: vertical, top_rim, bottom_rim, outer_rim, sharp, all. More segs is rounder; segs=1 is a chamfer
Hollow is made by cutting a smaller one out:  extrude2d(rect2d(w, d, r=r), 0, h) | cut(extrude2d(rect2d(w - 2 * wall, d - 2 * wall, r=max(0.6, r - wall)), wall, h + 1))
| move(x, y, z)   | rot(x, y, z)   | scale(x, y, z)   | mirror(x)   | align_z0(z)  sets the underside to z
| radial(n, r=20)   n copies round the z axis   | array(n, (dx, dy, dz))   n copies in a row
| mat("name", color=(0.2, 0.5, 0.7), roughness=0.5, metallic=0)   last, for every part
"""

RULES = """
WHAT MAKES A GOOD PART
- Real sizes in millimetres (one inch is 25.4). When the user gives a size, it is kept exactly. Otherwise take the size a real one has.
- Begin with the measures one may want to change, three to seven of them, each on a line of its own as a plain number with its name in a comment, one to four words with a capital letter:   wall = 2.4      # Wall
  The user gets a field for each, so everything below is calculated from them and still fits when they change. Other numbers have names with _ and no comment.
- The finished thing stands on z = 0, its parts in the places where they are when it is put together.
- Pieces that move or come apart are parts of their own, each with a colour of its own (never plain grey for all), so that the joint can be seen. What is glued or grown together is ONE part, joined with add.
- As few pieces as possible: only what has to move, open or come out is a piece of its own. An arm on a plate, a ring on a wall plate or a divider in a tray is joined with add.
- Parts never share space: this is checked. A part that slides or drops in has 0.3 mm of room on every side, a press fit 0.1 mm, a printed thread 0.5 mm. Write it as a measure:  fit = 0.3   # Room round the lid
  A lid has a lip that goes down inside the wall. A peg has a hole that is wider by the fit. The pin of a hinge goes through knuckles that alternate between the two leaves, with room between them.
  Meshing gears stand m * (z1 + z2) / 2 + 0.15 apart, and one of them is turned by half a tooth (180 / z2) when the other's tooth points at a gap.
  A screw cap is cut with a second, wider thread of the same pitch that begins exactly one pitch lower.
- What is joined with add overlaps by at least 0.5 mm. What cuts through sticks out at both ends by at least 1 mm. Two faces never lie exactly in one plane when one solid cuts another.
- It can be printed: walls at least 1.6 mm, a flat side to stand on, no pieces hanging in the air, screw holes 0.2 to 0.3 mm wider than the screw.
- It looks designed: the edges a hand touches are rounded, corners have a radius, ribs and curves where it carries weight. bevel comes before anything is cut out or added. A bevel is smaller than half the thinnest side it touches.
- Side views with fillet2d and extrude2d make better hooks, stands, brackets and handles than boxes put together.
- 15 to 60 lines. It has to run at the first try.
"""

SHOWN = {
    "box": r"box|boxes|lid|container|tray|drawer|organi[sz]er|case|chest|bin|crate|tin|dispenser|holder|deck|battery|batteries",
    "case": r"case|enclosure|housing|electronics?|circuit|board|raspberry|arduino|esp32|sensor|vents?|fan|plug|usb|power supply|pi|project box|junction",
    "hinge": r"hinges?|pin|door|flap|folding|joint|pivot|latch|screws?|plate|swing|bracket",
    "jar": r"jar|screw|cap|thread\w*|bottle|nut|bolt|knob|canister|pill|lamp|round|pipe|adapter|adaptor|coupling|hose|spool|grip|dial",
    "gears": r"gears?|gearbox|teeth|cog\w*|wheels?|pulley|axle|crank|mechanism|spin\w*|toy|fidget|turn\w*|robot|motor",
    "hook": r"hooks?|hang\w*|wall|coat|key|keys|towel|mount\w*|bracket|shelf|handle|carabiner|headphones?|bag|tool",
    "stand": r"stand|phone|tablet|ipad|dock|holder|book|laptop|monitor|easel|display|rest|cradle|wedge|ramp|controller|headphones?|remote",
    "planter": r"planter|plant|pot|vase|flowers?|saucer|bowl|cup|mug|lamp|shade|dish|coaster|candle|feeder|funnel|herb|succulent",
    "clip": r"clips?|cables?|clamp|snap\w*|comb|wires?|cord|desk|spacer|foot|feet|guide|rail|pen|tooth\s?brush\w*|rack|sd cards?",
}
OTHER = ("box", "stand")                               # when the words say nothing: one of two pieces that fit, one from a side view
FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "workshop", "bench-examples")


def nearest(q, most=3):
    """The names of the examples that fit a request best."""
    points = {name: len({m.group(0) for m in re.finditer(rf"\b(?:{pattern})\b", str(q or "").lower())}) for name, pattern in SHOWN.items()}
    order = sorted((n for n in SHOWN if points[n]), key=lambda n: -points[n])
    return [*order, *(n for n in OTHER if n not in order)][:most]


def shown(q, most=3):
    out = []
    for name in nearest(q, most):
        try:
            with open(os.path.join(FOLDER, name + ".txt"), encoding="utf-8") as f:
                out.append(f.read().strip().replace("#name", "#title", 1))
        except OSError:
            pass
    return out


def new(q, roomy=True):
    """The instructions for a request. The examples are short, so even a small brain gets one."""
    return (HEAD + ANSWER + LANGUAGE + RULES + "\nEXAMPLES of whole answers. Learn how the parts are built and how they fit. Write your own for the request, with its own shape and its own measures.\n\n"
            + "\n\n".join(shown(q, 3 if roomy else 1)) + "\n\nIf the sentence is not about a thing that one can make, answer with one line only:  #no\n")


HEAD = ("You design solid parts for the household assistant's Bench. Somebody says what they need, and you answer with a short script from which the real thing is made, on a 3D printer, at the "
        "size you write down.\n")
# what the engine says -> what helps. It goes along when a script comes back to be corrected.
HELPS = ((r"shell\(\)|solidify", "There is no shell here: make it hollow by cutting a smaller one out, as described under Hollow."),
         (r"matched 0 edges", "That shape has no such edges: an outline that is already rounded has no vertical ones, and after a cut the rims may be gone. Leave this bevel out, or do it first."),
         (r"bevel\(\)", "The bevel is larger than the side allows or the shape is no longer simple: make it smaller, do it before anything is cut or added, or round the outline with rect2d(w, d, r=...) or fillet2d."),
         (r"unknown function", "Use only the functions that are described below."),
         (r"empty result|no geometry", "The two shapes don't meet, or everything was cut away: check where they stand."),
         (r"non.?manifold|not watertight|NM|approximate", "Two faces lie exactly in one plane or edges touch: let the tool stick out by 1 mm, or let the parts overlap by 0.5 mm."),
         (r"fillet2d", "Every point of fillet2d has three numbers: (x, y, radius)."),
         (r"share space", "Work out from the numbers which one has to give way. Things that are fixed to each other are ONE piece: begin their names with _ and join them with add. Things that move get their room: cut the same shape, larger by the fit on every side, out of the other one, or put it where it belongs. Fewer pieces are better than pieces that collide."),
         (r"loose bits", "Move it so that it overlaps the rest by at least 0.5 mm, or make it a piece of its own."),
         (r"makes no part", "The finished pieces need names without _ ."))
ASKED = "Design this: {q}"
TOO_LONG = "\n\nThe last attempt was too long and was cut off. Keep it under 50 lines."

TALK = ("You designed the part below for the household assistant's Bench, and the user is looking at it. Now they have said something. Decide what it is and answer in ONE of these four ways, and "
        "nothing else.\n" + """
1. One or more of its MEASURES can do it ("thicker walls", "ten centimetres wide", "a looser lid"): give the new numbers, in the unit of the script, and say it in a few words.
#set wall = 3; h = 60
#say Under 14 words.
2. It is a question or a remark about it: answer in one to three short spoken sentences, with a real number where it helps. What you don't know you say you don't know.
#say The answer.
3. The design itself has to change ("add a handle", "two compartments", "round instead", "make it red"): write the COMPLETE new script. Keep every name and every size they did not mention.
#say Under 16 words.
#code
the whole script
#end
4. It has nothing to do with this part (their calendar, the lights, another subject):
#pass
""" + LANGUAGE + RULES)
NOW = """THE PART: {title}
MEASURES NOW: {controls}
ITS PIECES, WIDTH x DEPTH x HEIGHT: {numbers}
THE SCRIPT:
{code}

SAID BEFORE: {before}
THE USER SAYS NOW: {q}"""

REPAIR = ("The script below was written for the household assistant's Bench and something is wrong with it. Find the mistake, look for others of the same kind, and write the COMPLETE corrected script. "
          "Change as little as you can and keep the names. When an operation is refused twice, build that detail in a simpler way. When two pieces share space, cut the room for one out of the other, or move "
          "it to where it belongs. Don't explain anything and don't think aloud: the first line you write is #code. Your whole answer is:\n#code\nthe whole script\n#end\n" + LANGUAGE + RULES)
LOOK = ("You designed the part below for the household assistant's Bench. The engine has made it, and these are two pictures of the real solid: first as it is put together, then taken apart, or from below when it "
        "is a single piece. Look at them as somebody who has to print it and use it every day.\n" + """
Go through it in this order: does it do what was asked for, with every piece and every number that was named? Is there an opening wherever something goes in, and does it go in from outside? Do the pieces really go
together and come apart again, or is one locked in, or has nothing that holds it? Is anything floating, much too thin, or closed that should be open? Does it stand or hang firmly?
If something of that is wrong, write the COMPLETE corrected script. Keep the names, the measures and everything that is good, and change only what has to change. Your whole answer is:
#say Under 14 words: what is better now
#code
the whole script
#end
If it does what was asked for, answer with one line instead:  #pass
""" + LANGUAGE + RULES)
CHECK = ("You designed the part below for the household assistant's Bench in a hurry, and the engine has made a solid of it. Decide whether it is what was asked for, before somebody prints it. You may get two pictures "
         "of the real solid: put together, then taken apart, or from below when it is a single piece.\n" + """
Take the request word by word: every piece, every number, every opening and everything it has to do. For each, find the line of the script that makes it, and work out from the numbers where that lies. Then ask:
is every size that was named kept, on the outside where it was meant so? Is it hollow where something goes in, and open on the side it goes in from? Do holes go through, in the right place and number? Do the pieces
fit into each other with room, and is anything held that has to be held? Is something there twice, left over, floating or solid that shouldn't be? How it looks doesn't matter, and nothing that wasn't asked for is missing.
Your whole answer is one line, one of these two:
#pass
#wrong Under 40 words: what is wrong, with the numbers
""" + LANGUAGE)                                        # for a brain that can think: only when this finds something is the part thought through
AGAIN = """

A quick attempt came before this. WHAT IS WRONG WITH IT: {why}
Think the whole part through before you write: its pieces, where each one lies, and how they meet. Keep from the attempt what is right, and the names of its measures, but don't feel bound to it.
THE ATTEMPT:
{code}"""
LOOKED = """IT WAS ASKED FOR WITH: {q}
TITLE: {title}
ITS PIECES, WIDTH x DEPTH x HEIGHT: {numbers}
THE SCRIPT:
{code}"""
BROKEN = """WHAT THE ENGINE SAYS: {message}{where}
THE SCRIPT:
{code}"""
