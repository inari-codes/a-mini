"""Benchmarks for string concatenation in loops.

Measures the cost of repeated string concatenation (s = s + "x")
which allocates a new string on every iteration.
"""

from __future__ import annotations

import timeit

from amini import compile_source, execute_bytecode


def _setup(source: str):
    bytecode = compile_source(source, optimize=False)
    output = []

    def run():
        output.clear()
        execute_bytecode(bytecode, output=output.append)

    return run


def bench_concat_loop(iterations: int = 10) -> float:
    """Concatenate strings in a loop (s = s + "x")."""
    source = (
        'set s to ""\n'
        'set i to 0\n'
        'while i is less than 100\n'
        '    set s to s + "x"\n'
        '    set i to i + 1\n'
        'end\n'
        'say s\n'
    )
    run = _setup(source)
    run()  # warm up
    timer = timeit.Timer(run)
    elapsed = timer.timeit(number=iterations)
    return elapsed / iterations


def bench_concat_join_pattern(iterations: int = 10) -> float:
    """Build a list then join (the efficient pattern)."""
    source = (
        'set parts to []\n'
        'set i to 0\n'
        'while i is less than 100\n'
        '    append(parts, "x")\n'
        '    set i to i + 1\n'
        'end\n'
        'say join(parts, "")\n'
    )
    run = _setup(source)
    run()  # warm up
    timer = timeit.Timer(run)
    elapsed = timer.timeit(number=iterations)
    return elapsed / iterations


if __name__ == "__main__":
    print("=== String Concatenation Benchmarks (Python VM) ===")
    concat_s = bench_concat_loop()
    join_s = bench_concat_join_pattern()
    print(f"Loop concat (s = s + 'x'): {concat_s*1e3:.2f} ms/iter")
    print(f"List + join:               {join_s*1e3:.2f} ms/iter")
    print(f"Concat / Join ratio:       {concat_s/join_s:.2f}x")
