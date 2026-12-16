"""Build the Material Assignment test folder: one NX custom directory, plus the settings (config files) and standards
(standard files) to copy where its environment variables point.

    py -3.12 scripts\\build_test_folder.py --settings-from "<Settings folder>" --config-from "<standards root>"

or double-click it. It asks for the output folder (Enter keeps DEFAULT_OUT, set below) and waits for Enter before
the window closes. The folder:

    <output folder>\\BANxOpen-MaterialAssignment-<date>-<time>\\
      application\\     MaterialAssignment.py, the .dlx files, _attachments\\MaterialAssignment.bmp
      startup\\         the menu button (.men) and the BANxOpen ribbon tab (.rtb, .grb)
      lib\\banxopen\\    foundation, materials, sheetmetal, ui_material_assignment (each repo's src)
      settings\\<module settings folder>\\    config files, from --settings-from; they go to %UGII_SITE_DIR%\\Settings
      standards\\<module standards folder>\\  standard files, from --config-from; for %STANDARDS_DIR%
      deploy_local.bat copies everything in the folder (add your config\\custom_dirs.dat) into the folder set at
                       its top
      INSTALL.txt      what to do with them
      VERSION.txt      each package's version and source folder

It writes no custom_dirs.dat and sets no environment variables: you list the folder in your custom_dirs.dat and set
the variables in your NX launch .bat yourself (INSTALL.txt says which).

The repos come from zip downloads, so there is no git history to check: the sibling repo folders are read from the
folder this repo sits in, by name, with or without GitHub's "-<branch>" suffix (BANxOpen.Foundation-main). The folder
names under settings\\ and standards\\ are read from the built lib's Foundation standards.json, per section, so they
match what the code reads. Last, every module is imported from the built lib alone (NXOpen stood in for by
Foundation's fake_nxopen), so a missing or stale file fails the build, not the tester. Needs Python 3.12 (NX 2606's),
standard library only.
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

# ---- Enter your default output folder here. The build asks at run time; pressing Enter keeps this one. ----
DEFAULT_OUT = REPO / "dist"
# e.g. DEFAULT_OUT = Path(r"C:\BANxOpen\builds")

PACKAGES = (  # (repo folder, package) in dependency order
    ("BANxOpen.Foundation", "foundation"),
    ("BANxOpen.Materials", "materials"),
    ("BANxOpen.SheetMetal", "sheetmetal"),
    ("BANxOpen.Ui.MaterialAssignment", "ui_material_assignment"),
)
REQUIRED_SETTINGS = {"MATERIAL": ("material-library-rules.json",), "SHEETMETAL": ("sheetmetal-settings.json",)}
"""Module -> the config files its code requires in its settings folder."""
STANDARDS_MAP = Path("lib") / "banxopen" / "foundation" / "standards.json"
ICON = Path("_attachments") / "MaterialAssignment.bmp"
SKIPPED_DIRS = frozenset({"__pycache__"})
SKIPPED_SUFFIXES = frozenset({".pyc"})


def _copy_file(source: Path, target: Path) -> None:
    """The file's contents only. Not shutil.copy2: on Windows (Python 3.12) it copies with CopyFile2, which carries the
    file's attributes (read-only) and alternate data streams (the "downloaded from the internet" mark a zip leaves) into
    the build. Here the new file is a plain file that takes its permissions from the folder it is in."""
    if target.is_dir():
        target = target / source.name
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)


def _copy_tree(source: Path, target: Path) -> None:
    """A folder's files, contents only (`_copy_file`), into plain new folders; skips __pycache__ and *.pyc. Not
    shutil.copytree, which copies each file with copy2 and each folder's attributes with copystat."""
    target.mkdir(parents=True, exist_ok=True)
    for item in sorted(source.iterdir()):
        if item.is_dir():
            if item.name not in SKIPPED_DIRS:
                _copy_tree(item, target / item.name)
        elif item.suffix.lower() not in SKIPPED_SUFFIXES:
            _copy_file(item, target / item.name)


def _running_elevated() -> bool:
    """True when run "as administrator": what it creates is then owned by Administrators, which can leave a normal
    user unable to change or delete it, depending on the folder's permissions."""
    try:
        import ctypes

        return bool(ctypes.windll.shell32.IsUserAnAdmin())  # pyright: ignore[reportAttributeAccessIssue]
    except (AttributeError, OSError):
        return False


class BuildError(Exception):
    """Why the folder cannot be built; nothing is left half-built."""


@dataclass(frozen=True, slots=True)
class Source:
    repo: Path
    package: str
    version: str

    @property
    def package_dir(self) -> Path:
        return self.repo / "src" / "banxopen" / self.package


def _repo_folder(name: str) -> Path:
    """The sibling folder for repo `name`: `name` itself, else the one `name-<branch>` a GitHub zip unpacks to."""
    if name == REPO.name or REPO.name.startswith(f"{name}-"):
        return REPO
    exact = ROOT / name
    if exact.is_dir():
        return exact
    candidates = sorted(p for p in ROOT.glob(f"{name}-*") if p.is_dir())
    if len(candidates) == 1:
        return candidates[0]
    if not candidates:
        raise BuildError(f"No {name} folder (or {name}-<branch> from a zip) next to {REPO.name} in {ROOT}.")
    names = ", ".join(p.name for p in candidates)
    raise BuildError(f"More than one {name} folder in {ROOT} ({names}); keep only the one to build from.")


