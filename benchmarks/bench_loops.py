"""Benchmarks for loop performance.

Measures while-loop and for-each loop overhead.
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


def bench_while_loop(iterations: int = 10) -> float:
    """Simple counting while loop."""
    source = (
        'set i to 0\n'
        'set sum to 0\n'
        'while i is less than 1000\n'
        '    set sum to sum + i\n'
        '    set i to i + 1\n'
        'end\n'
        'say sum\n'
    )
    run = _setup(source)
    run()  # warm up
    timer = timeit.Timer(run)
    elapsed = timer.timeit(number=iterations)
    return elapsed / iterations


def bench_for_each_loop(iterations: int = 10) -> float:
    """for each loop over a list."""
    source = (
        'set items to []\n'
        'set i to 0\n'
        'while i is less than 100\n'
        '    append(items, i)\n'
        '    set i to i + 1\n'
        'end\n'
        'set sum to 0\n'
        'for each item in items\n'
        '    set sum to sum + item\n'
        'end\n'
        'say sum\n'
    )
    run = _setup(source)
    run()  # warm up
    timer = timeit.Timer(run)
    elapsed = timer.timeit(number=iterations)
    return elapsed / iterations


if __name__ == "__main__":
    print("=== Loop Benchmarks (Python VM) ===")
    while_s = bench_while_loop()
    foreach_s = bench_for_each_loop()
    print(f"While loop (1k iters): {while_s*1e3:.2f} ms/iter")
    print(f"For-each loop (100 items): {foreach_s*1e3:.2f} ms/iter")
