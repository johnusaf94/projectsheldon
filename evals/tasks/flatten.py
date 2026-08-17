"""Recursion plus a stated edge case that is easy to skip."""

NAME = "flatten"
DIFFICULTY = "hard"

GOAL = """Write a Python function flatten_dict(data) that flattens a nested
dictionary into a single level, joining the keys of each path with a dot. So
{"a": {"b": 1}} becomes {"a.b": 1}. Values that are not dictionaries are kept
as they are, including lists. A nested dictionary that is empty contributes no
entry at all to the result. Keys are strings. Put it in a file called
flatten.py."""

CHECKS = '''
from flatten import flatten_dict

assert flatten_dict({}) == {}, flatten_dict({})
assert flatten_dict({"a": 1}) == {"a": 1}
assert flatten_dict({"a": {"b": 1}}) == {"a.b": 1}, flatten_dict({"a": {"b": 1}})

nested = {"a": {"b": {"c": 1}}, "d": 2}
assert flatten_dict(nested) == {"a.b.c": 1, "d": 2}, flatten_dict(nested)

mixed = {"a": {"b": [1, 2], "c": None}, "d": {"e": {}}}
actual = flatten_dict(mixed)
assert actual == {"a.b": [1, 2], "a.c": None}, actual

wide = {"x": {"y": 1, "z": 2}, "w": 3}
assert flatten_dict(wide) == {"x.y": 1, "x.z": 2, "w": 3}, flatten_dict(wide)
'''
