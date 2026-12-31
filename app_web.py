#!/usr/bin/env python3
"""WEB SEARCH IN THE APP'S SETTINGS (2.6.0): only for the hub inside Hearth for Mac (standalone.py). A hub on a server never loads this file.

The forecast, home said aloud, Firecrawl and Wikipedia are weblook.py's, the same as on a server. Only the words are different here: there is no server to
run a command on, and Wikipedia is on from the start (standalone.search_built_in). Nothing here asks the internet for anything.
"""
import sys

import hub_settings

HOW = ("The weather and Wikipedia work without anything. News and the rest of the web need a search service. The free way is a key from Firecrawl: about 500 searches a month, no credit card (as of December 2026). "
       "It is for adults, for your own use. What you search for then goes to Firecrawl.")
STEPS = ["Open the link below and make a free Firecrawl account, or sign in.",
         "On their API Keys page, copy the key. It starts with fc-. If there is none yet, choose Create New API Key and call it Hearth.",
         "Paste it into the key box here and click Try and save. Hearth tries it with one search.",
         "Hearth starts again by itself. Then ask it: “What's the latest news?”"]
LABELS = {"key": "Web search key from Firecrawl (starts with fc-)", "url": "Or your own SearXNG, instead of a key", "wiki": "Look things up in Wikipedia when there is no search (no news, no prices)"}
_items = hub_settings.ITEMS


def _shown(people=(), single=False):
    out = _items(people, single)
    for i in out:
        if i["id"] == "search":
            i.update(does="the weather, news and answers from the internet", names="The web", how=HOW, steps=STEPS, fields=[dict(f, label=LABELS.get(f["key"], f["label"])) for f in i["fields"]])
    return out


def boot(cfg):
    hub_settings.ITEMS = _shown


if __name__ == "__main__":
    sys.exit("This is a part of Hearth for Mac.")
