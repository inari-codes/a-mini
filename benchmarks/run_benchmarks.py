"""Run all benchmarks and report results.

Usage:
    PYTHONPATH=src python benchmarks/run_benchmarks.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from amini import compile_source  # noqa: E402
from benchmarks.bench_loops import bench_for_each_loop, bench_while_loop  # noqa: E402
from benchmarks.bench_string_concat import bench_concat_join_pattern, bench_concat_loop  # noqa: E402
from benchmarks.bench_string_indexing import (  # noqa: E402
    bench_ascii_indexing,
    bench_negative_indexing,
    bench_nonbmp_indexing,
)


def main() -> int:
    print("A Mini Performance Benchmarks")
    print("=" * 50)
    print()

    # String indexing
    ascii_s = bench_ascii_indexing()
    nonbmp_s = bench_nonbmp_indexing()
    neg_s = bench_negative_indexing()
    print("String Indexing (per iteration):")
    print(f"  ASCII:        {ascii_s*1e6:8.2f} µs")
    print(f"  Non-BMP:      {nonbmp_s*1e6:8.2f} µs  ({nonbmp_s/ascii_s:.2f}x ASCII)")
    print(f"  Negative:     {neg_s*1e6:8.2f} µs")
    print()

    # String concatenation
    concat_s = bench_concat_loop()
    join_s = bench_concat_join_pattern()
    print("String Concatenation (per iteration):")
    print(f"  Loop (s=s+'x'): {concat_s*1e3:8.2f} ms")
    print(f"  List+join:      {join_s*1e3:8.2f} ms  ({concat_s/join_s:.2f}x slower)")
    print()

    # Loops
    while_s = bench_while_loop()
    foreach_s = bench_for_each_loop()
    print("Loops (per iteration):")
    print(f"  While (100k): {while_s*1e3:8.2f} ms")
    print(f"  For-each:     {foreach_s*1e3:8.2f} ms")
    print()

    return 0


if __name__ == "__main__":
    sys.exit(main())
