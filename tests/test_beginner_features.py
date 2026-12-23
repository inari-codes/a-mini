import json

from amini import run
from amini.cli import main
from amini.packages import build_package
from amini.registry import Registry, add_release, matches
from amini.type_checker import check_source


def test_beginner_words_and_custom_aliases():
    output = []
    run(
        """alias shout to upper
alias display to say
define greeting(name)
    return shout(name)
finish
let name be "Ada"
if true
    display greeting(name)
otherwise
    print "hello"
finish
""",
        output=output.append,
    )
    assert output == ["ADA"]


def test_type_checker_and_cli(tmp_path, capsys):
    good = """function first<T>(items: List<T>) -> T
    return items[0]
end
say first(["hello"])
"""
    assert check_source(good) == []
    bad = """function double(value: Integer) -> Integer
    return "wrong"
end
say double("wrong")
if 4
    say 1
end
"""
    diagnostics = check_source(bad)
    assert len(diagnostics) == 3
    source = tmp_path / "bad.mini"
    source.write_text(bad, encoding="utf-8")
    assert main(["--type-check", str(source)]) == 1
    assert "Expected Integer, got String" in capsys.readouterr().err


def test_registry_backtracks_and_installs(tmp_path):
    source = tmp_path / "main.mini"
    source.write_text("say 42", encoding="utf-8")
    index = tmp_path / "index.json"
    for name, version, deps in [
        ("app", "2.0.0", ["lib@^2.0.0"]),
        ("app", "1.0.0", ["lib@^1.0.0"]),
        ("lib", "1.4.0", []),
        ("lib", "2.1.0", []),
    ]:
        archive = tmp_path / f"{name}-{version}.ampkg"
        build_package([source], archive, name=name, version=version, root=tmp_path)
        add_release(index, archive, deps)
    registry = Registry(index)
    result = registry.resolve(["app", "lib@<2.0.0"])
    assert result["app"]["version"] == "1.0.0"
    assert matches("1.4.0", "^1.2.0")
    target = tmp_path / "vendor"
    assert registry.install(["app", "lib@<2.0.0"], target) == {
        "app": "1.0.0",
        "lib": "1.4.0",
    }
    assert (target / "app" / "main.mini").read_text() == "say 42"
    assert json.loads((target / "amini-lock.json").read_text())["lib"] == "1.4.0"


def test_alias_chains_and_cycles():
    import pytest

    from amini.parser import ParserError

    output = []
    run(
        'alias first to second\nalias second to upper\nsay first("hello")',
        output=output.append,
    )
    assert output == ["HELLO"]
    with pytest.raises(ParserError, match="refer to itself"):
        run("alias first to second\nalias second to first")


def test_remote_registry_index_and_archive(tmp_path, monkeypatch):
    from io import BytesIO

    import amini.registry as registry_module

    source = tmp_path / "main.mini"
    source.write_text("say 7", encoding="utf-8")
    archive = tmp_path / "demo.ampkg"
    build_package([source], archive, name="demo", version="1.0.0", root=tmp_path)
    index = json.dumps(
        {
            "packages": {
                "demo": [
                    {"version": "1.0.0", "archive": "demo.ampkg", "dependencies": {}}
                ]
            }
        }
    ).encode()
    resources = {
        "https://example.test/index.json": index,
        "https://example.test/demo.ampkg": archive.read_bytes(),
    }
    monkeypatch.setattr(
        registry_module, "urlopen", lambda url, timeout: BytesIO(resources[url])
    )
    registry = Registry("https://example.test/index.json")
    assert registry.install(["demo"], tmp_path / "vendor") == {"demo": "1.0.0"}
    assert (tmp_path / "vendor/demo/main.mini").read_text() == "say 7"
