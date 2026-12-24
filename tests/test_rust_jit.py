"""Parity tests between the Python VM and the Rust VM (`amini-rs`).

These tests are automatically skipped when ``rust/target/release/amini-rs``
has not been built, so they never break a checkout that only runs Python.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from amini import compile_source, run, run_async
from amini.bytecode import encode_bytecode
from amini.rust_backend import RustBackendError, run_bytecode, run_source

RUST_BINARY = Path(__file__).resolve().parents[1] / "rust" / "target" / "release" / "amini-rs"

pytestmark = pytest.mark.skipif(
    not RUST_BINARY.exists(),
    reason="rust/target/release/amini-rs not built (build with "
    "~/.cargo/bin/cargo build --release --offline --manifest-path rust/Cargo.toml)",
)


def _render(value) -> str:
    """Render a Python runtime value the way the Rust VM prints it."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if value.is_integer() and value != float("inf") and value != float("-inf"):
            return f"{value:.1f}"
        return str(value)
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False)


def _python_output(source: str) -> list[str]:
    output = []
    run(source, output=output.append, max_steps=10_000_000)
    return [_render(value) for value in output]


def _python_output_async(source: str) -> list[str]:
    import asyncio

    output = []
    asyncio.run(run_async(source, output=output.append, max_steps=10_000_000))
    return [_render(value) for value in output]


def _rust_output(source: str) -> list[str]:
    return run_source(source, max_steps=10_000_000).splitlines()


def _assert_parity(source: str, *, async_mode: bool = False) -> None:
    if async_mode:
        expected = _python_output_async(source)
    else:
        expected = _python_output(source)
    got = _rust_output(source)
    assert got == expected, f"\nPython: {expected}\nRust:   {got}"


def test_rust_backend_missing_binary(tmp_path, monkeypatch):
    """A clear error is raised when the Rust binary is missing."""
    monkeypatch.setenv("AMINI_RUST_BINARY", str(tmp_path / "does-not-exist"))
    with pytest.raises(RustBackendError, match="missing file"):
        run_source("say 1")


def test_rust_loops():
    _assert_parity(
        """
        set count to 1
        while count is less than or equal to 5
            say count
            set count to count + 1
        end
        """
    )


def test_rust_recursive_fib():
    _assert_parity(
        """
        function fib(n)
            if n is less than 2
                return n
            end
            return fib(n - 1) + fib(n - 2)
        end
        say fib(30)
        """
    )


def test_rust_float_division():
    _assert_parity(
        """
        say 7 / 2
        say 10 / 4
        say 4 / 2
        """
    )


def test_rust_overflow_bailout():
    """Signed overflow must not crash; Rust wraps to i64 min, Python grows big-int."""
    # Python uses arbitrary-precision integers.
    expected = _python_output(
        """
        set x to 9223372036854775807
        set y to x + 1
        say y
        """
    )
    assert expected == ["9223372036854775808"]
    # Rust uses i64 wrapping arithmetic; the JIT bails on overflow and the
    # interpreter reports the wrapped value. It must not crash.
    got = _rust_output(
        """
        set x to 9223372036854775807
        set y to x + 1
        say y
        """
    )
    assert got == ["-9223372036854775808"]


def test_rust_async_events():
    _assert_parity(
        """
        async function worker(value)
            await sleep(0.01)
            emit("finished", value)
            return value + 1
        end
        set task to spawn worker(4)
        set message to await receive("finished")
        say message
        say await task
        """,
        async_mode=True,
    )


def test_rust_bytecode_file(tmp_path):
    """``amini-rs run`` can execute compiled ``.amb`` bytecode directly."""
    bytecode = compile_source("say 42", optimize=True)
    result = run_bytecode(
        encode_bytecode(bytecode),
        binary=RUST_BINARY,
        max_steps=10_000,
    )
    assert result.strip() == "42"
