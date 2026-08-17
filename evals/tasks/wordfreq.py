"""Tests whether a stated tie-break rule actually gets implemented."""

NAME = "wordfreq"
DIFFICULTY = "hard"

GOAL = """Write a Python function top_words(text, n) that returns the n most
frequent words in a string as a list of (word, count) tuples. A word is a run
of ASCII letters and digits; everything else separates words. Words are
compared in lowercase. Sort by count from highest to lowest, and break ties by
the word in ascending alphabetical order. If n is larger than the number of
distinct words, return them all. Put it in a file called wordfreq.py."""

CHECKS = '''
from wordfreq import top_words

text = "the cat the dog THE bird a cat a fox"
# the:3 cat:2 a:2 dog:1 bird:1 fox:1
actual = top_words(text, 3)
assert actual == [("the", 3), ("a", 2), ("cat", 2)], actual

actual = top_words(text, 100)
assert actual == [
    ("the", 3), ("a", 2), ("cat", 2), ("bird", 1), ("dog", 1), ("fox", 1),
], actual

assert top_words("", 5) == [], top_words("", 5)
assert top_words("one", 1) == [("one", 1)]

punctuated = "Hello, hello! World's world -- test123 test123"
actual = top_words(punctuated, 2)
assert actual == [("hello", 2), ("test123", 2)], actual
'''
