"""Ubiquitous in training data, so a failure here is a loop failure."""

NAME = "fizzbuzz"
DIFFICULTY = "easy"

GOAL = """Write a Python function fizzbuzz(n) that returns a list of n strings,
one for each number from 1 to n inclusive. For each number, the string is
"FizzBuzz" if the number is divisible by both 3 and 5, "Fizz" if it is
divisible by 3, "Buzz" if it is divisible by 5, and otherwise the number
converted to a string. fizzbuzz(0) returns an empty list. Put it in a file
called fizzbuzz.py."""

CHECKS = '''
from fizzbuzz import fizzbuzz

expected = [
    "1", "2", "Fizz", "4", "Buzz", "Fizz", "7", "8",
    "Fizz", "Buzz", "11", "Fizz", "13", "14", "FizzBuzz",
]

actual = fizzbuzz(15)
assert actual == expected, "fizzbuzz(15) was %r" % (actual,)
assert fizzbuzz(0) == [], "fizzbuzz(0) was %r" % (fizzbuzz(0),)
assert fizzbuzz(1) == ["1"]
assert len(fizzbuzz(100)) == 100
'''
