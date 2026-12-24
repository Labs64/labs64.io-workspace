#!/usr/bin/env python3
"""List the newer Java (Maven) and Python (pip) versions available, per repository.

Read-only: it reports and changes no file (updating is Renovate's job). Run it as `just list-updates`, which first
installs the internal artifacts Maven needs to resolve the parent poms.

Java: the versions plugin, once per top-level pom (parent, version properties, plugins, dependencies).
Python: every package that requirements*.txt or pyproject.toml gives a version to, against the index pip is
configured with. A `>=` floor counts as that version; packages without a version are not listed.

Exits non-zero if any query failed, so that a failure is never read as "up to date".
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import tomllib
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

SKIPPED_DIRS = {"target", "node_modules", ".venv", "venv", "build", "dist", "site-packages"}

# Matched against the whole version: 4.0.0-beta-1, 35.1.0-beta.2, 7.0.0-M4, 2.0-RC1.
MAVEN_IGNORED = r"(?i).*[.-]?(alpha|beta|RC|M)[.-]?\d*"

MAVEN_ARGS = [
    "mvn", "-B", "-ntp", "-Dstyle.color=never",
    "versions:display-parent-updates",
    "versions:display-property-updates",
    "versions:display-plugin-updates",
    "versions:display-dependency-updates",
    "-DprocessDependencyManagement=false",
    # Wide enough that a long coordinate stays on one line with its versions.
    "-Dversions.outputLineWidth=220",
    f"-Dmaven.version.ignore={MAVEN_IGNORED}",
]

MAVEN_UPDATE = re.compile(r"^\[INFO\]\s+(\S+)\s+\.*\s*(\S+) -> (\S+)\s*$")
# name[extras] ==|>=|~= version
REQUIREMENT = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)\s*(?:\[[^\]]*\])?\s*(?:==|>=|~=)\s*([^\s,;#]+)")
PRERELEASE = re.compile(r"\d(a|b|rc|\.dev)\d*", re.IGNORECASE)


def find_files(repo: Path, pattern: str) -> list[Path]:
    return sorted(
        path for path in repo.rglob(pattern)
        if not SKIPPED_DIRS.intersection(path.relative_to(repo).parts[:-1])
    )


def maven_roots(repo: Path) -> list[Path]:
    """Folders with a pom.xml that no other pom.xml folder of the repository contains."""
    roots: list[Path] = []
    for folder in sorted((pom.parent for pom in find_files(repo, "pom.xml")), key=lambda p: len(p.parts)):
        if not any(folder.is_relative_to(root) for root in roots):
            roots.append(folder)
    return roots


def is_update(old: str, new: str) -> bool:
    """False for what Maven calls newer but is not: the in-tree development version, or only another Guava flavour."""
    flavourless = [re.sub(r"-(android|jre)$", "", version) for version in (old, new)]
    return old != "0.0.0-SNAPSHOT" and flavourless[0] != flavourless[1]


def parse_maven(output: str) -> set[tuple[str, str, str]]:
    found = (match.groups() for line in output.splitlines() if (match := MAVEN_UPDATE.match(line)))
    return {(name, old, new) for name, old, new in found if is_update(old, new)}


def parse_requirements(text: str) -> set[tuple[str, str]]:
    return {match.groups() for line in text.splitlines() if (match := REQUIREMENT.match(line.strip()))}


def parse_pyproject(text: str) -> set[tuple[str, str]]:
    project = tomllib.loads(text).get("project", {})
    specs = list(project.get("dependencies", []))
    for extra in project.get("optional-dependencies", {}).values():
        specs += extra
    return parse_requirements("\n".join(specs))


def python_packages(repo: Path) -> dict[tuple[str, str], set[str]]:
    """(name, declared version) -> the folders of the repository that declare it."""
    found: dict[tuple[str, str], set[str]] = defaultdict(set)
    sources = [(path, parse_requirements) for path in find_files(repo, "requirements*.txt")]
    sources += [(path, parse_pyproject) for path in find_files(repo, "pyproject.toml")]
    for path, parse in sources:
        folder = path.parent.relative_to(repo).as_posix()
        for package in parse(path.read_text(encoding="utf-8")):
            found[package].add(folder)
    return found


def latest_version(name: str, declared: str) -> str:
    command = [sys.executable, "-m", "pip", "index", "versions", "--disable-pip-version-check", name]
    if PRERELEASE.search(declared):
        command.append("--pre")
    result = subprocess.run(command, capture_output=True, text=True)
    match = re.search(r"^\S+ \(([^)]+)\)", result.stdout, re.MULTILINE)
    if result.returncode != 0 or not match:
        raise RuntimeError(f"pip index versions {name}: {result.stderr.strip() or 'no version found'}")
    return match.group(1)


def java_report(repo: Path) -> tuple[list[str], list[str]]:
    updates: set[tuple[str, str, str]] = set()
    errors: list[str] = []
    for root in maven_roots(repo):
        result = subprocess.run(MAVEN_ARGS, cwd=root, capture_output=True, text=True)
        updates |= parse_maven(result.stdout)
        if result.returncode != 0:
            found = [line for line in result.stdout.splitlines() if line.startswith(("[ERROR]", "[FATAL]"))]
            errors.append(f"mvn failed in {root}:\n" + "\n".join(found[:8] or [result.stderr.strip()]))
    return [f"{name}  {old} -> {new}" for name, old, new in sorted(updates)], errors


def python_report(repo: Path) -> tuple[list[str], list[str]]:
    packages = python_packages(repo)

    def query(package: tuple[str, str]) -> tuple[str | None, str | None]:
        try:
            return latest_version(*package), None
        except RuntimeError as error:
            return None, str(error)

    lines: list[str] = []
    errors: list[str] = []
    ordered = sorted(packages)
    with ThreadPoolExecutor(max_workers=8) as pool:
        for (name, declared), (latest, error) in zip(ordered, pool.map(query, ordered)):
            if error:
                errors.append(error)
            elif latest != declared:
                folders = ", ".join(sorted(packages[name, declared]))
                lines.append(f"{name}  {declared} -> {latest}  ({folders})")
    return lines, errors


def report(repo: Path) -> bool:
    """Print one repository's updates; False if something could not be queried."""
    sections = []
    if maven_roots(repo):
        sections.append(("Java", java_report))
    if python_packages(repo):
        sections.append(("Python", python_report))
    if not sections:
        return True

    print(f"\n=== {repo.name}", flush=True)
    ok = True
    for title, build in sections:
        lines, errors = build(repo)
        print(f"  {title}")
        for line in lines:
            print(f"    {line}")
        for error in errors:
            print("    FAILED: " + error.replace("\n", "\n      "))
        if not lines and not errors:
            print("    up to date")
        ok = ok and not errors
        sys.stdout.flush()
    return ok


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, required=True, help="folder that holds the repository clones")
    parser.add_argument("repos", nargs="+", help="repository folder names below --root")
    args = parser.parse_args()

    failed = []
    for name in args.repos:
        repo = (args.root / name).resolve()
        if not repo.is_dir():
            print(f"\n=== {name}\n  skipped: not cloned (run 'just clone')")
        elif not report(repo):
            failed.append(name)
    if failed:
        print(f"\nIncomplete, a query failed in: {', '.join(failed)}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
