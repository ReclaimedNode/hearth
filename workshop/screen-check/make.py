#!/usr/bin/env python3
"""Draws the made-up screen that hands_link.py shows a new screen model once, in each size that it tries. Only needed to change the pictures (python3 make.py; needs Pillow and the DejaVu font).
Nothing on it is real. "where.json": what is asked, and where that is, in thousandths of the picture: [left, top, width, height]."""
import glob
import json
import os

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
FONT = glob.glob("/usr/share/fonts/**/DejaVuSans.ttf", recursive=True)[0]
W, H = 3840, 2160
SIZES = [(1288, 728), (1440, 800), (1932, 1092), (1920, 1088)]
im = Image.new("RGB", (W, H), (58, 74, 104))
d, asked = ImageDraw.Draw(im), []


def text(x, y, t, size=20, fill=(25, 25, 28), anchor="lm"):
    d.text((x, y), t, font=ImageFont.truetype(FONT, size), fill=fill, anchor=anchor)


def ask(task, x, y, w, h):
    asked.append([task, [round(x * 1000 / W, 2), round(y * 1000 / H, 2), round(w * 1000 / W, 2), round(h * 1000 / H, 2)]])


d.rectangle((0, 0, W, 36), fill=(244, 244, 246))
for i, t in enumerate(("Letters", "File", "Edit", "Mailbox", "Message", "Format", "Help")):
    text(30 + i * 120, 18, t)
ask("Open the Mailbox menu in the menu bar", 380, 0, 104, 36)
d.rectangle((300, 130, 3500, 2020), fill="white")
d.rectangle((300, 130, 3500, 176), fill=(232, 232, 236))
for i, c in enumerate(((255, 95, 87), (254, 188, 46), (40, 200, 64))):
    d.ellipse((320 + i * 32, 143, 340 + i * 32, 163), fill=c)
ask("Click the yellow button of the window", 352, 143, 20, 20)
for i, t in enumerate(("New", "Reply", "Forward", "Archive", "Delete", "Flag", "Move", "Print")):
    x = 340 + i * 110
    d.rounded_rectangle((x, 190, x + 100, 222), 6, fill=(250, 250, 250), outline=(168, 168, 172))
    text(x + 50, 206, t, 17, anchor="mm")
ask("Click Archive in the toolbar", 670, 190, 100, 32)
people = ("Garden club", "Library", "Bike shop", "Aunt May", "Choir", "Dentist", "Bakery", "School office", "Neighbors", "Museum", "Ferry line", "Book group")
for i, t in enumerate(people):
    y = 250 + i * 62
    d.line((300, y, 1300, y), fill=(222, 222, 226))
    d.rectangle((330, y + 21, 350, y + 41), outline=(70, 70, 76), width=2)
    text(372, y + 31, t)
    text(720, y + 31, ("Meeting on Monday", "A book is due", "Ready to collect", "Photos")[i % 4], fill=(96, 96, 104))
ask("Tick the box in front of Ferry line", 330, 250 + 10 * 62 + 21, 20, 20)
d.line((1300, 176, 1300, 2020), fill=(205, 205, 210), width=2)
text(1360, 250, "Photos", 34)
for i in range(9):
    d.rectangle((1360, 320 + i * 40, 2900 - (i * 137) % 500, 330 + i * 40), fill=(224, 224, 229))
for i, t in enumerate(("Inbox", "Drafts", "Sent", "Trash")):
    x = 320 + i * 130
    d.rounded_rectangle((x, 1980, x + 120, 2010), 5, fill=(244, 244, 246), outline=(168, 168, 172))
    text(x + 60, 1995, t, 17, anchor="mm")
ask("Click Sent at the bottom of the window", 580, 1980, 120, 30)
d.rounded_rectangle((3330, 1970, 3470, 2006), 6, fill=(38, 110, 232))
text(3400, 1988, "Send", 18, "white", "mm")
d.rounded_rectangle((3170, 1970, 3310, 2006), 6, fill=(250, 250, 250), outline=(168, 168, 172))
text(3240, 1988, "Cancel", 18, anchor="mm")
ask("Click Cancel at the bottom right", 3170, 1970, 140, 36)
for w, h in SIZES:
    im.resize((w, h), Image.LANCZOS).quantize(128).save(os.path.join(HERE, f"{w}x{h}.png"), optimize=True)
with open(os.path.join(HERE, "where.json"), "w", encoding="utf-8") as f:
    json.dump(asked, f, indent=1)
