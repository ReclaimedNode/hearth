#!/usr/bin/env python3
"""Section BF: "show me around", the tour of the main buttons; and the household's own name for the assistant where its lists are kept and in the Tools panel.
Needs node for the tour's card; without it that part is skipped.

    python3 tests/test_section_bf.py
"""
import json
import os
import re
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import name_link  # noqa: E402
import lists_link  # noqa: E402

results = []


def check(what, yes, more=""):
    results.append(bool(yes))
    print(("PASS " if yes else "FAIL ") + what + ("" if yes else f"  {more}"))


def read(*p):
    return open(os.path.join(ROOT, *p), encoding="utf-8").read()


tour, page = read("viewer", "v8", "tour.js"), read("viewer", "index.html")
made = page + "".join(read("viewer", "v8", f) for f in ("bridge.js", "avatar.js", "orb.js", "eyes.js")) + read("frontdoor.py").replace("b.id='jvFamily'", 'id="jvFamily"')
ids = set(re.findall(r'\$\("([\w-]+)"\)', tour[tour.index("const home ="):tour.index("const LOOK")]))
missing = [i for i in ids if f'id="{i}"' not in made and f'id: "{i}"' not in made]
check(f"every button the tour lights is on the page ({len(ids)})", len(ids) >= 7 and not missing, missing)
panels = set(re.findall(r'panel\("(\w+)"\)', tour))
check("and every panel", panels and all(re.search(rf'id: "{p}", icon', read("viewer", f"{p}-panel.js")) for p in panels), panels)
check("the page has the tour, and Help starts it", "/v8/tour.js" in page and "__tour.start()" in read("viewer", "help-panel.js"))
asked = re.search(r"const ASKED = /(.+)/i;", tour)[1]
for q in ("show me around", "Hey Jarvis, show me around.", "give me a tour", "What do the buttons do?", "walk me through the page"):
    check("asks for it: " + q, re.search(asked, q, re.I))
for q in ("show me the lighthouse", "what does the red button do on my camera", "show me around Lisbon", "plan a tour of Rome"):
    check("doesn't: " + q, not re.search(asked, q, re.I))

node = shutil.which("node")
if node:
    beside = tour[tour.index("export function beside"):tour.index("const hole =")].replace("export ", "")
    p = subprocess.run([node, "-e", "const GAP=16,EDGE=12;" + beside + r"""
let bad = 0, n = 0;
for (const [W, H] of [[1300, 850], [900, 600], [390, 760], [700, 560]]) for (let x = 0; x < W - 40; x += 37) for (let y = 0; y < H - 40; y += 41) for (const [w, h] of [[40, 40], [200, 60]]) {
  const b = { l: x, t: y, r: Math.min(W, x + w), b: Math.min(H, y + h) }, cw = 340, ch = 230, [cx, cy] = beside([b], cw, ch, W, H); n++;
  if (cx < 0 || cy < 0 || cx + cw > W || cy + ch > H || (cx < b.r && b.l < cx + cw && cy < b.b && b.t < cy + ch)) bad++;
}
console.log(n > 1000 && !bad ? "good" : bad + " of " + n);"""], capture_output=True, text=True, timeout=30)
    check("the card is always inside the window and never over the button", p.stdout.strip() == "good", p.stdout + p.stderr[-300:])
else:
    print("SKIP: node is not installed")

name_link.STATE["family"] = "Friday"
try:
    places = {p["id"]: p for p in lists_link.status({})["places"]}
    check("the lists are kept in Friday, not in Jarvis", places["jarvis"]["label"] == "Friday", places["jarvis"])
    check("the ids stay as they are", list(places) == ["jarvis", "ha", "google"], places)
    check("what keeps a place from being used names it too", not any("Jarvis" in (p["why"] or "") for p in places.values()), places)
    check("other places keep their names", places["ha"]["label"] == "Home Assistant" and places["google"]["label"] == "Google Tasks")
    check("\"keep my list in Friday\"", lists_link.clean_place("Friday") == "jarvis" and lists_link.clean_place("Jarvis") == "jarvis" and lists_link.clean_place("google") == "google")
finally:
    name_link.STATE["family"] = None
check("without a name of its own nothing changes", lists_link.LABEL["jarvis"] == "Jarvis")

# the Tools panel, from the server itself: a program of its own, because the server loads everything
p = subprocess.run([sys.executable, "-B", "-c", r"""
import json, server as S, name_link
S.integrations = lambda cfg: {}
def words(n):
    name_link.STATE["family"] = n
    d = S.setup_status({})
    return [d["checklist"], d["tools"]]
print(json.dumps([words(None), words("Friday")]))
"""], cwd=ROOT, capture_output=True, text=True, timeout=120)
plain, named = json.loads(p.stdout.strip().splitlines()[-1]) if p.returncode == 0 else (([], []), ([], []))
said = lambda d: [i[k] for i in d[0] for k in ("tool", "how")] + [t["description"] for t in d[1]]  # noqa: E731
check("the panel has its hints and its tools", len(plain[0]) > 5 and len(plain[1]) > 20, p.stderr[-600:])
check("no name chosen: it says Jarvis", any("Jarvis" in x for x in said(plain)))
left = [x for a, x in zip(said(plain), said(named)) if "Jarvis" in x and name_link.say(a, "Friday") != a and x == a]
check("called Friday: the hints and the tools say so", any("Friday" in x for x in said(named)) and not left, left[:3])
check("ids, kinds and states stay the same", [[i["id"], i["kind"], i["state"]] for i in plain[0]] == [[i["id"], i["kind"], i["state"]] for i in named[0]]
      and [t["name"] for t in plain[1]] == [t["name"] for t in named[1]])
print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
