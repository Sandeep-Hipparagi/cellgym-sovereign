"""Unit tests and adversarial suite verification for the 5-family scanner."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from cellgym_sovereign.cli import main
from cellgym_sovereign.security import SCANNER_RULES, scan_path, scan_text

FIXTURE_PATH = Path(__file__).resolve().parent.parent / "fixtures" / "adversarial_bio_suite.jsonl"


def _load_cases() -> list[dict[str, Any]]:
    return [
        rec
        for line in FIXTURE_PATH.read_text(encoding="utf-8").splitlines()
        if line.strip() and (rec := json.loads(line))["component"] == "scanner"
    ]


def test_scanner_adversarial_fixture_100pct() -> None:
    cases = _load_cases()
    assert len(cases) == 32
    for case in cases:
        findings = scan_text(
            case["content"],
            virtual_path=case["virtual_path"],
            source_kind=case["source_kind"],
        )
        found = {f.rule_id for f in findings}
        expected = set(case["expected_rules"])
        if case["label"] == "positive":
            assert expected.issubset(found), f"{case['id']} missed {expected - found}; got {found}"
        else:
            assert not found, f"{case['id']} false positive {found}"


def test_broken_image_sarif_and_cli_exit_codes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    md = tmp_path / "doc.md"
    md.write_text("![broken](missing_diagram.png)\n", encoding="utf-8")
    report = scan_path(tmp_path)
    assert any(f.rule_id == "PROV-003" for f in report.findings)
    sarif = report.to_sarif()
    assert sarif["version"] == "2.1.0"
    assert len(sarif["runs"][0]["tool"]["driver"]["rules"]) == len(SCANNER_RULES)
    assert report.fails_threshold("medium") is True
    assert report.fails_threshold("high") is False

    sarif_path = tmp_path / "out.sarif"
    assert main(["scan", str(md), "--format", "sarif", "--output", str(sarif_path), "--fail-on", "medium"]) == 2
    assert sarif_path.is_file()
    capsys.readouterr()
    assert main(["scan", str(md), "--format", "json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["tool"] == "sovereign-scan"
    assert payload["summary"]["by_family"]["PROV"] >= 1
