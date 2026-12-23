from ._version import __version__
from .bytecode import (
    AsyncBytecodeVM,
    BytecodeVM,
    compile_file,
    compile_source,
    disassemble,
    execute_bytecode,
    execute_bytecode_async,
    read_bytecode,
    write_bytecode,
)
from .host import HostServices
from .runtime import (
    DEFAULT_MAX_CALL_DEPTH,
    DEFAULT_MAX_COLLECTION_ITEMS,
    DEFAULT_MAX_EXPRESSION_DEPTH,
    DEFAULT_MAX_IMPORT_DEPTH,
    DEFAULT_MAX_INTEGER_BITS,
    DEFAULT_MAX_OUTPUT_BYTES,
    DEFAULT_MAX_SOURCE_BYTES,
    DEFAULT_MAX_STEPS,
    DEFAULT_MAX_STRING_BYTES,
    DEFAULT_MAX_TOTAL_COLLECTION_ITEMS,
    DEFAULT_MAX_TOTAL_SOURCE_BYTES,
    DEFAULT_MAX_TOTAL_STRING_BYTES,
    Runtime,
)

__all__ = [
    "__version__",
    "AsyncRuntime",
    "AsyncBytecodeVM",
    "BytecodeVM",
    "Capabilities",
    "HostServices",
    "PythonHostServices",
    "Runtime",
    "compile_file",
    "compile_source",
    "disassemble",
    "execute_bytecode",
    "execute_bytecode_async",
    "read_bytecode",
    "run",
    "run_async",
    "run_file",
    "run_file_async",
    "write_bytecode",
]


def run(
    source: str,
    output=print,
    *,
    max_steps: int = DEFAULT_MAX_STEPS,
    module_path=None,
    capabilities=None,
    host: HostServices | None = None,
    max_call_depth: int = DEFAULT_MAX_CALL_DEPTH,
    max_import_depth: int = DEFAULT_MAX_IMPORT_DEPTH,
    max_expression_depth: int = DEFAULT_MAX_EXPRESSION_DEPTH,
    max_collection_items: int = DEFAULT_MAX_COLLECTION_ITEMS,
    max_string_bytes: int = DEFAULT_MAX_STRING_BYTES,
    max_integer_bits: int = DEFAULT_MAX_INTEGER_BITS,
    max_total_collection_items: int = DEFAULT_MAX_TOTAL_COLLECTION_ITEMS,
    max_total_string_bytes: int = DEFAULT_MAX_TOTAL_STRING_BYTES,
    max_output_bytes: int = DEFAULT_MAX_OUTPUT_BYTES,
    max_source_bytes: int = DEFAULT_MAX_SOURCE_BYTES,
    max_total_source_bytes: int = DEFAULT_MAX_TOTAL_SOURCE_BYTES,
) -> None:
    """Parse and execute a program with explicit host capabilities and limits."""
    if host is None:
        from .host import default_host

        host = default_host()
    base_path, import_stack = host.module_context(module_path)
    if capabilities is None:
        capabilities = host.default_capabilities(module_path)
    runtime = Runtime(
        output=output,
        max_steps=max_steps,
        base_path=base_path,
        capabilities=capabilities,
        host=host,
        max_call_depth=max_call_depth,
        max_import_depth=max_import_depth,
        max_expression_depth=max_expression_depth,
        max_collection_items=max_collection_items,
        max_string_bytes=max_string_bytes,
        max_integer_bits=max_integer_bits,
        max_total_collection_items=max_total_collection_items,
        max_total_string_bytes=max_total_string_bytes,
        max_output_bytes=max_output_bytes,
        max_source_bytes=max_source_bytes,
        max_total_source_bytes=max_total_source_bytes,
        _import_stack=import_stack,
    )
    runtime.execute_source(source)


def run_file(
    path,
    output=print,
    *,
    max_steps: int = DEFAULT_MAX_STEPS,
    capabilities=None,
    host: HostServices | None = None,
    max_call_depth: int = DEFAULT_MAX_CALL_DEPTH,
    max_import_depth: int = DEFAULT_MAX_IMPORT_DEPTH,
    max_expression_depth: int = DEFAULT_MAX_EXPRESSION_DEPTH,
    max_collection_items: int = DEFAULT_MAX_COLLECTION_ITEMS,
    max_string_bytes: int = DEFAULT_MAX_STRING_BYTES,
    max_integer_bits: int = DEFAULT_MAX_INTEGER_BITS,
    max_total_collection_items: int = DEFAULT_MAX_TOTAL_COLLECTION_ITEMS,
    max_total_string_bytes: int = DEFAULT_MAX_TOTAL_STRING_BYTES,
    max_output_bytes: int = DEFAULT_MAX_OUTPUT_BYTES,
    max_source_bytes: int = DEFAULT_MAX_SOURCE_BYTES,
    max_total_source_bytes: int = DEFAULT_MAX_TOTAL_SOURCE_BYTES,
) -> None:
    """Read and execute a file, resolving imports relative to that file."""
    from pathlib import Path

    if isinstance(max_source_bytes, bool) or not isinstance(max_source_bytes, int):
        raise TypeError("max_source_bytes must be an integer")
    if max_source_bytes < 1:
        raise ValueError("max_source_bytes must be at least 1")
    file_path = Path(path).resolve()
    with file_path.open("rb") as source_file:
        source_bytes = source_file.read(max_source_bytes + 1)
    if len(source_bytes) > max_source_bytes:
        from .ast_nodes import SourceLocation
        from .errors import MiniRuntimeError

        raise MiniRuntimeError(
            f"Source file size limit of {max_source_bytes} bytes exceeded",
            SourceLocation(1, 1),
        )
    try:
        source = source_bytes.decode("utf-8")
    except UnicodeDecodeError as error:
        from .ast_nodes import SourceLocation
        from .errors import MiniRuntimeError

        raise MiniRuntimeError(
            f"Source file is not valid UTF-8: {error}", SourceLocation(1, 1)
        ) from error
    run(
        source,
        output,
        max_steps=max_steps,
        module_path=file_path,
        capabilities=capabilities,
        host=host,
        max_call_depth=max_call_depth,
        max_import_depth=max_import_depth,
        max_expression_depth=max_expression_depth,
        max_collection_items=max_collection_items,
        max_string_bytes=max_string_bytes,
        max_integer_bits=max_integer_bits,
        max_total_collection_items=max_total_collection_items,
        max_total_string_bytes=max_total_string_bytes,
        max_output_bytes=max_output_bytes,
        max_source_bytes=max_source_bytes,
        max_total_source_bytes=max_total_source_bytes,
    )


