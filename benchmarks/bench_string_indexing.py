"""Benchmarks for string indexing performance.

Compares ASCII vs non-BMP (emoji) indexing to measure the cost of
code-point-aware indexing in both the Python bytecode VM and, where
applicable, the Kotlin VM.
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


def bench_ascii_indexing(iterations: int = 10) -> float:
    """Index into a pure-ASCII string repeatedly."""
    source = (
        'set s to "abcdefghij"\n'
        'set x to s[0]\n'
        'set x to s[1]\n'
        'set x to s[2]\n'
        'set x to s[3]\n'
        'set x to s[4]\n'
        'set x to s[5]\n'
        'set x to s[6]\n'
        'set x to s[7]\n'
        'set x to s[8]\n'
        'set x to s[9]\n'
        'say x\n'
    )
    run = _setup(source)
    run()  # warm up
    timer = timeit.Timer(run)
    elapsed = timer.timeit(number=iterations)
    return elapsed / iterations


def bench_nonbmp_indexing(iterations: int = 10) -> float:
    """Index into a non-BMP (emoji) string repeatedly."""
    source = (
        'set s to "👋👋👋👋👋👋👋👋👋👋"\n'
        'set x to s[0]\n'
        'set x to s[1]\n'
        'set x to s[2]\n'
        'set x to s[3]\n'
        'set x to s[4]\n'
        'set x to s[5]\n'
        'set x to s[6]\n'
        'set x to s[7]\n'
        'set x to s[8]\n'
        'set x to s[9]\n'
        'say x\n'
    )
    run = _setup(source)
    run()  # warm up
    timer = timeit.Timer(run)
    elapsed = timer.timeit(number=iterations)
    return elapsed / iterations


def bench_negative_indexing(iterations: int = 10) -> float:
    """Repeated negative indexing."""
    source = (
        'set s to "abcdefghij"\n'
        'set x to s[-1]\n'
        'set x to s[-2]\n'
        'set x to s[-3]\n'
        'set x to s[-4]\n'
        'set x to s[-5]\n'
        'set x to s[-6]\n'
        'set x to s[-7]\n'
        'set x to s[-8]\n'
        'set x to s[-9]\n'
        'set x to s[-10]\n'
        'say x\n'
    )
    run = _setup(source)
    run()  # warm up
    timer = timeit.Timer(run)
    elapsed = timer.timeit(number=iterations)
    return elapsed / iterations


if __name__ == "__main__":
    print("=== String Indexing Benchmarks (Python VM) ===")
    ascii_s = bench_ascii_indexing()
    nonbmp_s = bench_nonbmp_indexing()
    neg_s = bench_negative_indexing()
    print(f"ASCII indexing:       {ascii_s*1e6:.2f} µs/iter")
    print(f"Non-BMP (emoji) index: {nonbmp_s*1e6:.2f} µs/iter")
    print(f"Negative indexing:     {neg_s*1e6:.2f} µs/iter")
    print(f"Non-BMP / ASCII ratio: {nonbmp_s/ascii_s:.2f}x")
