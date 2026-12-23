import pytest

from amini import Capabilities, run, run_file
from amini.errors import MiniRuntimeError
from amini.lexer import LexerError, tokenize
from amini.parser import ParserError, parse_program


def test_file_write_requires_explicit_capability(tmp_path):
    program = tmp_path / "main.mini"
    program.write_text(
        'with open("data.txt", "w") as file\n    write(file, "blocked")\nend\n',
        encoding="utf-8",
    )
    with pytest.raises(MiniRuntimeError, match="write access is not permitted"):
        run_file(program)
    assert not (tmp_path / "data.txt").exists()


def test_file_read_and_write_with_granted_roots(tmp_path):
    program = tmp_path / "main.mini"
    program.write_text(
        """with open("data.txt", "w") as output
    write(output, "hello")
end
with open("data.txt", "r") as input
    say read(input)
end
""",
        encoding="utf-8",
    )
    output = []
    run_file(
        program,
        output=output.append,
        capabilities=Capabilities(read_roots=(tmp_path,), write_roots=(tmp_path,)),
    )
    assert output == ["hello"]
    assert (tmp_path / "data.txt").read_text(encoding="utf-8") == "hello"


def test_file_resource_closes_after_runtime_error(tmp_path):
    program = tmp_path / "main.mini"
    program.write_text(
        """try
    with open("data.txt", "w") as file
        write(file, "saved")
        throw "stop now"
    end
catch problem
    say problem
end
with open("data.txt", "r") as file
    say read(file)
end
""",
        encoding="utf-8",
    )
    output = []
    run_file(
        program,
        output=output.append,
        capabilities=Capabilities(read_roots=(tmp_path,), write_roots=(tmp_path,)),
    )
    assert "stop now" in output[0]
    assert output[1] == "saved"


def test_import_cannot_escape_granted_read_root(tmp_path):
    root = tmp_path / "safe"
    root.mkdir()
    outside = tmp_path / "secret.mini"
    outside.write_text('say "secret"\n', encoding="utf-8")
    program = root / "main.mini"
    program.write_text('import "../secret.mini" as secret\n', encoding="utf-8")
    with pytest.raises(MiniRuntimeError, match="read access is not permitted"):
        run_file(program)


def test_symlink_cannot_escape_granted_read_root(tmp_path):
    root = tmp_path / "safe"
    root.mkdir()
    outside = tmp_path / "outside.mini"
    outside.write_text('say "outside"\n', encoding="utf-8")
    (root / "shortcut.mini").symlink_to(outside)
    program = root / "main.mini"
    program.write_text('import "shortcut.mini" as shortcut\n', encoding="utf-8")
    with pytest.raises(MiniRuntimeError, match="read access is not permitted"):
        run_file(program)


def test_import_can_use_an_additional_read_capability(tmp_path):
    source = tmp_path / "source"
    libraries = tmp_path / "libraries"
    source.mkdir()
    libraries.mkdir()
    (libraries / "math.mini").write_text(
        "function twice(value: Number) -> Number\n    return value * 2\nend\n",
        encoding="utf-8",
    )
    program = source / "main.mini"
    program.write_text(
        'import "../libraries/math.mini" as math\nsay math.twice(6)\n',
        encoding="utf-8",
    )
    output = []
    run_file(
        program,
        output=output.append,
        capabilities=Capabilities(read_roots=(source, libraries)),
    )
    assert output == [12]


def test_recursive_function_call_depth_is_limited():
    with pytest.raises(MiniRuntimeError, match="Function call depth limit of 12"):
        run(
            """function repeat(value: Number) -> Number
    return repeat(value + 1)
end
say repeat(0)
""",
            output=lambda _: None,
            max_call_depth=12,
        )


def test_expression_evaluation_depth_is_limited():
    source = "say " + " + ".join("1" for _ in range(100))
    with pytest.raises(MiniRuntimeError, match="Expression depth limit of 24"):
        run(source, output=lambda _: None, max_expression_depth=24)


def test_parser_rejects_excessively_nested_expressions():
    source = "say " + "(" * 300 + "1" + ")" * 300
    with pytest.raises(ParserError, match="Expression nesting limit"):
        parse_program(source)


def test_collection_item_limit_covers_literals_and_map_growth():
    with pytest.raises(MiniRuntimeError, match="Collection item limit of 2"):
        run("say [1, 2, 3]", output=lambda _: None, max_collection_items=2)
    with pytest.raises(MiniRuntimeError, match="Collection item limit of 1"):
        run(
            'set data to {"a": 1}\nset data["b"] to 2',
            output=lambda _: None,
            max_collection_items=1,
        )


def test_string_size_limit_covers_literals_and_concatenation():
    with pytest.raises(MiniRuntimeError, match="String size limit of 3 bytes"):
        run('say "four"', output=lambda _: None, max_string_bytes=3)
    with pytest.raises(MiniRuntimeError, match="String size limit of 3 bytes"):
        run(
            'say "ab" + "cd"',
            output=lambda _: None,
            max_string_bytes=3,
        )


