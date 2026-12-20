"""Install only this skill, preserving a backup if the target differs."""

import os, shutil, time
from pathlib import Path

src = Path(__file__).resolve().parent / "skills/industrial-3d-pipeline"
home = Path(os.getenv("CODEX_HOME", Path.home() / ".codex"))
dst = home / "skills" / src.name


def files(folder):
    return {
        f.relative_to(folder): f.read_bytes()
        for f in folder.rglob("*")
        if f.is_file() and "__pycache__" not in f.parts
    }


if dst.is_symlink():
    raise SystemExit("Resolve the existing symlink before installing")
if dst.exists() and files(dst) == files(src):
    print("Already synchronized", dst)
else:
    backup = home / "skill-backups" / f"{src.name}-{time.time_ns()}"
    backup.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        dst.rename(backup)
        print("Backup", backup)
    try:
        shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__"))
        if files(src) != files(dst):
            raise RuntimeError("copy mismatch")
    except Exception:
        if dst.exists():
            dst.rename(backup.with_suffix(".incomplete"))
        if backup.exists():
            backup.rename(dst)
        raise
    print("Installed", dst)
