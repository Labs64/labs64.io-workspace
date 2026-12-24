"""Tests for scripts/lib/registry-preflight.sh — the daemon must push to the local registry over HTTP.

A fake `docker` on PATH stands in for the daemon and answers the probe pull.

Run: pytest scripts/tests/test_registry_preflight.py -q
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

LIB = Path(__file__).resolve().parents[1] / "lib" / "registry-preflight.sh"


def preflight(tmp_path: Path, answer: str) -> subprocess.CompletedProcess:
    docker = tmp_path / "docker"
    docker.write_text(f"#!/bin/sh\necho '{answer}' >&2\nexit 1\n")
    docker.chmod(0o755)
    script = f'set -euo pipefail\nsource "{LIB}"\nrequire_http_registry localhost:5005\n'
    env = {"PATH": f"{tmp_path}:/usr/bin:/bin"}
    return subprocess.run(["bash", "-c", script], capture_output=True, text=True, env=env)


def test_fails_with_the_fix_when_the_daemon_uses_https(tmp_path):
    out = preflight(tmp_path, 'Get "https://localhost:5005/v2/": http: server gave HTTP response to HTTPS client')
    assert out.returncode == 1
    assert '"127.0.0.0/8", "::1/128"' in out.stderr


@pytest.mark.parametrize(
    "answer",
    [
        "Error response from daemon: manifest unknown",
        "Error response from daemon: failed to resolve reference: not found",
    ],
)
def test_passes_when_the_daemon_reaches_the_registry(tmp_path, answer):
    out = preflight(tmp_path, answer)
    assert out.returncode == 0, out.stderr
