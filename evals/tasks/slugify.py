"""The task a live run failed on, with the reviewer inventing the defect.

Kept in the suite precisely because it produced a false REVISE: it is the
regression test for reviewer quality, not just builder quality.
"""

NAME = "slugify"
DIFFICULTY = "medium"

GOAL = """Write a Python function slugify(text) that converts a string to a
URL slug. Lowercase the text, replace every run of one or more characters that
are not ASCII letters or digits with a single hyphen, then strip any leading
and trailing hyphens. A string with no letters or digits becomes the empty
string. Put it in a file called slugify.py."""

CHECKS = '''
from slugify import slugify

cases = [
    ("Hello, World!", "hello-world"),
    ("  Leading and trailing  ", "leading-and-trailing"),
    ("already-a-slug", "already-a-slug"),
    ("Foo___Bar", "foo-bar"),
    ("Multiple   spaces", "multiple-spaces"),
    ("!!!", ""),
    ("", ""),
    ("Python 3.9 Rocks", "python-3-9-rocks"),
    ("--edges--", "edges"),
]

for text, expected in cases:
    actual = slugify(text)
    assert actual == expected, "slugify(%r) was %r, expected %r" % (
        text, actual, expected,
    )
'''
