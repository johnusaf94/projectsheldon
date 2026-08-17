"""Stack logic plus an explicit instruction to ignore everything else."""

NAME = "brackets"
DIFFICULTY = "medium"

GOAL = """Write a Python function is_balanced(text) that returns True when
every round, square and curly bracket in the string is closed by the matching
kind in the correct order, and False otherwise. Characters that are not
brackets are ignored. The empty string is balanced. Put it in a file called
brackets.py."""

CHECKS = '''
from brackets import is_balanced

balanced = ["", "()", "[]{}", "([{}])", "a(b)c[d]", "(((())))", "no brackets here"]
unbalanced = ["(", ")", "(]", "([)]", "(()", "())", ")(", "{[}"]

for text in balanced:
    assert is_balanced(text) is True, "is_balanced(%r) should be True" % text

for text in unbalanced:
    assert is_balanced(text) is False, "is_balanced(%r) should be False" % text
'''
