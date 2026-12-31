#!/usr/bin/env python3
"""Text for the EAR, not the eye: units, symbols and citation marks spelled out before any voice speaks.

    71°F -> 71 degrees Fahrenheit      22°C -> 22 degrees Celsius      7 mph -> 7 miles per hour
    0.08 in expected -> 0.08 inches expected      [W1] [3] [tool] -> (dropped)      55% -> 55 percent

Used by voice.py (every voice server Jarvis speaks through), the phone line and the bays. The browser voice on the
page has the same rules in viewer/v8/wording.js (aloud).
Pure standard library, no network.
"""
import re

_NUM = r"(?<!\d)(\d+(?:[.,]\d+)?)"       # (never from the middle of a number: 5,000 digits of pi took 11 s, one digit after the other)
_RULES = [
    # citation marks the screen shows as links: never read "W one", "bracket three" or "tool"
    (re.compile(r"(?<!\s)\s*\[(?:W?\d+(?:\s*,\s*W?\d+)*|tools?(?:\s*:[^\[\]\n]{0,60})?)\]", re.I), ""),
    # temperatures
    (re.compile(_NUM + r"\s*°\s*F\b"), r"\1 degrees Fahrenheit"),
    (re.compile(_NUM + r"\s*°\s*C\b"), r"\1 degrees Celsius"),
    (re.compile(_NUM + r"\s*(?:°|º)(?![\w])"), r"\1 degrees"),
    (re.compile(_NUM + r"\s*(?:deg\.?\s*)?F\b(?=[\s,.;:)]|$)"), r"\1 degrees Fahrenheit"),     # "71F", "71 F"
    # speeds and distances
    (re.compile(_NUM + r"\s*mph\b", re.I), r"\1 miles per hour"),
    (re.compile(_NUM + r"\s*(?:km/h|kph|kmh)\b", re.I), r"\1 kilometers per hour"),
    (re.compile(_NUM + r"\s*kn(?:ots|ts)?\b(?=[\s,.;:)]|$)"), r"\1 knots"),
    (re.compile(_NUM + r"\s*mi\b(?=[\s,.;:)]|$)"), r"\1 miles"),
    (re.compile(_NUM + r"\s*km\b"), r"\1 kilometers"),
    (re.compile(_NUM + r"\s*ft\b"), r"\1 feet"),
    (re.compile(_NUM + r"\s*mm\b"), r"\1 millimeters"),
    (re.compile(_NUM + r"\s*cm\b"), r"\1 centimeters"),
    # rain and snow in inches: "0.08 in expected", "1.2 in of snow", "0.5 in." (never the word "in" elsewhere)
    (re.compile(_NUM + r"\s*in\.(?=\s+[A-Z]|\s*$)"), r"\1 inches."),                       # "1.5 in. Then" keeps its full stop
    (re.compile(_NUM + r"\s*(?:in\.|\")(?=[\s,;:)]|$)"), r"\1 inches"),
    (re.compile(_NUM + r"\s+in\b(?=\s+(?:expected|of\s+(?:rain|snow|precipitation)|total|forecast|possible|likely)\b|[,;)]|\.(?:\s|$))"), r"\1 inches"),
    # weights, pressure, power
    (re.compile(_NUM + r"\s*lbs?\b"), r"\1 pounds"),
    (re.compile(_NUM + r"\s*kg\b"), r"\1 kilograms"),
    (re.compile(_NUM + r"\s*oz\b"), r"\1 ounces"),
    (re.compile(_NUM + r"\s*hPa\b"), r"\1 hectopascals"),
    (re.compile(_NUM + r"\s*inHg\b"), r"\1 inches of mercury"),
    (re.compile(_NUM + r"\s*kWh\b"), r"\1 kilowatt hours"),
    (re.compile(_NUM + r"\s*kW\b"), r"\1 kilowatts"),
    (re.compile(_NUM + r"\s*W\b(?=[\s,.;:)]|$)"), r"\1 watts"),
    (re.compile(_NUM + r"\s*GB\b"), r"\1 gigabytes"),
    (re.compile(_NUM + r"\s*TB\b"), r"\1 terabytes"),
    (re.compile(_NUM + r"\s*MB\b"), r"\1 megabytes"),
    (re.compile(_NUM + r"\s*%"), r"\1 percent"),
    # compass points after a wind: "SE wind", "wind from the NNW"
    (re.compile(r"\b(N|NE|E|SE|S|SW|W|NW|NNE|ENE|ESE|SSE|SSW|WSW|WNW|NNW)\b(?=\s+(?:wind|winds|breeze|at)\b)"),
     lambda m: _COMPASS[m.group(1)]),
]
_COMPASS = {"N": "north", "NE": "northeast", "E": "east", "SE": "southeast", "S": "south", "SW": "southwest", "W": "west",
            "NW": "northwest", "NNE": "north-northeast", "ENE": "east-northeast", "ESE": "east-southeast",
            "SSE": "south-southeast", "SSW": "south-southwest", "WSW": "west-southwest", "WNW": "west-northwest",
            "NNW": "north-northwest"}


def for_ear(text):
    """The same words, made speakable. Safe to call twice."""
    t = str(text or "").replace("’", "'").replace("‘", "'")
    for rx, rep in _RULES:
        t = rx.sub(rep, t)
    return re.sub(r"\s{2,}", " ", t).strip()


if __name__ == "__main__":
    import sys
    print(for_ear(" ".join(sys.argv[1:]) or "A high of 71°F, 0.08 in expected, SE wind 7 mph gusting to 12 [W1]."))
