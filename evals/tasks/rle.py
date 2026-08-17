"""Two functions in one file, and a round trip that has to agree with itself."""

NAME = "rle"
DIFFICULTY = "medium"

GOAL = """Write two Python functions in a file called rle.py.

encode(text) run-length encodes a string: every run of identical characters
becomes that character followed by the length of the run as a decimal number,
so "aaabbc" becomes "a3b2c1". The empty string encodes to the empty string.

decode(text) reverses encode, so decode("a3b2c1") returns "aaabbc". Run
lengths of ten or more must survive a round trip in both directions."""

CHECKS = '''
from rle import encode, decode

assert encode("aaabbc") == "a3b2c1", encode("aaabbc")
assert encode("") == "", repr(encode(""))
assert encode("a") == "a1", encode("a")
assert encode("a" * 12) == "a12", encode("a" * 12)

assert decode("a3b2c1") == "aaabbc", decode("a3b2c1")
assert decode("") == "", repr(decode(""))
assert decode("a12") == "a" * 12, decode("a12")

for text in ["", "a", "aaabbc", "xxxyyyz", "a" * 12 + "b" * 3, "abcabc"]:
    assert decode(encode(text)) == text, "round trip failed on %r" % text
'''
