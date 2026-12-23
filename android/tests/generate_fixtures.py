"""Generate parity fixtures using the reference Python VM."""
import asyncio
import json
from pathlib import Path
import sys

from amini import compile_source, execute_bytecode, execute_bytecode_async
from amini.capabilities import Capabilities
from amini.python_host import PythonHostServices


class FixtureHost(PythonHostServices):
    def utc_now(self):
        return "2024-01-01T00:00:00Z"

root = Path(__file__).resolve().parents[2]
names = [
    "hello", "conditions", "loops", "functions_and_types", "error_handling",
    "beginner_words", "standard_library", "structured_data", "async_events",
]
fixtures = []
for name in names:
    source = (root / "examples" / f"{name}.mini").read_text(encoding="utf-8")
    for optimize in (True, False):
        bytecode = compile_source(source, optimize=optimize)
        output = []
        if name == "async_events":
            asyncio.run(execute_bytecode_async(bytecode, output=output.append, host=FixtureHost()))
        else:
            execute_bytecode(bytecode, output=output.append, host=FixtureHost())
        fixtures.append({"name": f"{name} optimized={optimize}", "bytecode": bytecode, "output": output})
for optimize in (True, False):
    directory = root / "examples/modules"
    bytecode = compile_source((directory / "main.mini").read_text(), optimize=optimize)
    modules = {"math.mini": compile_source((directory / "math.mini").read_text(), optimize=optimize)}
    output = []
    execute_bytecode(bytecode, output=output.append, base_path=directory, host=FixtureHost(),
                     capabilities=Capabilities(read_roots=(directory,)))
    fixtures.append({"name": f"module import optimized={optimize}", "bytecode": bytecode,
                     "output": output, "modules": modules})
Path(sys.argv[1]).write_text(json.dumps(fixtures, ensure_ascii=False), encoding="utf-8")
