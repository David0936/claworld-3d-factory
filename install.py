"""Install selected standalone Codex skills from this checkout with local backups."""

import argparse
import os
import shutil
import tempfile
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent / "skills"
NAMES = ("industrial-3d-pipeline", "consumer-3d-orders")


def files(folder):
    return {
        f.relative_to(folder): f.read_bytes()
        for f in folder.rglob("*")
        if f.is_file() and "__pycache__" not in f.parts
    }


def install(home, selected):
    root = home / "skills"
    root.mkdir(exist_ok=True, parents=True)
    changes = []
    with tempfile.TemporaryDirectory(prefix=".3d-install-", dir=root) as tmp:
        for name in selected:
            src = BASE / name
            dst = root / name
            if dst.is_symlink() or (dst.exists() and not dst.is_dir()):
                raise SystemExit(f"请先核实目标路径 {dst}")
            if not (src / "SKILL.md").is_file():
                raise SystemExit(f"缺少技能 {src}")
            if dst.exists() and files(dst) == files(src):
                print("Already synchronized", dst)
                continue
            stage = Path(tmp) / name
            shutil.copytree(
                src, stage, ignore=shutil.ignore_patterns("__pycache__", "*.pyc")
            )
            if files(src) != files(stage):
                raise RuntimeError("copy mismatch")
            changes.append(
                (stage, dst, home / "skill-backups" / f"{name}-{time.time_ns()}")
            )
        if not changes:
            return
        (home / "skill-backups").mkdir(parents=True, exist_ok=True)
        applied = []
        try:
            for stage, dst, backup in changes:
                if dst.exists():
                    dst.rename(backup)
                    print("Backup", backup)
                applied.append((dst, backup))
                stage.rename(dst)
                print("Installed", dst)
        except BaseException:
            for dst, backup in reversed(applied):
                if dst.exists():
                    dst.rename(backup.with_suffix(".incomplete"))
                if backup.exists():
                    backup.rename(dst)
            raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", choices=NAMES, help="只安装指定技能；默认安装两项")
    args = parser.parse_args()
    home = Path(os.getenv("CODEX_HOME", Path.home() / ".codex")).expanduser()
    install(home, [args.only] if args.only else NAMES)
