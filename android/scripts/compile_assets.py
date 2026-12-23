"""Compile .mini files to portable .amb assets using the A Mini compiler."""
import argparse
import json
from pathlib import Path

from amini.bytecode import compile_source


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not args.source.is_dir():
        parser.error("source directory does not exist")
    outputs = {}
    for source in sorted(args.source.rglob("*.mini")):
        relative = source.relative_to(args.source).with_suffix(".amb")
        try:
            document = compile_source(source.read_text(encoding="utf-8"))
        except Exception as error:
            raise SystemExit(f"{source}: {error}") from error
        outputs[relative] = json.dumps(document, ensure_ascii=False, separators=(",", ":"))
    args.output.mkdir(parents=True, exist_ok=True)
    manifest = args.output / ".amini-generated.json"
    previous = json.loads(manifest.read_text()) if manifest.exists() else []
    for relative, content in outputs.items():
        target = args.output / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    for name in previous:
        relative = Path(name)
        if not relative.is_absolute() and ".." not in relative.parts and relative.suffix == ".amb" and relative not in outputs:
            (args.output / relative).unlink(missing_ok=True)
    manifest.write_text(json.dumps([str(path) for path in outputs]), encoding="utf-8")
    print(f"Compiled {len(outputs)} A Mini files")


if __name__ == "__main__":
    main()
