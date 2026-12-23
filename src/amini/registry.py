"""Read-only A Mini registry indexes and dependency resolution."""

import json
import os
import re
import tempfile
from pathlib import Path
from urllib.parse import urljoin, urlparse
from urllib.request import urlopen

from .packages import inspect_package, install_package

NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")
VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+")
MAX_INDEX_BYTES = 4 * 1_048_576
MAX_ARCHIVE_BYTES = 52 * 1_048_576


def version_tuple(value):
    if not isinstance(value, str) or not VERSION.fullmatch(value):
        raise ValueError(f"Invalid package version: {value!r}")
    return tuple(map(int, value.split(".")))


def matches(version, constraint):
    current = version_tuple(version)
    if constraint in ("", "*"):
        return True
    satisfied = True
    for part in constraint.split(","):
        match = re.fullmatch(
            r"\s*(>=|<=|==|>|<|\^|~|=)?\s*([0-9]+\.[0-9]+\.[0-9]+)\s*", part
        )
        if not match:
            raise ValueError(f"Invalid version constraint: {constraint!r}")
        op, text = match.groups()
        target = version_tuple(text)
        if op == "^":
            upper = (
                (target[0] + 1, 0, 0)
                if target[0]
                else ((0, target[1] + 1, 0) if target[1] else (0, 0, target[2] + 1))
            )
            ok = target <= current < upper
        elif op == "~":
            ok = target <= current < (target[0], target[1] + 1, 0)
        else:
            ok = {
                None: current == target,
                "=": current == target,
                "==": current == target,
                ">=": current >= target,
                "<=": current <= target,
                ">": current > target,
                "<": current < target,
            }[op]
        satisfied = satisfied and ok
    return satisfied


def requirement(text):
    name, _, constraint = text.partition("@")
    if not NAME.fullmatch(name):
        raise ValueError(f"Invalid package name: {name!r}")
    constraint = constraint or "*"
    matches("0.0.0", constraint)
    return name, constraint


def _remote(location):
    return urlparse(str(location)).scheme in ("http", "https")


def _read(location, limit):
    if _remote(location):
        with urlopen(str(location), timeout=20) as response:
            data = response.read(limit + 1)
    else:
        with Path(location).open("rb") as source:
            data = source.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Registry resource exceeds size limit")
    return data


class Registry:
    def __init__(self, location):
        self.location = str(location)
        index = json.loads(_read(location, MAX_INDEX_BYTES))
        packages = index.get("packages") if isinstance(index, dict) else None
        if not isinstance(packages, dict):
            raise TypeError("Registry index needs a packages map")
        self.packages = {}
        for name, releases in packages.items():
            if not NAME.fullmatch(name) or not isinstance(releases, list):
                raise ValueError("Invalid registry package entry")
            versions = set()
            self.packages[name] = []
            for release in releases:
                version = release["version"]
                version_tuple(version)
                if version in versions or not isinstance(release.get("archive"), str):
                    raise ValueError(f"Invalid release for {name}")
                versions.add(version)
                deps = release.get("dependencies", {})
                if not isinstance(deps, dict):
                    raise TypeError(f"Invalid dependencies for {name}")
                for dep, constraint in deps.items():
                    if not isinstance(constraint, str):
                        raise TypeError(f"Invalid dependency constraint for {dep}")
                    requirement(dep + "@" + constraint)
                self.packages[name].append({**release, "dependencies": deps})
            self.packages[name].sort(
                key=lambda r: version_tuple(r["version"]), reverse=True
            )

    def resolve(self, requirements):
        constraints = {}
        for text in requirements:
            name, constraint = requirement(text)
            constraints.setdefault(name, []).append(constraint)

        def search(selected, needed):
            for name, release in selected.items():
                if not all(matches(release["version"], c) for c in needed[name]):
                    return None
            pending = [name for name in needed if name not in selected]
            if not pending:
                return selected
            name = min(pending, key=lambda n: len(self.packages.get(n, [])))
            for release in self.packages.get(name, []):
                if not all(matches(release["version"], c) for c in needed[name]):
                    continue
                next_needed = {key: list(value) for key, value in needed.items()}
                for dep, constraint in release["dependencies"].items():
                    next_needed.setdefault(dep, []).append(constraint)
                result = search({**selected, name: release}, next_needed)
                if result is not None:
                    return result
            return None

        result = search({}, constraints)
        if result is None:
            raise ValueError("No package versions satisfy the requested dependencies")
        return dict(sorted(result.items()))

    def archive_location(self, archive):
        if _remote(self.location):
            return urljoin(self.location, archive)
        if _remote(archive):
            return archive
        return Path(self.location).resolve().parent / archive

    def install(self, requirements, destination):
        resolved = self.resolve(requirements)
        target = Path(destination).resolve()
        if target.exists():
            raise FileExistsError(f"Install destination already exists: {target}")
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(
            prefix=".amini-registry-", dir=target.parent
        ) as tmp:
            staging = Path(tmp) / "packages"
            staging.mkdir()
            for name, release in resolved.items():
                archive = Path(tmp) / "download.ampkg"
                archive.write_bytes(
                    _read(self.archive_location(release["archive"]), MAX_ARCHIVE_BYTES)
                )
                manifest = install_package(archive, staging / name)
                if (
                    manifest["name"] != name
                    or manifest["package_version"] != release["version"]
                ):
                    raise ValueError(
                        f"Archive identity does not match {name} {release['version']}"
                    )
            lock = {name: release["version"] for name, release in resolved.items()}
            (staging / "amini-lock.json").write_text(
                json.dumps(lock, indent=2) + "\n", encoding="utf-8"
            )
            staging.rename(target)
        return lock


def add_release(index_path, archive, dependencies=()):
    """Add a local archive to an index suitable for static hosting."""
    index_path = Path(index_path).resolve()
    archive = Path(archive).resolve()
    manifest = inspect_package(archive)
    name, version = manifest["name"], manifest["package_version"]
    if not NAME.fullmatch(name):
        raise ValueError("Invalid package name")
    version_tuple(version)
    deps = dict(requirement(dep) for dep in dependencies)
    if index_path.exists():
        registry = Registry(index_path)
        packages = registry.packages
    else:
        packages = {}
    releases = packages.setdefault(name, [])
    if any(release["version"] == version for release in releases):
        raise ValueError(f"Release already exists: {name} {version}")
    releases.append(
        {
            "version": version,
            "archive": os.path.relpath(archive, index_path.parent),
            "dependencies": deps,
        }
    )
    index_path.parent.mkdir(parents=True, exist_ok=True)
    index_path.write_text(
        json.dumps({"packages": packages}, indent=2) + "\n", encoding="utf-8"
    )