async def run_async(
    source: str,
    output=print,
    *,
    max_steps: int = DEFAULT_MAX_STEPS,
    module_path=None,
    capabilities=None,
    host: HostServices | None = None,
    max_call_depth: int = DEFAULT_MAX_CALL_DEPTH,
    max_import_depth: int = DEFAULT_MAX_IMPORT_DEPTH,
    max_expression_depth: int = DEFAULT_MAX_EXPRESSION_DEPTH,
    max_collection_items: int = DEFAULT_MAX_COLLECTION_ITEMS,
    max_string_bytes: int = DEFAULT_MAX_STRING_BYTES,
    max_integer_bits: int = DEFAULT_MAX_INTEGER_BITS,
    max_total_collection_items: int = DEFAULT_MAX_TOTAL_COLLECTION_ITEMS,
    max_total_string_bytes: int = DEFAULT_MAX_TOTAL_STRING_BYTES,
    max_output_bytes: int = DEFAULT_MAX_OUTPUT_BYTES,
    max_source_bytes: int = DEFAULT_MAX_SOURCE_BYTES,
    max_total_source_bytes: int = DEFAULT_MAX_TOTAL_SOURCE_BYTES,
    max_async_tasks: int = 128,
    max_async_wait_seconds: float = 30.0,
) -> None:
    """Execute A Mini source with cooperative async tasks and events."""
    from .async_runtime import AsyncRuntime

    if host is None:
        from .host import default_host

        host = default_host()
    base_path, import_stack = host.module_context(module_path)
    if capabilities is None:
        capabilities = host.default_capabilities(module_path)
    runtime = AsyncRuntime(
        output=output,
        max_steps=max_steps,
        base_path=base_path,
        capabilities=capabilities,
        host=host,
        max_call_depth=max_call_depth,
        max_import_depth=max_import_depth,
        max_expression_depth=max_expression_depth,
        max_collection_items=max_collection_items,
        max_string_bytes=max_string_bytes,
        max_integer_bits=max_integer_bits,
        max_total_collection_items=max_total_collection_items,
        max_total_string_bytes=max_total_string_bytes,
        max_output_bytes=max_output_bytes,
        max_source_bytes=max_source_bytes,
        max_total_source_bytes=max_total_source_bytes,
        _import_stack=import_stack,
        max_async_tasks=max_async_tasks,
        max_async_wait_seconds=max_async_wait_seconds,
    )
    await runtime.execute_source_async(source)
    await runtime.join_tasks()


async def run_file_async(path, output=print, **options) -> None:
    """Read and execute a file using the async runtime."""
    from pathlib import Path

    max_source_bytes = options.get("max_source_bytes", DEFAULT_MAX_SOURCE_BYTES)
    if isinstance(max_source_bytes, bool) or not isinstance(max_source_bytes, int):
        raise TypeError("max_source_bytes must be an integer")
    if max_source_bytes < 1:
        raise ValueError("max_source_bytes must be at least 1")
    file_path = Path(path).resolve()
    with file_path.open("rb") as source_file:
        source_bytes = source_file.read(max_source_bytes + 1)
    if len(source_bytes) > max_source_bytes:
        from .ast_nodes import SourceLocation
        from .errors import MiniRuntimeError

        raise MiniRuntimeError(
            f"Source file size limit of {max_source_bytes} bytes exceeded",
            SourceLocation(1, 1),
        )
    try:
        source = source_bytes.decode("utf-8")
    except UnicodeDecodeError as error:
        from .ast_nodes import SourceLocation
        from .errors import MiniRuntimeError

        raise MiniRuntimeError(
            f"Source file is not valid UTF-8: {error}", SourceLocation(1, 1)
        ) from error
    await run_async(source, output, module_path=file_path, **options)


def __getattr__(name):
    if name == "AsyncRuntime":
        from .async_runtime import AsyncRuntime

        return AsyncRuntime
    if name == "Capabilities":
        from .capabilities import Capabilities

        return Capabilities
    if name == "PythonHostServices":
        from .python_host import PythonHostServices

        return PythonHostServices
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
