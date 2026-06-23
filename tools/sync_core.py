from __future__ import annotations

import shutil
import sys
from pathlib import Path

sys.dont_write_bytecode = True

from verify_core_sync import CORE_FILES, DEFAULT_SOURCE, ROOT, SUPPORT_FILES, TARGET_PACKAGE


MODEL_SOURCE_DIR = "models"
TARGET_MODELS = TARGET_PACKAGE / "models"


def copy_file(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)


def main(argv: list[str]) -> int:
    source = Path(argv[1]).resolve() if len(argv) > 1 else DEFAULT_SOURCE
    if not source.exists():
        print(f"source directory does not exist: {source}", file=sys.stderr)
        return 1

    TARGET_PACKAGE.mkdir(parents=True, exist_ok=True)
    for relative in CORE_FILES + SUPPORT_FILES:
        copy_file(source / relative, TARGET_PACKAGE / relative)

    model_source = source / MODEL_SOURCE_DIR
    if model_source.exists():
        if TARGET_MODELS.exists():
            shutil.rmtree(TARGET_MODELS)
        shutil.copytree(model_source, TARGET_MODELS)

    print(f"Synced core files from {source} to {TARGET_PACKAGE}")
    print(f"Target root: {ROOT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
