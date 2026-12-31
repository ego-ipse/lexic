"""Give a checkout modules nobody calls: copies of its own, each loaded right after its original."""

import sys
from pathlib import Path


def main() -> int:
    """Copy each named module beside itself and import the copy on the original's last line."""
    root = Path(sys.argv[1]) / "src"
    for name in sys.argv[2:]:
        path = root / "lexic" / "parsing" / f"{name}.py"
        text = path.read_text(encoding="utf-8")
        copy = path.with_name(f"{path.stem}_idle.py")
        copy.write_text(text, encoding="utf-8")
        dotted = ".".join(copy.relative_to(root).with_suffix("").parts)
        path.write_text(f"{text}\n\nimport {dotted}\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
