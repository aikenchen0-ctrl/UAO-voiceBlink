from __future__ import annotations

import hashlib
import sys
from pathlib import Path


sys.dont_write_bytecode = True

CORE_FILES = (
    "__init__.py",
    "config.py",
    "dsp.py",
    "detector.py",
    "blink_detector.py",
    "old_blink_detector.py",
    "neural_blink.py",
)

SUPPORT_FILES = (
    "session_io.py",
    "visual_blink.py",
)

MODEL_DIR = "models"


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SOURCE = ROOT.parent / "twinkle"
TARGET_PACKAGE = ROOT / "app" / "src" / "main" / "python" / "hp_acoustic_wave"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def file_hashes(root: Path) -> dict[str, str]:
    return {
        path.relative_to(root).as_posix(): sha256(path)
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def main(argv: list[str]) -> int:
    source = Path(argv[1]).resolve() if len(argv) > 1 else DEFAULT_SOURCE
    errors: list[str] = []
    checked_files = CORE_FILES + SUPPORT_FILES
    for relative in checked_files:
        source_file = source / relative
        target_file = TARGET_PACKAGE / relative
        if not source_file.exists():
            errors.append(f"missing source: {source_file}")
            continue
        if not target_file.exists():
            errors.append(f"missing target: {target_file}")
            continue
        source_hash = sha256(source_file)
        target_hash = sha256(target_file)
        if source_hash != target_hash:
            errors.append(
                f"hash mismatch: {relative}\n"
                f"  source {source_hash} {source_file}\n"
                f"  target {target_hash} {target_file}"
            )
    source_models = source / MODEL_DIR
    target_models = TARGET_PACKAGE / MODEL_DIR
    checked_model_count = 0
    if source_models.exists():
        if not target_models.exists():
            errors.append(f"missing target model directory: {target_models}")
        else:
            source_model_hashes = file_hashes(source_models)
            target_model_hashes = file_hashes(target_models)
            checked_model_count = len(source_model_hashes)
            for relative in sorted(set(source_model_hashes) - set(target_model_hashes)):
                errors.append(f"missing target model: {MODEL_DIR}/{relative}")
            for relative in sorted(set(target_model_hashes) - set(source_model_hashes)):
                errors.append(f"extra target model: {MODEL_DIR}/{relative}")
            for relative in sorted(set(source_model_hashes) & set(target_model_hashes)):
                if source_model_hashes[relative] != target_model_hashes[relative]:
                    errors.append(
                        f"model hash mismatch: {MODEL_DIR}/{relative}\n"
                        f"  source {source_model_hashes[relative]} {source_models / relative}\n"
                        f"  target {target_model_hashes[relative]} {target_models / relative}"
                    )
    if errors:
        print("Core algorithm sync check failed:")
        print("\n".join(errors))
        return 1
    print(
        f"Core algorithm sync check passed for {len(CORE_FILES)} files; "
        f"support sync check passed for {len(SUPPORT_FILES)} files; "
        f"model sync check passed for {checked_model_count} files."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
