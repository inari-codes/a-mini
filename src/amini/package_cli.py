"""Command line for building and inspecting offline A Mini packages."""

import argparse
import json
import sys
from pathlib import Path

from ._version import __version__
from .packages import build_package, inspect_package, install_package


def main(argv=None):
    parser = argparse.ArgumentParser(prog="aminipkg")
    parser.add_argument("--version", action="version", version=f"A Mini {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)
    pack = commands.add_parser("pack", help="Build a reproducible .ampkg archive")
    pack.add_argument("--name", required=True)
    pack.add_argument("--version", default="0.1.0")
    pack.add_argument("--root", type=Path, default=Path.cwd())
    pack.add_argument("--output", "-o", type=Path, required=True)
    pack.add_argument("files", nargs="+", type=Path)
    verify = commands.add_parser("verify", help="Verify a package manifest and hashes")
    verify.add_argument("package", type=Path)
    install = commands.add_parser(
        "install", help="Install a verified package into a new directory"
    )
    install.add_argument("package", type=Path)
    install.add_argument("destination", type=Path)
    listing = commands.add_parser("list", help="List package contents")
    listing.add_argument("package", type=Path)
    resolve = commands.add_parser("resolve", help="Resolve registry dependencies")
    resolve.add_argument("--index", required=True)
    resolve.add_argument("requirements", nargs="+")
    sync = commands.add_parser("sync", help="Install resolved registry packages")
    sync.add_argument("--index", required=True)
    sync.add_argument("--destination", type=Path, required=True)
    sync.add_argument("requirements", nargs="+")
    add = commands.add_parser("registry-add", help="Add an archive to a local registry index")
    add.add_argument("--index", type=Path, required=True)
    add.add_argument("--dependency", action="append", default=[])
    add.add_argument("package", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command in ("resolve", "sync", "registry-add"):
            from .registry import Registry, add_release

            if args.command == "registry-add":
                add_release(args.index, args.package, args.dependency)
                print(f"Updated {args.index}")
            elif args.command == "resolve":
                result = Registry(args.index).resolve(args.requirements)
                print(json.dumps({k: v["version"] for k, v in result.items()}, indent=2))
            else:
                result = Registry(args.index).install(args.requirements, args.destination)
                print(json.dumps(result, indent=2))
        elif args.command == "pack":
            manifest = build_package(
                args.files,
                args.output,
                name=args.name,
                version=args.version,
                root=args.root,
            )
            print(f"Built {args.output} ({len(manifest['files'])} files)")
        elif args.command == "install":
            manifest = install_package(args.package, args.destination)
            print(
                f"Installed {manifest['name']} {manifest['package_version']} to {args.destination}"
            )
        else:
            manifest = inspect_package(args.package)
            if args.command == "verify":
                print(f"Verified {manifest['name']} {manifest['package_version']}")
            else:
                print(json.dumps(manifest, ensure_ascii=False, indent=2))
    except (OSError, TypeError, ValueError) as error:
        print(f"aminipkg: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
