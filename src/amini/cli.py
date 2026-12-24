import argparse
import asyncio
import json
import sys
from pathlib import Path

from . import run_file, run_file_async
from ._version import __version__
from .bytecode import (
    BytecodeVM,
    ast_to_dict,
    compile_source,
    disassemble,
    execute_bytecode_async,
    read_bytecode,
    write_bytecode,
)
from .capabilities import (
    DEFAULT_MAX_FILE_BYTES,
    DEFAULT_MAX_NETWORK_RESPONSE_BYTES,
    DEFAULT_NETWORK_TIMEOUT_SECONDS,
    Capabilities,
)
from .errors import MiniRuntimeError, format_diagnostic
from .lexer import LexerError
from .parser import ParserError, parse_program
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


def main(argv=None) -> int:
    arguments = sys.argv[1:] if argv is None else argv
    if arguments[:1] == ["package"]:
        from .package_cli import main as package_main

        return package_main(arguments[1:])
    parser = argparse.ArgumentParser(
        prog="amini",
        description="Run an A Mini program.",
    )
    parser.add_argument("--version", action="version", version=f"A Mini {__version__}")
    parser.add_argument("file", type=Path, help="Path to the .mini file")
    parser.add_argument(
        "--async",
        dest="async_mode",
        action="store_true",
        help="Run with the cooperative async runtime",
    )
    parser.add_argument("--max-async-tasks", type=int, default=128)
    parser.add_argument("--max-async-wait-seconds", type=float, default=30.0)
    parser.add_argument(
        "--jit",
        dest="use_rust",
        action="store_true",
        help="Run with the Rust VM backend (Cranelift JIT)",
    )
    parser.add_argument(
        "--rust",
        dest="use_rust",
        action="store_true",
        help="Alias for --jit: run with the Rust VM backend",
    )
    parser.add_argument(
        "--no-jit",
        dest="no_jit",
        action="store_true",
        help="Disable the Cranelift JIT when using the Rust VM backend",
    )
    parser.add_argument(
        "--check", action="store_true", help="Parse and validate a source file"
    )
    parser.add_argument(
        "--type-check", action="store_true", help="Run optional static type analysis"
    )
    parser.add_argument("--format", action="store_true", help="Print formatted source")
    parser.add_argument(
        "--write", action="store_true", help="Write formatted source to the input file"
    )
    parser.add_argument(
        "--tokens", action="store_true", help="Print source tokens and locations"
    )
    parser.add_argument(
        "--ast", action="store_true", help="Print the parsed AST as JSON"
    )
    parser.add_argument(
        "--compile",
        dest="compile_output",
        type=Path,
        metavar="OUTPUT",
        help="Compile source to portable .amb bytecode",
    )
    parser.add_argument(
        "--run-bytecode", action="store_true", help="Run the input as .amb bytecode"
    )
    parser.add_argument(
        "--disassemble", action="store_true", help="Print bytecode instructions"
    )
    parser.add_argument(
        "--no-optimize", action="store_true", help="Disable bytecode constant folding"
    )
    parser.add_argument(
        "--trace", action="store_true", help="Trace bytecode while executing"
    )
    parser.add_argument(
        "--allow-read",
        action="append",
        type=Path,
        default=[],
        metavar="DIR",
        help="Grant file read/import access within DIR (repeatable)",
    )
    parser.add_argument(
        "--allow-write",
        action="append",
        type=Path,
        default=[],
        metavar="DIR",
        help="Grant file write access within DIR (repeatable)",
    )
    parser.add_argument(
        "--allow-network-host",
        action="append",
        default=[],
        metavar="HOST",
        help="Grant HTTP access to this exact host (repeatable)",
    )
    parser.add_argument(
        "--allow-env",
        action="append",
        default=[],
        metavar="NAME",
        help="Grant access to this exact environment variable (repeatable)",
    )
    parser.add_argument(
        "--allow-gui",
        action="store_true",
        help="Allow GUI operations when the selected host provides a GUI backend",
    )
    parser.add_argument(
        "--max-network-response-bytes",
        type=int,
        default=DEFAULT_MAX_NETWORK_RESPONSE_BYTES,
    )
    parser.add_argument(
        "--network-timeout-seconds",
        type=float,
        default=DEFAULT_NETWORK_TIMEOUT_SECONDS,
    )
    parser.add_argument("--max-steps", type=int, default=DEFAULT_MAX_STEPS)
    parser.add_argument("--max-call-depth", type=int, default=DEFAULT_MAX_CALL_DEPTH)
    parser.add_argument(
        "--max-import-depth", type=int, default=DEFAULT_MAX_IMPORT_DEPTH
    )
    parser.add_argument(
        "--max-expression-depth",
        type=int,
        default=DEFAULT_MAX_EXPRESSION_DEPTH,
    )
    parser.add_argument(
        "--max-collection-items",
        type=int,
        default=DEFAULT_MAX_COLLECTION_ITEMS,
    )
    parser.add_argument(
        "--max-string-bytes", type=int, default=DEFAULT_MAX_STRING_BYTES
    )
    parser.add_argument("--max-file-bytes", type=int, default=DEFAULT_MAX_FILE_BYTES)
    parser.add_argument(
        "--max-integer-bits", type=int, default=DEFAULT_MAX_INTEGER_BITS
    )
    parser.add_argument(
        "--max-total-collection-items",
        type=int,
        default=DEFAULT_MAX_TOTAL_COLLECTION_ITEMS,
    )
    parser.add_argument(
        "--max-total-string-bytes",
        type=int,
        default=DEFAULT_MAX_TOTAL_STRING_BYTES,
    )
    parser.add_argument(
        "--max-output-bytes", type=int, default=DEFAULT_MAX_OUTPUT_BYTES
    )
    parser.add_argument(
        "--max-source-bytes", type=int, default=DEFAULT_MAX_SOURCE_BYTES
    )
    parser.add_argument(
        "--max-total-source-bytes",
        type=int,
        default=DEFAULT_MAX_TOTAL_SOURCE_BYTES,
    )
    args = parser.parse_args(arguments)

    source_modes = [
        args.check,
        args.type_check,
        args.tokens,
        args.ast,
        args.format,
        args.compile_output is not None,
    ]
    if args.write and not args.format:
        parser.error("--write requires --format")
    if sum(source_modes) > 1 or (args.run_bytecode and any(source_modes)):
        parser.error("choose only one source inspection, compilation, or bytecode mode")
    if args.disassemble and args.trace:
        parser.error("--disassemble and --trace cannot be combined")
    if (args.check or args.type_check or args.tokens or args.ast or args.format) and (
        args.disassemble or args.trace
    ):
        parser.error(
            "source inspection modes cannot be combined with bytecode execution"
        )
    if args.compile_output and (args.disassemble or args.trace):
        parser.error("--compile cannot be combined with --disassemble or --trace")
    if args.async_mode and (any(source_modes) or args.disassemble or args.trace):
        parser.error("async mode cannot be combined with bytecode tooling")
    if (
        args.no_optimize
        and not (args.compile_output or args.disassemble or args.trace)
        or args.no_optimize
        and args.run_bytecode
    ):
        parser.error("--no-optimize requires --compile, --disassemble, or --trace")
    if args.use_rust and (
        args.check
        or args.type_check
        or args.tokens
        or args.ast
        or args.format
        or args.compile_output is not None
        or args.disassemble
        or args.trace
    ):
        parser.error("the Rust backend cannot be combined with bytecode tooling")
    if args.use_rust and args.async_mode:
        parser.error("the Rust backend cannot be combined with async mode")
    if args.no_jit:
        args.use_rust = True

    try:
        file_path = args.file.resolve()
        if args.run_bytecode:
            bytecode = read_bytecode(file_path)
        else:
            bytecode = None

        if args.run_bytecode and args.disassemble:
            print(disassemble(bytecode))
            return 0

        if (
            args.check
            or args.type_check
            or args.tokens
            or args.ast
            or args.format
            or args.compile_output
            or args.disassemble
            or args.trace
            and not args.run_bytecode
        ):
            with file_path.open("rb") as source_file:
                source_bytes = source_file.read(args.max_source_bytes + 1)
            if len(source_bytes) > args.max_source_bytes:
                raise ValueError(
                    f"Source file exceeds {args.max_source_bytes} byte limit"
                )
            source = source_bytes.decode("utf-8")
            if args.format:
                from .formatter import format_source

                formatted = format_source(source)
                if args.write:
                    file_path.write_text(formatted, encoding="utf-8")
                else:
                    sys.stdout.write(formatted)
                return 0
            if args.type_check:
                from .type_checker import check_source

                diagnostics = check_source(source, base_path=file_path.parent)
                for diagnostic in diagnostics:
                    print(f"{file_path}: {diagnostic}", file=sys.stderr)
                return int(bool(diagnostics))
            if args.tokens:
                from .lexer import tokenize

                for token in tokenize(source):
                    print(
                        f"{token.line}:{token.column} {token.kind.name} {token.value!r}"
                    )
                return 0
            if args.check or args.ast:
                program = parse_program(source)
                if args.ast:
                    print(
                        json.dumps(ast_to_dict(program), ensure_ascii=False, indent=2)
                    )
                return 0
            if bytecode is None and (
                args.compile_output or args.disassemble or args.trace
            ):
                bytecode = compile_source(source, optimize=not args.no_optimize)
            if args.compile_output:
                write_bytecode(args.compile_output, bytecode)
                return 0
            if args.disassemble:
                print(disassemble(bytecode))
                return 0
        if args.trace:
            capabilities = Capabilities(
                read_roots=(file_path.parent, *args.allow_read),
                write_roots=tuple(args.allow_write),
                max_file_bytes=args.max_file_bytes,
                network_hosts=tuple(args.allow_network_host),
                environment_names=tuple(args.allow_env),
                allow_gui=args.allow_gui,
                max_network_response_bytes=args.max_network_response_bytes,
                network_timeout_seconds=args.network_timeout_seconds,
            )
            runtime = Runtime(
                output=print,
                max_steps=args.max_steps,
                base_path=file_path.parent,
                capabilities=capabilities,
            )
            runtime.source_path = file_path
            if not args.run_bytecode:
                runtime.source_text = source
            BytecodeVM(
                bytecode,
                runtime=runtime,
                trace=lambda line: print(line, file=sys.stderr),
            ).run()
            return 0

        if args.use_rust:
            from .rust_backend import (
                RustBackendError,
                run_bytecode as run_bytecode_via_rust,
                run_source,
            )

            try:
                if args.run_bytecode:
                    from .bytecode import encode_bytecode

                    result = run_bytecode_via_rust(
                        encode_bytecode(bytecode),
                        no_jit=args.no_jit,
                        max_steps=args.max_steps,
                    )
                else:
                    with file_path.open("rb") as source_file:
                        source_bytes = source_file.read(args.max_source_bytes + 1)
                    if len(source_bytes) > args.max_source_bytes:
                        raise ValueError(
                            f"Source file exceeds {args.max_source_bytes} byte limit"
                        )
                    result = run_source(
                        source_bytes.decode("utf-8"),
                        no_jit=args.no_jit,
                        max_steps=args.max_steps,
                    )
            except RustBackendError as error:
                print(f"amini: {error}", file=sys.stderr)
                return 1
            except OSError as error:
                print(f"amini: {error}", file=sys.stderr)
                return 1
            sys.stdout.write(result)
            return 0

        capabilities = Capabilities(
            read_roots=(file_path.parent, *args.allow_read),
            write_roots=tuple(args.allow_write),
            max_file_bytes=args.max_file_bytes,
            network_hosts=tuple(args.allow_network_host),
            environment_names=tuple(args.allow_env),
            allow_gui=args.allow_gui,
            max_network_response_bytes=args.max_network_response_bytes,
            network_timeout_seconds=args.network_timeout_seconds,
        )
        options = {
            "capabilities": capabilities,
            "max_steps": args.max_steps,
            "max_call_depth": args.max_call_depth,
            "max_import_depth": args.max_import_depth,
            "max_expression_depth": args.max_expression_depth,
            "max_collection_items": args.max_collection_items,
            "max_string_bytes": args.max_string_bytes,
            "max_integer_bits": args.max_integer_bits,
            "max_total_collection_items": args.max_total_collection_items,
            "max_total_string_bytes": args.max_total_string_bytes,
            "max_output_bytes": args.max_output_bytes,
            "max_source_bytes": args.max_source_bytes,
            "max_total_source_bytes": args.max_total_source_bytes,
        }
        if args.run_bytecode:
            if args.async_mode:
                from .async_runtime import AsyncRuntime

                runtime = AsyncRuntime(
                    output=print,
                    max_steps=args.max_steps,
                    base_path=file_path.parent,
                    capabilities=capabilities,
                    max_call_depth=args.max_call_depth,
                    max_import_depth=args.max_import_depth,
                    max_expression_depth=args.max_expression_depth,
                    max_collection_items=args.max_collection_items,
                    max_string_bytes=args.max_string_bytes,
                    max_integer_bits=args.max_integer_bits,
                    max_total_collection_items=args.max_total_collection_items,
                    max_total_string_bytes=args.max_total_string_bytes,
                    max_output_bytes=args.max_output_bytes,
                    max_async_tasks=args.max_async_tasks,
                    max_async_wait_seconds=args.max_async_wait_seconds,
                )
                runtime.source_path = file_path
                asyncio.run(execute_bytecode_async(bytecode, runtime=runtime))
            else:
                runtime = Runtime(
                    output=print,
                    max_steps=args.max_steps,
                    base_path=file_path.parent,
                    capabilities=capabilities,
                    max_call_depth=args.max_call_depth,
                    max_import_depth=args.max_import_depth,
                    max_expression_depth=args.max_expression_depth,
                    max_collection_items=args.max_collection_items,
                    max_string_bytes=args.max_string_bytes,
                    max_integer_bits=args.max_integer_bits,
                    max_total_collection_items=args.max_total_collection_items,
                    max_total_string_bytes=args.max_total_string_bytes,
                    max_output_bytes=args.max_output_bytes,
                )
                runtime.source_path = file_path
                BytecodeVM(
                    bytecode,
                    runtime=runtime,
                    trace=(lambda line: print(line, file=sys.stderr))
                    if args.trace
                    else None,
                ).run()
        elif args.async_mode:
            options.update(
                max_async_tasks=args.max_async_tasks,
                max_async_wait_seconds=args.max_async_wait_seconds,
            )
            asyncio.run(run_file_async(file_path, **options))
        else:
            run_file(file_path, **options)
    except OSError as error:
        print(f"amini: {error}", file=sys.stderr)
        return 1
    except (LexerError, ParserError, MiniRuntimeError, TypeError, ValueError) as error:
        if hasattr(error, "location") or hasattr(error, "line"):
            print(
                format_diagnostic(error, file_path, locals().get("source")),
                file=sys.stderr,
            )
        else:
            print(f"amini: {error}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
