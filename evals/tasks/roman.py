"""Subtractive pairs are the part a small model tends to drop."""

NAME = "roman"
DIFFICULTY = "medium"

GOAL = """Write a Python function roman_to_int(text) that converts a Roman
numeral string to an integer. Handle the characters I, V, X, L, C, D and M,
and the subtractive pairs IV, IX, XL, XC, CD and CM. The input is uppercase
and well formed. Put it in a file called roman.py."""

CHECKS = '''
from roman import roman_to_int

cases = [
    ("I", 1), ("III", 3), ("IV", 4), ("IX", 9), ("XIV", 14),
    ("XL", 40), ("LVIII", 58), ("XC", 90), ("CD", 400), ("CM", 900),
    ("MCMXCIV", 1994), ("MMXXVI", 2026), ("MMMCMXCIX", 3999),
]

for text, expected in cases:
    actual = roman_to_int(text)
    assert actual == expected, "roman_to_int(%r) was %r, expected %r" % (
        text, actual, expected,
    )
'''
