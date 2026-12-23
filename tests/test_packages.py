import json
import zipfile

import pytest

from amini.package_cli import main
from amini.packages import (
    MANIFEST_NAME,
    build_package,
    inspect_package,
    install_package,
)


def test_reproducible_offline_package_and_verification(tmp_path, capsys):
    root = tmp_path / "project"
    root.mkdir()
    (root / "main.mini").write_text('say "packaged"\n', encoding="utf-8")
    (root / "README.md").write_text("demo\n", encoding="utf-8")
    first, second = tmp_path / "first.ampkg", tmp_path / "second.ampkg"
    manifest = build_package(
        [root / "main.mini", root / "README.md"],
        first,
        name="demo",
        version="1.2.3",
        root=root,
    )
    build_package(
        [root / "README.md", root / "main.mini"],
        second,
        name="demo",
        version="1.2.3",
        root=root,
    )
    assert first.read_bytes() == second.read_bytes()
    assert inspect_package(first) == manifest
    assert main(["verify", str(first)]) == 0
    assert "Verified demo 1.2.3" in capsys.readouterr().out


def test_package_rejects_tampered_contents(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    source = root / "app.mini"
    source.write_text("say 1", encoding="utf-8")
    archive_path = tmp_path / "app.ampkg"
    build_package([source], archive_path, name="app", root=root)
    tampered = tmp_path / "tampered.ampkg"
    with (
        zipfile.ZipFile(archive_path) as original,
        zipfile.ZipFile(tampered, "w", compression=zipfile.ZIP_DEFLATED) as altered,
    ):
        altered.writestr(MANIFEST_NAME, original.read(MANIFEST_NAME))
        altered.writestr("app.mini", "say 2")
    with pytest.raises(ValueError, match="hash mismatch"):
        inspect_package(tampered)


def test_install_package_verifies_and_writes_only_to_new_destination(tmp_path):
    root = tmp_path / "project"
    nested = root / "examples"
    nested.mkdir(parents=True)
    (nested / "app.mini").write_text("say 42", encoding="utf-8")
    archive = tmp_path / "install.ampkg"
    build_package([nested / "app.mini"], archive, name="installed", root=root)
    target = tmp_path / "installed"
    manifest = install_package(archive, target)
    assert manifest["name"] == "installed"
    assert (target / "examples" / "app.mini").read_text(encoding="utf-8") == "say 42"
    with pytest.raises(FileExistsError, match="already exists"):
        install_package(archive, target)


def test_package_rejects_path_traversal_and_invalid_input(tmp_path):
    bad = tmp_path / "bad.ampkg"
    manifest = {
        "format": "amini-package",
        "version": 1,
        "name": "bad",
        "package_version": "0.1.0",
        "files": [{"path": "../outside", "size": 1, "sha256": "0" * 64}],
    }
    with zipfile.ZipFile(bad, "w") as archive:
        archive.writestr(MANIFEST_NAME, json.dumps(manifest))
        archive.writestr("../outside", "x")
    with pytest.raises(ValueError, match="Unsafe package path"):
        inspect_package(bad)

    outside_file = tmp_path / "outside.mini"
    outside_file.write_text("say 1", encoding="utf-8")
    with pytest.raises(ValueError, match="within root"):
        build_package(
            [outside_file],
            tmp_path / "out.ampkg",
            name="bad",
            root=tmp_path / "root",
        )
