"""The other task a live run failed on. Scope is narrowed to days and below.

Years and months are deliberately excluded: they have no fixed length, so any
check would be testing an arbitrary convention rather than correctness. The
run that failed on this invented 30.44-day months to paper over exactly that.
"""

NAME = "duration"
DIFFICULTY = "hard"

GOAL = """Write a Python function parse_iso_duration(text) that parses an
ISO 8601 duration into a datetime.timedelta. Put it in a file called
duration.py.

The supported form is P[nD][T[nH][nM][nS]] -- an optional day component, then
an optional T followed by any of hours, minutes and seconds. Each component
is a non-negative integer. Examples: "P3DT4H5M6S" is 3 days 4 hours 5 minutes
6 seconds, "PT30M" is 30 minutes, "P1D" is 1 day.

Years, months and weeks are not supported. A string that does not match this
form must raise ValueError, including a bare "P", a bare "PT", a string not
starting with P, and any use of Y, M-as-month or W."""

CHECKS = '''
from datetime import timedelta

from duration import parse_iso_duration

cases = [
    ("P3DT4H5M6S", timedelta(days=3, hours=4, minutes=5, seconds=6)),
    ("PT30M", timedelta(minutes=30)),
    ("P1D", timedelta(days=1)),
    ("PT1H", timedelta(hours=1)),
    ("PT45S", timedelta(seconds=45)),
    ("P0D", timedelta(0)),
    ("P2DT3H", timedelta(days=2, hours=3)),
    ("PT1H30M", timedelta(hours=1, minutes=30)),
]

for text, expected in cases:
    actual = parse_iso_duration(text)
    assert actual == expected, "parse_iso_duration(%r) was %r, expected %r" % (
        text, actual, expected,
    )

for bad in ["", "P", "PT", "3D", "P1Y", "P1W", "hello", "1DT2H"]:
    try:
        result = parse_iso_duration(bad)
    except ValueError:
        continue
    raise AssertionError(
        "parse_iso_duration(%r) should raise ValueError, returned %r" % (bad, result)
    )
'''
