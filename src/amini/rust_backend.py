"""Backend for running A Mini bytecode through the Rust VM (`amini-rs`).

The Rust VM is a standalone binary (built from ``rust/``) that executes
compiled ``.amb`` bytecode using either the tree-walking interpreter or the
Cranelift JIT compiler. This module locates that binary, compiles A Mini
source to portable bytecode, and invokes the binary on it.

It is intentionally opt-in: the default Python VM is used unless ``--jit``
(or ``--rust``) is passed on the command line.
"""

from __future__ import annotations

import os
import subprocess
import tempfile
from pathlib import Path

from .bytecode import compile_source, encode_bytecode

# Repository root is three levels up from this file:
#   <root>/src/amini/rust_backend.py
DEFAULT_BINARY = (
    Path(__file__).resolve().parents[2] / "rust" / "target" / "release" / "amini-rs"
)


class RustBackendError(RuntimeError):
    """Raised when the Rust VM backend cannot be located or fails."""


def find_rust_binary() -> Path:
    """Locate the ``amini-rs`` binary.

    The ``AMINI_RUST_BINARY`` environment variable overrides the default
    location. Raises :class:`RustBackendError` with a clear message when the
    binary is missing so callers can report a friendly error instead of a
    cryptic ``FileNotFoundError``.
    """
    override = os.environ.get("AMINI_RUST_BINARY")
    if override:
        path = Path(override)
        if path.exists():
            return path
        raise RustBackendError(f"AMINI_RUST_BINARY points to a missing file: {override}")

    for candidate in (
        DEFAULT_BINARY,
        Path.cwd() / "rust" / "target" / "release" / "amini-rs",
    ):
        if candidate.exists():
            return candidate

    raise RustBackendError(
        "Rust VM binary 'amini-rs' was not found. Build it with:\n"
        "  ~/.cargo/bin/cargo build --release --offline --manifest-path rust/Cargo.toml"
    )


def run_bytecode(
    bytecode_text: str,
    *,
    binary: Path | str | None = None,
    timeout: float | None = None,
    no_jit: bool = False,
    max_steps: int | None = None,
) -> str:
    """Run compiled ``.amb`` bytecode through ``amini-rs run``.

    Returns the binary's stdout. Raises :class:`RustBackendError` if the
    binary is missing, not executable, or exits with a non-zero status.
    """
    binary = Path(binary) if binary is not None else find_rust_binary()
    if not binary.exists():
        raise RustBackendError(f"Rust VM binary not found: {binary}")

    args = [str(binary), "run"]
    if no_jit:
        args.append("--no-jit")
    if max_steps is not None:
        args.extend(["--max-steps", str(max_steps)])

    # `amini-rs run` takes a bytecode file path, so write to a temp file.
    with tempfile.NamedTemporaryFile("w", suffix=".amb", delete=False) as tmp:
        tmp.write(bytecode_text)
        tmp_path = tmp.name
    try:
        try:
            proc = subprocess.run(
                args + [tmp_path],
                capture_output=True,
                text=True,
                timeout=timeout,
            )
        except FileNotFoundError as error:
            raise RustBackendError(
                f"Rust VM binary not executable: {binary}: {error}"
            ) from error
    finally:
        Path(tmp_path).unlink(missing_ok=True)

    if proc.returncode != 0:
        detail = proc.stderr.strip() or proc.stdout.strip() or "(no output)"
        raise RustBackendError(
            f"Rust VM exited with code {proc.returncode}: {detail}"
        )
    return proc.stdout


def run_source(
    source: str,
    *,
    binary: Path | str | None = None,
    timeout: float | None = None,
    no_jit: bool = False,
    max_steps: int | None = None,
    optimize: bool = True,
) -> str:
    """Compile A Mini source to bytecode and run it through the Rust VM."""
    bytecode = compile_source(source, optimize=optimize)
    return run_bytecode(
        encode_bytecode(bytecode),
        binary=binary,
        timeout=timeout,
        no_jit=no_jit,
        max_steps=max_steps,
    )
