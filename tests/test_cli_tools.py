from amini.cli import main


def test_source_inspection_bytecode_and_package_cli(tmp_path, capsys):
    source = tmp_path / "program.mini"
    source.write_text("say 2 + 3\n", encoding="utf-8")
    bytecode = tmp_path / "program.amb"
    package = tmp_path / "program.ampkg"

    assert main(["--check", str(source)]) == 0
    assert main(["--tokens", str(source)]) == 0
    assert "NUMBER '2'" in capsys.readouterr().out
    assert main(["--ast", str(source)]) == 0
    assert '"statements"' in capsys.readouterr().out
    assert main(["--compile", str(bytecode), str(source)]) == 0
    assert main(["--run-bytecode", str(bytecode)]) == 0
    assert capsys.readouterr().out.strip() == "5"
    assert (
        main(
            [
                "package",
                "pack",
                "--name",
                "cli-demo",
                "--root",
                str(tmp_path),
                "-o",
                str(package),
                str(source),
            ]
        )
        == 0
    )
    assert main(["package", "verify", str(package)]) == 0
    assert "Verified cli-demo" in capsys.readouterr().out
    install_dir = tmp_path / "vendor" / "cli-demo"
    assert main(["package", "install", str(package), str(install_dir)]) == 0
    assert (install_dir / "program.mini").read_text(encoding="utf-8") == "say 2 + 3\n"
