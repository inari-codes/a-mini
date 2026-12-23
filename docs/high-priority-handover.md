# High-priority handover

The medium and low priority desktop language work is documented in
[Language](language.md) and [Tools](tools.md). The following work remains for
a separate implementation pass.

## Python and Kotlin parity

Compare observable behavior across the Python tree runtime, Python bytecode VM,
and Android Kotlin VM. Start with the fixture generator in
`android/tests/generate_fixtures.py` and `android/tests/ParityMain.kt`.
Include new `for each` programs, Unicode strings, errors and call locations,
and `pkg:` imports. Desktop package resolution currently uses the Python host.
Define an asset mapping for Android packages and document its build process.
Record any intentionally host-specific behavior.

## String indexing performance

Measure repeated indexing on ASCII and non-BMP strings in both VMs before
changing the implementation. Preserve the language's indexing and length
semantics, including negative indices and out-of-range errors. Add focused
benchmarks and regression tests. The new `for each` syntax also uses indexing,
so include iteration in the measurements.

## Automated checks

Add a CI workflow that installs the supported Python version from
`pyproject.toml`, runs pytest and verifies the self-host bootstrap with
`python selfhost/bootstrap.py`. Add Kotlin parity checks when the required
JDK and Kotlin tooling are available. Document how to reproduce each check
locally and report any platform prerequisites.
