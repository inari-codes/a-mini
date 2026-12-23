"""Resolve the package import spelling used by desktop projects."""

from pathlib import Path


def package_path(specifier, base_path):
    if not specifier.startswith("pkg:"):
        return specifier
    base = Path(base_path).resolve()
    vendor = next((p for p in (base, *base.parents) if p.name == "vendor"), None)
    if vendor is None:
        vendor = base / "vendor"
    name, separator, module = specifier[4:].partition("/")
    if not name or name in (".", "..") or (separator and not module):
        raise ValueError("Expected pkg:name or pkg:name/module.mini")
    return vendor / name / (module if separator else "main.mini")