def test_file_resource_size_is_limited(tmp_path):
    (tmp_path / "large.txt").write_text("12345", encoding="utf-8")
    program = tmp_path / "main.mini"
    program.write_text(
        'with open("large.txt", "r") as file\n    say read(file)\nend\n',
        encoding="utf-8",
    )
    with pytest.raises(MiniRuntimeError, match="exceeds 3 byte limit"):
        run_file(
            program,
            output=lambda _: None,
            capabilities=Capabilities(read_roots=(tmp_path,), max_file_bytes=3),
        )


def test_all_configurable_execution_limits_require_positive_integers():
    with pytest.raises(ValueError, match="max_call_depth must be at least 1"):
        run("say 1", max_call_depth=0)
    with pytest.raises(TypeError, match="max_collection_items must be an integer"):
        run("say 1", max_collection_items=True)
    with pytest.raises(ValueError, match="max_output_bytes must be at least 1"):
        run("say 1", max_output_bytes=0)


def test_module_import_depth_is_limited(tmp_path):
    (tmp_path / "main.mini").write_text(
        'import "second.mini" as second\n', encoding="utf-8"
    )
    (tmp_path / "second.mini").write_text(
        'import "third.mini" as third\n', encoding="utf-8"
    )
    (tmp_path / "third.mini").write_text("say 3\n", encoding="utf-8")
    with pytest.raises(MiniRuntimeError, match="Module import depth limit of 2"):
        run_file(tmp_path / "main.mini", max_import_depth=2)


def test_total_collection_allocation_budget_is_shared():
    with pytest.raises(MiniRuntimeError, match="Total collection item limit of 3"):
        run(
            "set first to [1, 2]\nset second to [3, 4]",
            output=lambda _: None,
            max_total_collection_items=3,
        )


def test_integer_size_limit_is_checked_after_arithmetic():
    with pytest.raises(MiniRuntimeError, match="Integer size limit of 8 bits"):
        run("say 255 * 255", output=lambda _: None, max_integer_bits=8)


def test_very_long_numeric_literal_is_a_parser_error():
    with pytest.raises(ParserError, match="Number literal is too large"):
        parse_program("say " + "9" * 1100)


def test_cumulative_string_budget_is_enforced():
    with pytest.raises(MiniRuntimeError, match="Total string allocation limit of 3"):
        run(
            'say "aa"\nsay "bb"',
            output=lambda _: None,
            max_total_string_bytes=3,
        )


def test_non_finite_numeric_literal_is_rejected():
    with pytest.raises(MiniRuntimeError, match="Number must be finite"):
        run("say " + "9" * 400 + ".0", output=lambda _: None)


def test_cyclic_collection_is_type_checked_and_printed_safely():
    output = []
    run(
        """set values to [0]
set values[0] to values
function identity<T>(value: T) -> T
    return value
end
say identity(values)
""",
        output=output.append,
    )
    assert len(output) == 1
    assert output[0][0] is output[0]


def test_repeated_output_has_a_cumulative_limit():
    output = []
    with pytest.raises(MiniRuntimeError, match="Output byte limit of 15"):
        run(
            """set message to "12345"
set count to 0
while count is less than 10
    say message
    set count to count + 1
end
""",
            output=output.append,
            max_output_bytes=15,
        )
    assert output == ["12345"] * 3


def test_source_size_limits_cover_main_and_imported_programs(tmp_path):
    with pytest.raises(MiniRuntimeError, match="Source file size limit of 10 bytes"):
        run("say 123456789", max_source_bytes=10)

    (tmp_path / "main.mini").write_text(
        'import "large.mini" as large\n', encoding="utf-8"
    )
    (tmp_path / "large.mini").write_text("say 12345\n", encoding="utf-8")
    with pytest.raises(MiniRuntimeError, match="Imported file exceeds 4 byte limit"):
        run_file(
            tmp_path / "main.mini",
            capabilities=Capabilities(read_roots=(tmp_path,), max_file_bytes=4),
        )


def test_lexer_rejects_excessive_token_count():
    with pytest.raises(LexerError, match="Token limit of 200000"):
        tokenize("x " * 200_001)


def test_total_source_budget_is_shared_with_imported_modules(tmp_path):
    main_source = 'import "module.mini" as module\n'
    (tmp_path / "main.mini").write_text(main_source, encoding="utf-8")
    (tmp_path / "module.mini").write_text("say 1\n", encoding="utf-8")
    with pytest.raises(MiniRuntimeError, match="Total source size limit"):
        run_file(
            tmp_path / "main.mini",
            max_total_source_bytes=len(main_source.encode("utf-8")) + 1,
        )
