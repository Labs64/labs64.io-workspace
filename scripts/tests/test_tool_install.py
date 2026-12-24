"""The dev container installs a tool that is missing or not at its pinned version, and only then.

Stub commands stand in for the real tools, so nothing is downloaded or installed.

Run: pytest scripts/tests -q
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LIB = ROOT / "scripts" / "lib" / "tool-install.sh"


def stub(directory: Path, name: str, body: str) -> None:
    path = directory / name
    path.write_text(f"#!/usr/bin/env bash\n{body}\n", encoding="utf-8")
    path.chmod(0o755)


def run(directory: Path, script: str) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "PATH": f"{directory}{os.pathsep}{os.environ['PATH']}"}
    return subprocess.run(
        ["bash", "-c", f'set -euo pipefail; source "{LIB}"; {script}'], env=env, capture_output=True, text=True
    )


def test_a_tool_at_the_pinned_version_is_kept(tmp_path):
    stub(tmp_path, "faketool", "echo 'faketool v1.2.3'")
    assert run(tmp_path, "at_version faketool v1.2.3 --version").returncode == 0


def test_an_older_missing_or_broken_tool_is_installed(tmp_path):
    stub(tmp_path, "faketool", "echo 'faketool v1.2.2'")
    stub(tmp_path, "brokentool", "echo v1.2.3; exit 1")
    for tool in ("faketool", "brokentool", "no-such-tool"):
        assert run(tmp_path, f"at_version {tool} v1.2.3 --version").returncode != 0, tool


def helm_stub(directory: Path, installed: str) -> Path:
    log = directory / "helm.log"
    listing = f"printf 'NAME VERSION\\n'; printf '{installed}\\n'" if installed else "printf 'NAME VERSION\\n'"
    stub(directory, "helm", f'if [ "$2" = list ]; then {listing}; else echo "$@" >> "{log}"; fi')
    return log


PLUGIN = "helm_plugin diff 2.0.0 https://example.invalid/diff v2.0.0"
INSTALL = "plugin install --version v2.0.0 --verify=false https://example.invalid/diff"


def test_a_helm_plugin_at_the_pinned_version_is_kept(tmp_path):
    log = helm_stub(tmp_path, "diff 2.0.0")
    assert run(tmp_path, PLUGIN).returncode == 0
    assert not log.exists()


def test_an_older_helm_plugin_is_replaced(tmp_path):
    log = helm_stub(tmp_path, "diff 1.0.0")
    assert run(tmp_path, PLUGIN).returncode == 0
    assert log.read_text().splitlines() == ["plugin uninstall diff", INSTALL]


def test_a_missing_helm_plugin_is_installed(tmp_path):
    log = helm_stub(tmp_path, "")
    assert run(tmp_path, PLUGIN).returncode == 0
    assert log.read_text().splitlines() == [INSTALL]
