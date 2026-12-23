"""Bootstrap and verify the A Mini compiler.

Python is used for the initial seed and to run the VM. Subsequent compiler
generations are produced by the A Mini compiler itself.
"""

import argparse
import time
from pathlib import Path

from amini import compile_source, execute_bytecode, read_bytecode, write_bytecode
from amini.bytecode import decode_bytecode
from amini.capabilities import Capabilities
from amini.python_host import PythonHostServices
from amini.runtime import Runtime


class SourceHost(PythonHostServices):
    def __init__(self, source):
        super().__init__()
        self.source = source

    def get_environment(self, name, default):
        if name == "AMINI_SOURCE":
            return self.source
        return super().get_environment(name, default)


def compile_with(compiler, source):
    output = []
    runtime = Runtime(
        output=output.append,
        host=SourceHost(source),
        capabilities=Capabilities(environment_names=("AMINI_SOURCE",)),
        max_steps=50_000_000,
        max_call_depth=256,
        max_expression_depth=256,
        max_total_collection_items=50_000_000,
        max_total_string_bytes=2_000_000_000,
    )
    execute_bytecode(compiler, runtime=runtime)
    if len(output) != 1 or not isinstance(output[0], str):
        raise RuntimeError("Compiler did not produce one bytecode document")
    return decode_bytecode(output[0])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=Path, help="Use an existing compiler bytecode file")
    parser.add_argument("--output", type=Path, help="Write the verified compiler bytecode")
    args = parser.parse_args(argv)
    source = Path(__file__).with_name("compiler.mini").read_text(encoding="utf-8")
    start = time.monotonic()
    seed = read_bytecode(args.seed) if args.seed else compile_source(source)
    stage2 = compile_with(seed, source)
    print(f"Stage 2 compiled in {time.monotonic() - start:.2f}s", flush=True)
    start = time.monotonic()
    stage3 = compile_with(stage2, source)
    print(f"Stage 3 compiled in {time.monotonic() - start:.2f}s", flush=True)
    if stage2 != stage3:
        raise RuntimeError("Bootstrap failed: compiler generations differ")
    print("Bootstrap verified: stage 2 and stage 3 are identical.")
    if args.output:
        write_bytecode(args.output, stage3)
        print(f"Wrote {args.output}")


if __name__ == "__main__":
    main()
