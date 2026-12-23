"""Safe, reproducible offline A Mini package archives."""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

PACKAGE_FORMAT = "amini-package"
PACKAGE_VERSION = 1
MAX_PACKAGE_FILE_BYTES = 10 * 1_048_576
MAX_PACKAGE_TOTAL_BYTES = 50 * 1_048_576
MAX_PACKAGE_FILES = 1000
MANIFEST_NAME = "amini-package.json"


def _safe_member(name):
    path = PurePosixPath(name)
    if (
        not name
        or path.is_absolute()
        or ".." in path.parts
        or "\\" in name
        or name == MANIFEST_NAME
    ):
        raise ValueError(f"Unsafe package path: {name!r}")
    return path.as_posix()


def build_package(files, output, *, name, version="0.1.0", root=None):
    """Create a reproducible ZIP package from explicitly selected project files."""
    if (
        not isinstance(name, str)
        or re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", name) is None
    ):
        raise ValueError("Package name must be 1..64 simple identifier characters")
    if (
        not isinstance(version, str)
        or re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version) is None
    ):
        raise ValueError("Package version must use numeric major.minor.patch format")
    root_path = Path.cwd().resolve() if root is None else Path(root).resolve()
    entries = {}
    total = 0
    for file_path in files:
        resolved = Path(file_path).resolve(strict=True)
        if not resolved.is_relative_to(root_path) or not resolved.is_file():
            raise ValueError(f"Package input must be a file within root: {file_path}")
        relative = resolved.relative_to(root_path).as_posix()
        member = _safe_member(relative)
        if member in entries:
            raise ValueError(f"Duplicate package path: {member}")
        with resolved.open("rb") as source:
            contents = source.read(MAX_PACKAGE_FILE_BYTES + 1)
        if len(contents) > MAX_PACKAGE_FILE_BYTES:
            raise ValueError(
                f"Package file exceeds {MAX_PACKAGE_FILE_BYTES} bytes: {member}"
            )
        total += len(contents)
        if total > MAX_PACKAGE_TOTAL_BYTES:
            raise ValueError(
                f"Package files exceed {MAX_PACKAGE_TOTAL_BYTES} total bytes"
            )
        entries[member] = contents
    if not entries or len(entries) > MAX_PACKAGE_FILES:
        raise ValueError(f"Package must contain 1..{MAX_PACKAGE_FILES} files")
    manifest = {
        "format": PACKAGE_FORMAT,
        "version": PACKAGE_VERSION,
        "name": name,
        "package_version": version,
        "files": [
            {
                "path": member,
                "size": len(contents),
                "sha256": hashlib.sha256(contents).hexdigest(),
            }
            for member, contents in sorted(entries.items())
        ],
    }
    manifest_bytes = json.dumps(
        manifest, sort_keys=True, ensure_ascii=False, separators=(",", ":")
    ).encode("utf-8")
    output_path = Path(output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        _write_reproducible(archive, MANIFEST_NAME, manifest_bytes)
        for member, contents in sorted(entries.items()):
            _write_reproducible(archive, member, contents)
    return manifest


def _write_reproducible(archive, name, contents):
    info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
    info.compress_type = zipfile.ZIP_DEFLATED
    info.create_system = 3
    info.external_attr = (stat.S_IFREG | 0o644) << 16
    archive.writestr(info, contents)


def inspect_package(path):
    """Read and validate package structure, manifest, and file hashes."""
    package_path = Path(path)
    if package_path.stat().st_size > MAX_PACKAGE_TOTAL_BYTES + 2 * 1_048_576:
        raise ValueError("Package archive exceeds size limit")
    try:
        with zipfile.ZipFile(package_path) as archive:
            infos = archive.infolist()
            names = [info.filename for info in infos]
            if len(names) != len(set(names)):
                raise ValueError("Package contains duplicate entries")
            if len(infos) > MAX_PACKAGE_FILES + 1 or MANIFEST_NAME not in names:
                raise ValueError("Package has an invalid file count or no manifest")
            total = 0
            for info in infos:
                _safe_member(info.filename) if info.filename != MANIFEST_NAME else None
                mode = info.external_attr >> 16
                if stat.S_ISLNK(mode) or info.is_dir():
                    raise ValueError("Package may contain only regular files")
                if (
                    info.file_size > MAX_PACKAGE_FILE_BYTES
                    and info.filename != MANIFEST_NAME
                ):
                    raise ValueError(f"Package file is too large: {info.filename}")
                total += info.file_size
            if total > MAX_PACKAGE_TOTAL_BYTES + 1_048_576:
                raise ValueError("Uncompressed package exceeds size limit")
            manifest_info = archive.getinfo(MANIFEST_NAME)
            if manifest_info.file_size > 1_048_576:
                raise ValueError("Package manifest exceeds size limit")
            with archive.open(MANIFEST_NAME) as manifest_file:
                manifest_bytes = manifest_file.read(1_048_577)
            if len(manifest_bytes) > 1_048_576:
                raise ValueError("Package manifest exceeds size limit")
            manifest = json.loads(manifest_bytes.decode("utf-8"))
            _validate_manifest(manifest, set(names) - {MANIFEST_NAME})
            for entry in manifest["files"]:
                member = entry["path"]
                with archive.open(member) as packaged_file:
                    content = packaged_file.read(MAX_PACKAGE_FILE_BYTES + 1)
                if len(content) != entry["size"]:
                    raise ValueError(f"Package size mismatch: {member}")
                if hashlib.sha256(content).hexdigest() != entry["sha256"]:
                    raise ValueError(f"Package hash mismatch: {member}")
            return manifest
    except (zipfile.BadZipFile, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError(f"Invalid A Mini package: {error}") from error


def _validate_manifest(manifest, archive_members):
    if not isinstance(manifest, dict) or manifest.get("format") != PACKAGE_FORMAT:
        raise ValueError("Not an A Mini package")
    if (
        type(manifest.get("version")) is not int
        or manifest["version"] != PACKAGE_VERSION
    ):
        raise ValueError("Unsupported A Mini package version")
    if not isinstance(manifest.get("files"), list) or not manifest["files"]:
        raise ValueError("Package manifest has no files")
    paths = set()
    total = 0
    for entry in manifest["files"]:
        if not isinstance(entry, dict):
            raise TypeError("Invalid package file entry")
        member = _safe_member(entry.get("path"))
        size = entry.get("size")
        digest = entry.get("sha256")
        if member in paths or member not in archive_members:
            raise ValueError(f"Missing or duplicate package member: {member}")
        if type(size) is not int or not 0 <= size <= MAX_PACKAGE_FILE_BYTES:
            raise ValueError(f"Invalid package size for: {member}")
        if not isinstance(digest, str) or re.fullmatch(r"[0-9a-f]{64}", digest) is None:
            raise ValueError(f"Invalid package checksum for: {member}")
        paths.add(member)
        total += size
    if paths != archive_members:
        raise ValueError("Package archive contains unlisted files")
    if total > MAX_PACKAGE_TOTAL_BYTES:
        raise ValueError("Package exceeds total file size limit")
    for member in paths:
        parent = PurePosixPath(member).parent
        while str(parent) != ".":
            if parent.as_posix() in paths:
                raise ValueError(f"Package path is both a file and directory: {parent}")
            parent = parent.parent


def install_package(path, destination):
    """Verify and atomically install a bundle into a new directory."""
    package_path = Path(path)
    manifest = inspect_package(package_path)
    target = Path(destination).resolve()
    if target.exists():
        raise FileExistsError(f"Install destination already exists: {target}")
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(
        prefix=".amini-package-", dir=target.parent
    ) as stage_name:
        stage = Path(stage_name)
        with zipfile.ZipFile(package_path) as archive:
            for entry in manifest["files"]:
                member = _safe_member(entry["path"])
                output = stage.joinpath(*PurePosixPath(member).parts)
                if not output.resolve().is_relative_to(stage.resolve()):
                    raise ValueError(f"Package path escapes install root: {member}")
                output.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(member) as source, output.open("xb") as target_file:
                    contents = source.read(MAX_PACKAGE_FILE_BYTES + 1)
                    if len(contents) != entry["size"]:
                        raise ValueError(f"Package size mismatch: {member}")
                    if hashlib.sha256(contents).hexdigest() != entry["sha256"]:
                        raise ValueError(f"Package hash mismatch: {member}")
                    target_file.write(contents)
        os.replace(stage, target)
    return manifest
