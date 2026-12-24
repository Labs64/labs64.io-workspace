"""Tests for scripts/list-updates.py.

The risk is a report that says "up to date" when it could not look, so failures are tested as well as parsing.
Maven and pip are replaced; no test needs the network.

Run: pytest scripts/tests/test_list_updates.py -q
"""

from __future__ import annotations

import importlib.util
import re
import subprocess
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "list-updates.py"
spec = importlib.util.spec_from_file_location("list_updates", SCRIPT)
list_updates = importlib.util.module_from_spec(spec)
spec.loader.exec_module(list_updates)

MAVEN_OUTPUT = """\
[INFO] The following version properties are referencing the newest available version:
[INFO]   ${aws-sdk.version} ........................................ 2.61.7
[INFO] The following plugin updates are available:
[INFO]   org.openapitools:openapi-generator-maven-plugin ..... 7.28.0 -> 7.29.0
[INFO] Require Maven 3.9.0 to use the following plugin updates:
[INFO]   org.codehaus.mojo:exec-maven-plugin ....................... 3.8.0
[INFO] The following version property updates are available:
[INFO]   ${lib.version} ....................................... 1.0 -> 1.1
"""


def write(root: Path, name: str, text: str = "") -> None:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def fake_run(returncode: int, stdout: str = "", stderr: str = ""):
    return lambda command, **kwargs: subprocess.CompletedProcess(command, returncode, stdout, stderr)


def test_parse_maven_takes_only_lines_with_a_newer_version():
    assert list_updates.parse_maven(MAVEN_OUTPUT) == {
        ("org.openapitools:openapi-generator-maven-plugin", "7.28.0", "7.29.0"),
        ("${lib.version}", "1.0", "1.1"),
    }


def test_snapshot_and_flavour_changes_are_not_updates():
    assert not list_updates.is_update("0.0.0-SNAPSHOT", "0.1.8")
    assert not list_updates.is_update("33.8.0-android", "33.8.0-jre")
    assert list_updates.is_update("33.8.0-android", "33.9.0-jre")


def test_prereleases_are_ignored_and_releases_are_not():
    ignored = re.compile(list_updates.MAVEN_IGNORED)
    for version in ("4.0.0-beta-1", "35.1.0-beta.2", "7.0.0-M4", "2.0-RC1", "1.0-alpha"):
        assert ignored.fullmatch(version), version
    for version in ("4.0.0", "33.8.0-android", "33.8.0-jre", "6.0.0.Final"):
        assert not ignored.fullmatch(version), version


def test_parse_requirements_skips_options_comments_and_unversioned():
    text = "-r requirements.txt\n# note\nfastapi==1.0\nPyJWT[crypto]==2.0  # why\npydantic>=2.1\nhttpx\n"
    assert list_updates.parse_requirements(text) == {("fastapi", "1.0"), ("PyJWT", "2.0"), ("pydantic", "2.1")}


def test_parse_pyproject_reads_dependencies_and_extras():
    text = '[project]\ndependencies = ["a==1"]\n[project.optional-dependencies]\ndev = ["b>=2", "c"]\n'
    assert list_updates.parse_pyproject(text) == {("a", "1"), ("b", "2")}


def test_maven_roots_are_the_outermost_poms_outside_build_output(tmp_path):
    for name in ("app/pom.xml", "app/child/pom.xml", "tool/pom.xml", "target/pom.xml"):
        write(tmp_path, name)
    assert sorted(list_updates.maven_roots(tmp_path)) == [tmp_path / "app", tmp_path / "tool"]


def test_python_report_lists_a_package_once_with_the_folders_declaring_it(tmp_path, monkeypatch):
    write(tmp_path, "a/requirements.txt", "old==1\ncurrent==2\n")
    write(tmp_path, "b/requirements.txt", "old==1\n")
    monkeypatch.setattr(list_updates, "latest_version", lambda name, declared: "2")
    assert list_updates.python_report(tmp_path) == (["old  1 -> 2  (a, b)"], [])


def test_failed_pip_query_is_an_error_not_up_to_date(tmp_path, monkeypatch, capsys):
    write(tmp_path, "requirements.txt", "gone==1\n")
    monkeypatch.setattr(list_updates.subprocess, "run", fake_run(1, stderr="index unreachable"))
    assert list_updates.report(tmp_path) is False
    out = capsys.readouterr().out
    assert "FAILED" in out and "index unreachable" in out and "up to date" not in out


def test_failed_maven_run_is_an_error_not_up_to_date(tmp_path, monkeypatch, capsys):
    write(tmp_path, "pom.xml")
    monkeypatch.setattr(list_updates.subprocess, "run", fake_run(1, stdout="[FATAL] Non-resolvable parent POM\n"))
    assert list_updates.report(tmp_path) is False
    out = capsys.readouterr().out
    assert "Non-resolvable parent POM" in out and "up to date" not in out
