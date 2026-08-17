"""Easy, but with an explicit error case the model has to honour."""

NAME = "chunk"
DIFFICULTY = "easy"

GOAL = """Write a Python function chunk(items, size) that splits a list into
consecutive lists of length size. The final chunk is shorter if there are not
enough items left. chunk([], 3) returns an empty list. If size is less than 1,
raise ValueError. Put it in a file called chunk.py."""

CHECKS = '''
from chunk import chunk

assert chunk([1, 2, 3, 4, 5], 2) == [[1, 2], [3, 4], [5]], chunk([1, 2, 3, 4, 5], 2)
assert chunk([1, 2, 3, 4], 2) == [[1, 2], [3, 4]]
assert chunk([1], 5) == [[1]]
assert chunk([], 3) == []

for bad in (0, -1):
    try:
        chunk([1, 2, 3], bad)
    except ValueError:
        pass
    else:
        raise AssertionError("chunk(items, %r) should raise ValueError" % bad)
'''
