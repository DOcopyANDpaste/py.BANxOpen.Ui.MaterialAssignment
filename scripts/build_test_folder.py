"""Build the Material Assignment test folder: one NX custom directory (listed in custom_dirs.dat), plus the settings
(config files) and standards (standard files) its environment variables point at.

    .venv\\Scripts\\python scripts\\build_test_folder.py ^
        --settings-from "<Settings folder>" --config-from "<standards root>"

The folder (under dist\\ unless --out is given):

    BANxOpen-MaterialAssignment-<date>-<time>\\
      application\\     MaterialAssignment.py, the .dlx files, _attachments\\MaterialAssignment.bmp
      startup\\         the menu button (.men) and the BANxOpen ribbon tab (.rtb, .grb)
      lib\\banxopen\\    foundation, materials, sheetmetal, ui_material_assignment (each repo's src)
      settings\\<module settings folder>\\    config files, copied from --settings-from; go to %UGII_SITE_DIR%\\Settings
      standards\\<module standards folder>\\  standard files, copied from --config-from; %STANDARDS_DIR% points here
      custom_dirs.dat  an example listing this folder, for UGII_CUSTOM_DIRECTORY_FILE or to merge into the site's
      nx_env.bat       an example setting the NX session's variables (UGII_CUSTOM_DIRECTORY_FILE, STANDARDS_DIR)
      INSTALL.txt      what the tester does with them
      VERSION.txt      repo, branch, commit and package version of each

The variables and each module's folder names (per section, so they may differ) are read from the built lib's
Foundation standards.json, so the folders and examples match what the code reads. nx_env.bat does not set
UGII_SITE_DIR: it is NX's own site folder (NX loads its startup\\ and application\\ too), so it is left to the site.
The sibling repos are read from the folder this repo sits in. Every repo must be clean and on one of the allowed
branches, so a folder always traces back to commits. Last, every module is imported from the built lib alone (NXOpen
stood in for by Foundation's fake_nxopen), so a missing or stale file fails the build, not the tester.
Standard library only.
"""

from __future__ import annotations

import argparse
import json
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
REQUIRED_SETTINGS = {"MATERIAL": ("material-library-rules.json",), "SHEETMETAL": ("sheetmetal-settings.json",)}
"""Module -> the config files its code requires in its settings folder."""
STANDARDS_MAP = Path("lib") / "banxopen" / "foundation" / "standards.json"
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


@dataclass(frozen=True, slots=True)
class Location:
    """One section of the built standards.json: its variable, subfolder ("" for none) and module -> folder name."""

    variable: str
    subfolder: str
    folders: dict[str, str]


def _locations(target: Path) -> tuple[Location, Location]:
    """(settings, standards), from the built Foundation's standards.json: what the deployed code reads. Keys match
    case-insensitively, as in Foundation."""
    path = target / STANDARDS_MAP
    try:
        document = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as ex:
        raise BuildError(f"The built lib has no usable {STANDARDS_MAP}: {ex}") from ex

    def upper(value: object) -> dict[str, object]:
        return {str(k).upper(): v for k, v in value.items()} if isinstance(value, dict) else {}

    def location(section: str, with_subfolder: bool) -> Location:
        body = upper(upper(document).get(section.upper()))
        variable, folders, subfolder = body.get("VARIABLE"), body.get("FOLDERS"), body.get("FOLDER", "")
        if not isinstance(variable, str) or not variable.strip() or not isinstance(folders, dict) or not folders:
            raise BuildError(f'{path}: "{section}" needs "variable" and "folders" (module -> folder).')
        if with_subfolder and (not isinstance(subfolder, str) or not subfolder.strip()):
            raise BuildError(f'{path}: "{section}" needs "folder".')
        names = {str(module).upper(): str(name).strip() for module, name in folders.items()}
        return Location(variable.strip(), str(subfolder).strip(), names)

    return location("settings", True), location("standards", False)


def _copy_module_folders(option: str, source: Path, into: Path, folders: dict[str, str]) -> list[str]:
    """Each module's folder (as its standards.json section names it) from `source`; returns warnings."""
    copied = [name for name in folders.values() if (source / name).is_dir()]
    for name in copied:
        shutil.copytree(source / name, into / name, ignore=IGNORED)
    missing = [f"{module} ({name})" for module, name in folders.items() if name not in copied]
    return [f"{option} {source} has no folder for {', '.join(missing)}."] if missing else []


def _check_required_settings(settings: Path, folders: dict[str, str]) -> list[str]:
    return [
        f"settings\\{folders[module]}\\{file} is missing: the tool stops at start-up without it."
        for module, files in REQUIRED_SETTINGS.items()
        if module in folders
        for file in files
        if not (settings / folders[module] / file).is_file()
    ]


