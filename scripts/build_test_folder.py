"""Build the Material Assignment test folder: one folder a tester sets as UGII_USER_DIR; NX does the rest.

    .venv\\Scripts\\python scripts\\build_test_folder.py --config-from "%UGII_USER_DIR%"

The folder (under dist\\ unless --out is given):

    BANxOpen-MaterialAssignment-<date>-<time>\\
      application\\     MaterialAssignment.py, the .dlx files, _attachments\\MaterialAssignment.bmp
      startup\\         the menu button (.men) and the BANxOpen ribbon tab (.rtb, .grb)
      lib\\banxopen\\    foundation, materials, sheetmetal, ui_material_assignment (each repo's src)
      SHEETMETAL\\, MATERIALS\\   the configuration, copied from --config-from when given
      VERSION.txt      repo, branch, commit and package version of each

The sibling repos are read from the folder this repo sits in. Every repo must be clean and on one of the allowed
branches, so a folder always traces back to commits. Last, every module is imported from the built lib alone (NXOpen
stood in for by Foundation's fake_nxopen), so a missing or stale file fails the build, not the tester.
Standard library only.
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
ROOT = REPO.parent
PACKAGES = (  # (repo folder, package) in dependency order
    ("BANxOpen.Foundation", "foundation"),
    ("BANxOpen.Materials", "materials"),
    ("BANxOpen.SheetMetal", "sheetmetal"),
    (REPO.name, "ui_material_assignment"),
)
ALLOWED_BRANCHES = ("ma-ship", "main")
CONFIG_FOLDERS = ("SHEETMETAL", "MATERIALS")
ICON = Path("_attachments") / "MaterialAssignment.bmp"
IGNORED = shutil.ignore_patterns("__pycache__", "*.pyc")


class BuildError(Exception):
    """Why the folder cannot be built; nothing is left half-built."""


@dataclass(frozen=True, slots=True)
class Source:
    repo: Path
    package: str
    branch: str
    commit: str
    version: str

    @property
    def package_dir(self) -> Path:
        return self.repo / "src" / "banxopen" / self.package


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True).stdout.strip()


def _source(repo_name: str, package: str, branches: tuple[str, ...] | None) -> Source:
    repo = ROOT / repo_name
    if not (repo / "src" / "banxopen" / package).is_dir():
        raise BuildError(f"{repo_name}: no src/banxopen/{package} under {ROOT}.")
    dirty = [
        line
        for line in _git(repo, "status", "--porcelain").splitlines()
        if "__pycache__" not in line and not line.endswith(".pyc")
    ]
    if dirty:
        raise BuildError(f"{repo_name} has uncommitted changes; commit them first:\n  " + "\n  ".join(dirty))
    branch = _git(repo, "branch", "--show-current")
    if branches is not None and branch not in branches:
        raise BuildError(f"{repo_name} is on '{branch}'; build from one of {', '.join(branches)} (or --any-branch).")
    init = (repo / "src" / "banxopen" / package / "__init__.py").read_text(encoding="utf-8")
    match = re.search(r'^__version__ = "([^"]+)"', init, re.MULTILINE)
    return Source(repo, package, branch, _git(repo, "rev-parse", "--short", "HEAD"), match.group(1) if match else "?")


def _copy_tool_files(target: Path) -> list[str]:
    """application\\ and startup\\; returns warnings."""
    warnings: list[str] = []
    application = target / "application"
    application.mkdir(parents=True)
    shutil.copy2(REPO / "application" / "MaterialAssignment.py", application)
    for dlx in sorted((REPO / "application").glob("*.dlx")):
        shutil.copy2(dlx, application)
    attachments = REPO / "application" / "_attachments"
    for file in sorted(attachments.glob("*")) if attachments.is_dir() else []:
        if file.is_file() and file.suffix.lower() != ".md":
            (application / "_attachments").mkdir(exist_ok=True)
            shutil.copy2(file, application / "_attachments")
    if not (application / ICON).is_file():
        warnings.append(f"No {ICON}: the menu and ribbon button show no icon until it is added.")
    shutil.copytree(REPO / "startup", target / "startup", ignore=IGNORED)
    return warnings


def _copy_config(source: Path, target: Path) -> list[str]:
    copied = [name for name in CONFIG_FOLDERS if (source / name).is_dir()]
    for name in copied:
        shutil.copytree(source / name, target / name, ignore=IGNORED)
    if not copied:
        return [f"--config-from {source} has none of {', '.join(CONFIG_FOLDERS)}; no configuration was copied."]
    return []


def _check_imports(lib: Path) -> None:
    """Every module, from the built lib alone: no site-packages, no editable installs, NXOpen stood in for."""
    check = (
        "import importlib, pathlib, sys\n"
        f"lib = pathlib.Path({str(lib)!r})\n"
        "sys.path.insert(0, str(lib))\n"
        "from banxopen.foundation.testing import fake_nxopen\n"
        "failed = []\n"
        "with fake_nxopen():\n"
        "    for path in sorted(lib.rglob('*.py')):\n"
        "        name = '.'.join(path.relative_to(lib).with_suffix('').parts).removesuffix('.__init__')\n"
        "        try:\n"
        "            module = importlib.import_module(name)\n"
        "            assert pathlib.Path(module.__file__).is_relative_to(lib), f'loaded from {module.__file__}'\n"
        "        except Exception as ex:\n"
        "            failed.append(f'{name}: {type(ex).__name__}: {ex}')\n"
        "print('\\n'.join(failed))\n"
        "sys.exit(1 if failed else 0)\n"
    )
    result = subprocess.run([sys.executable, "-I", "-S", "-c", check], capture_output=True, text=True)
    if result.returncode != 0:
        raise BuildError("The built lib does not import cleanly:\n" + (result.stdout or result.stderr))


def build(out: Path, config_from: Path | None, branches: tuple[str, ...] | None) -> tuple[Path, list[str]]:
    sources = [_source(repo, package, branches) for repo, package in PACKAGES]
    target = out / f"BANxOpen-MaterialAssignment-{datetime.now():%Y%m%d-%H%M}"
    if target.exists():
        raise BuildError(f"{target} already exists.")
    try:
        warnings = _copy_tool_files(target)
        for source in sources:
            shutil.copytree(source.package_dir, target / "lib" / "banxopen" / source.package, ignore=IGNORED)
        if config_from is not None:
            warnings += _copy_config(config_from, target)
        lines = [f"{s.repo.name}  {s.branch}  {s.commit}  banxopen.{s.package} {s.version}" for s in sources]
        (target / "VERSION.txt").write_text(f"Built {datetime.now():%Y-%m-%d %H:%M}\n" + "\n".join(lines) + "\n")
        _check_imports(target / "lib")
    except BaseException:
        shutil.rmtree(target, ignore_errors=True)
        raise
    return target, warnings


def main() -> int:
    parser = argparse.ArgumentParser(description="Build the Material Assignment test folder (set it as UGII_USER_DIR).")
    parser.add_argument("--out", type=Path, default=REPO / "dist", help="where the folder is created (default: dist)")
    parser.add_argument("--config-from", type=Path, help="a UGII_USER_DIR whose SHEETMETAL and MATERIALS to copy in")
    parser.add_argument("--any-branch", action="store_true", help="allow repos on other branches (development only)")
    args = parser.parse_args()
    try:
        target, warnings = build(args.out, args.config_from, None if args.any_branch else ALLOWED_BRANCHES)
    except (BuildError, subprocess.CalledProcessError) as ex:
        print(f"Build failed: {ex}", file=sys.stderr)
        return 1
    for warning in warnings:
        print(f"Warning: {warning}")
    print(f"Built {target}\nTesters set UGII_USER_DIR to that folder and restart NX.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
