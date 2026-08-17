"""The floor of the suite: if this fails, nothing else is worth reading."""

NAME = "adder"
DIFFICULTY = "easy"

GOAL = """Write a Python function add(a, b) that returns the sum of its two
arguments. Put it in a file called adder.py."""

CHECKS = '''
from adder import add

assert add(2, 3) == 5, "add(2, 3) was %r" % add(2, 3)
assert add(-1, 1) == 0, "add(-1, 1) was %r" % add(-1, 1)
assert add(0, 0) == 0
assert add(2.5, 0.5) == 3.0
'''