def _write_session_files(target: Path, settings: Location, standards: Location) -> tuple[str, list[str]]:
    """custom_dirs.dat, nx_env.bat and INSTALL.txt; returns INSTALL.txt's text and warnings."""
    warnings: list[str] = []
    custom_dirs = target / "custom_dirs.dat"
    custom_dirs.write_text(
        "# NX custom directories: one folder per line; NX reads startup\\ (menus, ribbons) and application\\\n"
        "# (dialogs, the launcher) under each. Point UGII_CUSTOM_DIRECTORY_FILE at this file, or copy the line below\n"
        "# into the custom_dirs.dat the site already uses (UGII_CUSTOM_DIRECTORY_FILE, default\n"
        "# %UGII_BASE_DIR%\\ugii\\menus\\custom_dirs.dat).\n"
        f"{target}\n",
        encoding="utf-8",
    )

    lines = [
        "@echo off",
        "rem The NX session's environment for BANxOpen Material Assignment. Call this from the script that starts NX,",
        f"rem or copy the lines into it, before NX starts. {standards.variable} is the standards root.",
        f"rem {settings.variable} is not set here: it is the site's own; copy settings\\* into it (INSTALL.txt).",
        f"set UGII_CUSTOM_DIRECTORY_FILE={custom_dirs}",
        f"set {standards.variable}={target / 'standards'}",
    ]
    for module, folder in standards.folders.items():
        if not (target / "standards" / folder).is_dir():
            warnings.append(f"No standards\\{folder}: the {module} standard files are missing until it is added.")
    (target / "nx_env.bat").write_text("\r\n".join(lines) + "\r\n", encoding="utf-8")

    settings_root = f"%{settings.variable}%\\{settings.subfolder}"
    install = (
        f"BANxOpen Material Assignment test folder: {target}\n"
        "\n"
        "1. custom_dirs.dat lists this folder. If the site already sets UGII_CUSTOM_DIRECTORY_FILE, add the folder's\n"
        "   line to that file and drop the UGII_CUSTOM_DIRECTORY_FILE line from nx_env.bat.\n"
        f"2. Copy each folder in settings\\ into {settings_root}\\ (the config files; keep any that are already\n"
        "   there). deploy\\deploy_local.bat does this, never overwriting.\n"
        "3. Call nx_env.bat from the script that starts NX (or copy its set lines into it). It sets\n"
        f"   {standards.variable} to standards\\. {settings.variable} must be set as the site has it.\n"
        "   The tool stops with a message naming any variable that is not set, or any file that is missing.\n"
        "4. Start NX. The BANxOpen ribbon tab and Materials > BA Assign Material... run\n"
        "   application\\MaterialAssignment.py.\n"
    )
    (target / "INSTALL.txt").write_text(install, encoding="utf-8")
    return install, warnings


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


def build(
    out: Path, settings_from: Path | None, config_from: Path | None, branches: tuple[str, ...] | None
) -> tuple[Path, str, list[str]]:
    sources = [_source(repo, package, branches) for repo, package in PACKAGES]
    target = (out / f"BANxOpen-MaterialAssignment-{datetime.now():%Y%m%d-%H%M}").resolve()
    if target.exists():
        raise BuildError(f"{target} already exists.")
    try:
        warnings = _copy_tool_files(target)
        for source in sources:
            shutil.copytree(source.package_dir, target / "lib" / "banxopen" / source.package, ignore=IGNORED)
        settings, standards = _locations(target)
        if settings_from is not None:
            warnings += _copy_module_folders("--settings-from", settings_from, target / "settings", settings.folders)
            warnings += _check_required_settings(target / "settings", settings.folders)
        else:
            warnings.append(
                f"No --settings-from: copy the config files into %{settings.variable}%\\{settings.subfolder}."
            )
        if config_from is not None:
            warnings += _copy_module_folders("--config-from", config_from, target / "standards", standards.folders)
        install, session_warnings = _write_session_files(target, settings, standards)
        warnings += session_warnings
        lines = [f"{s.repo.name}  {s.branch}  {s.commit}  banxopen.{s.package} {s.version}" for s in sources]
        (target / "VERSION.txt").write_text(f"Built {datetime.now():%Y-%m-%d %H:%M}\n" + "\n".join(lines) + "\n")
        _check_imports(target / "lib")
    except BaseException:
        shutil.rmtree(target, ignore_errors=True)
        raise
    return target, install, warnings


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Build the Material Assignment test folder: an NX custom directory, its settings and standards."
    )
    parser.add_argument("--out", type=Path, default=REPO / "dist", help="where the folder is created (default: dist)")
    parser.add_argument(
        "--settings-from",
        type=Path,
        help="a Settings folder holding each module's config files, copied into settings\\",
    )
    parser.add_argument(
        "--config-from",
        type=Path,
        help="a standards root holding each module's standard files, copied into standards\\",
    )
    parser.add_argument("--any-branch", action="store_true", help="allow repos on other branches (development only)")
    args = parser.parse_args()
    try:
        branches = None if args.any_branch else ALLOWED_BRANCHES
        target, install, warnings = build(args.out, args.settings_from, args.config_from, branches)
    except (BuildError, subprocess.CalledProcessError) as ex:
        print(f"Build failed: {ex}", file=sys.stderr)
        return 1
    for warning in warnings:
        print(f"Warning: {warning}")
    print(f"Built {target}\n\n{install}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