def _source(repo_name: str, package: str) -> Source:
    repo = _repo_folder(repo_name)
    init = repo / "src" / "banxopen" / package / "__init__.py"
    if not init.is_file():
        raise BuildError(f"{repo.name}: no src/banxopen/{package} in {repo}.")
    match = re.search(r'^__version__ = "([^"]+)"', init.read_text(encoding="utf-8"), re.MULTILINE)
    return Source(repo, package, match.group(1) if match else "?")


def _copy_tool_files(target: Path) -> list[str]:
    """application\\ and startup\\; returns warnings."""
    warnings: list[str] = []
    application = target / "application"
    application.mkdir(parents=True)
    _copy_file(REPO / "application" / "MaterialAssignment.py", application)
    for dlx in sorted((REPO / "application").glob("*.dlx")):
        _copy_file(dlx, application)
    attachments = REPO / "application" / "_attachments"
    for file in sorted(attachments.glob("*")) if attachments.is_dir() else []:
        if file.is_file() and file.suffix.lower() != ".md":
            _copy_file(file, application / "_attachments" / file.name)
    if not (application / ICON).is_file():
        warnings.append(f"No {ICON}: the menu and ribbon button show no icon until it is added.")
    _copy_tree(REPO / "startup", target / "startup")
    _copy_file(REPO / "deploy" / "deploy_local.bat", target)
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
        _copy_tree(source / name, into / name)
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


def _write_install(target: Path, settings: Location, standards: Location) -> str:
    """INSTALL.txt; returns its text."""
    settings_root = f"%{settings.variable}%\\{settings.subfolder}"
    install = (
        f"BANxOpen Material Assignment test folder: {target}\n"
        "\n"
        "1. Add your config\\custom_dirs.dat (and anything else to deploy) to this folder. Set TARGET at the top of\n"
        "   deploy_local.bat, close NX, and double-click it: it copies everything here into TARGET. custom_dirs.dat\n"
        "   must list TARGET; NX then loads startup\\ and application\\ from it.\n"
        f"2. Copy each folder in settings\\ into {settings_root}\\ (the config files; keep any already there).\n"
        f"3. Copy each folder in standards\\ into %{standards.variable}%\\, or point {standards.variable}\n"
        "   at standards\\.\n"
        f"4. In the NX launch .bat, set {standards.variable} for the NX session; {settings.variable} is the\n"
        "   site's own.\n"
        "   The tool stops with a message naming any variable that is not set, or any file that is missing.\n"
        "5. Start NX. The BANxOpen ribbon tab and Materials > BA Assign Material... run\n"
        "   application\\MaterialAssignment.py.\n"
    )
    (target / "INSTALL.txt").write_text(install, encoding="utf-8")
    return install


def _check_imports(lib: Path) -> None:
    """Every module, from the built lib alone: no site-packages, no editable installs, NXOpen stood in for. -B: no
    __pycache__ is written into the build."""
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
    result = subprocess.run([sys.executable, "-I", "-S", "-B", "-c", check], capture_output=True, text=True)
    if result.returncode != 0:
        raise BuildError("The built lib does not import cleanly:\n" + (result.stdout or result.stderr))


def build(out: Path, settings_from: Path | None, config_from: Path | None) -> tuple[Path, str, list[str]]:
    sources = [_source(repo, package) for repo, package in PACKAGES]
    target = (out / f"BANxOpen-MaterialAssignment-{datetime.now():%Y%m%d-%H%M}").resolve()
    if target.exists():
        raise BuildError(f"{target} already exists.")
    try:
        warnings = _copy_tool_files(target)
        for source in sources:
            _copy_tree(source.package_dir, target / "lib" / "banxopen" / source.package)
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
        else:
            warnings.append(f"No --config-from: copy the standard files into %{standards.variable}%.")
        install = _write_install(target, settings, standards)
        lines = [f"banxopen.{s.package} {s.version}  (from {s.repo.name})" for s in sources]
        (target / "VERSION.txt").write_text(f"Built {datetime.now():%Y-%m-%d %H:%M}\n" + "\n".join(lines) + "\n")
        _check_imports(target / "lib")
    except BaseException:
        shutil.rmtree(target, ignore_errors=True)
        raise
    return target, install, warnings


def _ask(prompt: str) -> str:
    """A line typed at the console, or "" when there is no console (stdin closed or redirected)."""
    try:
        return input(prompt).strip()
    except EOFError:
        return ""


def _output_folder(given: Path | None) -> Path:
    """--out when given; otherwise asks, Enter keeping DEFAULT_OUT."""
    if given is not None:
        return given
    typed = _ask(f"Output folder [{DEFAULT_OUT}]: ").strip('"')
    return Path(typed) if typed else DEFAULT_OUT


def _run(args: argparse.Namespace) -> int:
    if sys.version_info[:2] != (3, 12):
        print(f"Build failed: needs Python 3.12 (NX 2606's), not {sys.version.split()[0]}. Run it with py -3.12.")
        return 1
    if _running_elevated():
        print(
            "Warning: running as administrator, so the build will be owned by Administrators. Run it as yourself "
            "(not elevated) to get folders you can change and delete normally."
        )
    out = _output_folder(args.out)
    try:
        target, install, warnings = build(out, args.settings_from, args.config_from)
    except (BuildError, OSError) as ex:
        print(f"Build failed: {ex}")
        return 1
    for warning in warnings:
        print(f"Warning: {warning}")
    print(f"Built {target}\n\n{install}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Build the Material Assignment test folder: an NX custom directory, its settings and standards."
    )
    parser.add_argument(
        "--out", type=Path, help=f"where the folder is created; asked for when left out ({DEFAULT_OUT})"
    )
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
    code = _run(parser.parse_args())
    _ask("\nPress Enter to close.")
    return code


if __name__ == "__main__":
    sys.exit(main())
