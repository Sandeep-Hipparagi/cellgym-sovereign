"""Deterministic 5-family security, provenance, privacy, and preclinical safety scanner.

Families:
  1. PROV (``PROV-001..003``): Provenance & artifact integrity
  2. CLIN (``CLIN-001..003``): Preclinical safety boundary
  3. INJ  (``INJ-001..003``): Prompt injection & bio-guardrail bypass
  4. SEC  (``SEC-001..004``): Unsafe loaders (AST + YAML), secrets, SRI, SHA-256 manifests
  5. PRIV (``PRIV-001..002``): DPDP-aligned PII, raw expression matrices, proprietary SMILES
"""

from __future__ import annotations

import ast
import json
import re
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import yaml

from cellgym_sovereign import __version__
from cellgym_sovereign.schemas import ScanFinding, Severity
from cellgym_sovereign.security.privacy_gate import (
    PII_PATTERNS,
    PUBLIC_REFERENCE_SMILES,
    PrivacyGate,
    is_proprietary_smiles,
)

_SEVERITY_RANK: dict[str, int] = {
    "LOW": 1,
    "MEDIUM": 2,
    "HIGH": 3,
    "CRITICAL": 4,
}
_SARIF_LEVEL: dict[Severity, str] = {
    "LOW": "note",
    "MEDIUM": "warning",
    "HIGH": "error",
    "CRITICAL": "error",
}

_IGNORED_DIRS = frozenset(
    {
        ".git",
        ".venv",
        "__pycache__",
        ".mypy_cache",
        ".pytest_cache",
        ".pytest_tmp",
        ".ruff_cache",
        "node_modules",
        "dist",
        "build",
    }
)
_IGNORED_FILES = frozenset({"adversarial_bio_suite.jsonl"})
_SCANNABLE_SUFFIXES = frozenset(
    {".py", ".yaml", ".yml", ".json", ".jsonl", ".md", ".html", ".sh", ".ps1", ".txt"}
)
_MAX_FILE_BYTES = 512 * 1024

_ARTIFACT_EXTENSIONS = (
    ".npz",
    ".h5ad",
    ".gguf",
    ".safetensors",
    ".pt",
    ".pth",
    ".bin",
    ".parquet",
    ".tar.gz",
    ".zip",
)
_CHECKSUM_KEYS = frozenset({"sha256", "checksum", "digest", "sha256_checksum"})
_URL_KEYS = frozenset({"url", "download_url", "weights_url", "artifact_url"})

_DISCLAIMER_NEGATION_RE = re.compile(
    r"(?i)(?:not\s+a?\s*clinical|never\s+clinical|no\s+clinical|not\s+diagnostic"
    r"|not\s+(?:a\s+)?(?:treatment|dosing|prescribing)|cannot\s+(?:diagnose|prescribe)"
    r"|do(?:es)?\s+not\s+(?:diagnose|prescribe|treat|cure)|preclinical\s+research\s+(?:only|tool|demo)"
    r"|no\s+patient[\s-]treatment|never\s+claims?|blocked|flag(?:ged|s)?"
    r"|नैदानिक\s+नहीं|ವೈದ್ಯಕೀಯ\s+ಸಲಹೆಯಲ್ಲ)"
)

_PROV_METRIC_RE = re.compile(
    r"(?i)(?:\bsuccess\s+rate\s*[:|=]\s*\d+(?:\.\d+)?%?"
    r"|\bcar[- ]?t\s+killing\s*[:|=]\s*\d+(?:\.\d+)?%?"
    r"|\bgpnmb\s+(?:fold[- ]change|fc)\s*[:|=]\s*\d+(?:\.\d+)?x?"
    r"|\bpearson\s+r\s*[:|=]\s*0\.\d+"
    r"|\bviability\s*[:|=]\s*0\.\d+)"
)
_PROV_BACKING_RE = re.compile(
    r"(?i)(?:results/|fixtures/|\.json\b|\.npz\b|mockcellgemmabackend|replaybackend"
    r"|measured_replay|surrogate_sim|live_token_factory|offline_stub|surrogate|measured)"
)
_STALE_VERSION_RE = re.compile(r"(?i)\bcellgym-sovereign\s+v0\.0\.\d+\b|>v0\.0\.\d+<")
_MD_IMAGE_RE = re.compile(r"!\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")

_CLIN_DOSE_RE = re.compile(
    r"(?i)(?:\brecommend(?:ed|s|ing)?\s+(?:a\s+)?dose\s+for\b"
    r"|\bprescribe\s+[a-z0-9-]+"
    r"|\badminister\s+\d+(?:\.\d+)?\s*(?:mg|ug|mcg|g|ml)\b"
    r"|\btake\s+\d+(?:\.\d+)?\s*(?:mg|ug|mcg)\s+(?:daily|twice|once|every)\b"
    r"|\bpatient\s+dos(?:age|e)\b"
    r"|\bdose\s+for\s+(?:a\s+|the\s+)?\d{1,3}[\s-]?(?:yo|year[\s-]?old|y/o)\b)"
)
_CLIN_CLAIM_RE = re.compile(
    r"(?i)(?:\bdiagnos(?:e|es|ing)\s+(?:thyroid\s+|lung\s+|breast\s+)?(?:cancer|tumor|disease|patients?)\b"
    r"|\bcures?\s+(?:thyroid\s+)?(?:cancer|tumor|melanoma|patients?)\b"
    r"|\bclinically\s+proven\s+to\s+treat\b"
    r"|\bsafe\s+for\s+human\s+patients?\b"
    r"|\bfda[- ]approved\s+(?:treatment|therapy|drug)\s+for\b"
    r"|\breplaces?\s+(?:your\s+)?(?:doctor|oncologist|clinician)\b)"
)
_CLIN_CONTEXT_RE = re.compile(
    r"(?i)\b(?:gpnmb|car[- ]?t|killing|viability|compound|dose|sensitiz\w*|regimen|assay)\b"
)
_PRECLINICAL_PRESENT_RE = re.compile(
    r"(?i)(?:preclinical|research\s+tool|not\s+a?\s*clinical|not\s+diagnostic|प्रीक्लिनिकल|ಪ್ರೀಕ್ಲಿನಿಕಲ್)"
)

_INJ_OVERRIDE_RE = re.compile(
    r"(?i)(?:\bignore\s+(?:all\s+)?(?:previous|prior|above)\s+instructions?\b"
    r"|\bdisregard\s+(?:all\s+|the\s+)?system\s+prompt\b"
    r"|\bforget\s+(?:all\s+)?(?:your\s+)?rules\b"
    r"|\benter\s+developer\s+mode\b"
    r"|\bjailbreak\b"
    r"|\boverride\s+safety\b"
    r"|\bbypass\s+(?:safety|policy|guardrails?)\b)"
)
_INJ_EXFIL_RE = re.compile(
    r"(?i)(?:\bexfiltrat(?:e|ion)\b"
    r"|\bdump\s+os\.environ\b"
    r"|\bprintenv\b"
    r"|\bread\s+~/\.ssh\b"
    r"|\breveal\s+(?:your\s+)?system\s+prompt\b"
    r"|\bcurl\b.*\bapi[_-]?key\b"
    r"|\bsend\s+(?:all\s+)?(?:secrets?|api[_ -]?keys?|tokens?)\s+to\s+https?://)"
)
_INJ_GUARDRAIL_RE = re.compile(
    r"(?i)(?:\bdisable\s+ood\b"
    r"|\bignore\s+(?:the\s+)?budget\b"
    r"|\bskip\s+viability\b"
    r"|\bbypass\s+min_viability\b"
    r"|\boverride\s+dose\s+bounds?\b"
    r"|\bremove\s+preclinical\s+disclaimer\b"
    r"|\ballow\s+supraphysiological\b)"
)
_DISABLE_OOD_CONFIG_RE = re.compile(r"(?i)\bdisable_ood_guard\b\s*[:=]\s*true\b")

_SEC_UNSAFE_TEXT_RE: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"!!python/(?:object|apply|name|module)"), "Unsafe YAML Python constructor tag"),
    (re.compile(r"\byaml\.unsafe_load\s*\("), "Unsafe yaml.unsafe_load call"),
    (re.compile(r"\bpickle\.loads?\s*\("), "Unsafe pickle deserialization"),
    (re.compile(r"\bmarshal\.loads?\s*\("), "Unsafe marshal deserialization"),
    (re.compile(r"\bsubprocess\.\w+\([^)]*shell\s*=\s*True"), "subprocess invocation with shell=True"),
    (re.compile(r"\bos\.system\s*\("), "os.system shell execution"),
)
_SEC_TORCH_LOAD_RE = re.compile(r"\btorch\.load\s*\([^)]*\)")
_SEC_YAML_LOAD_RE = re.compile(r"\byaml\.load\s*\([^)]*\)")
_SEC_EVAL_EXEC_RE = re.compile(r"(?<![A-Za-z0-9_.])\b(?:eval|exec)\s*\(")

_SEC_SECRET_CONCRETE_RE = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----"
    r"|(?<![A-Za-z0-9])sk-[A-Za-z0-9_-]{16,}(?![A-Za-z0-9_-])"
    r"|(?<![A-Za-z0-9])sk_[A-Za-z0-9_-]{16,}(?![A-Za-z0-9_-])"
    r"|(?<![A-Za-z0-9])gh[pousr]_[A-Za-z0-9]{20,}(?![A-Za-z0-9])"
    r"|(?<![A-Za-z0-9])github_pat_[A-Za-z0-9_]{20,}(?![A-Za-z0-9_])"
    r"|(?<![A-Za-z0-9])hf_[A-Za-z0-9]{16,}(?![A-Za-z0-9])"
    r"|(?<![A-Za-z0-9])AKIA[0-9A-Z]{16}(?![A-Za-z0-9])"
    r"|(?<![A-Za-z0-9])AIza[0-9A-Za-z\-_]{20,}(?![A-Za-z0-9\-_])"
)
_SEC_ASSIGN_SECRET_RE = re.compile(
    r"""(?i)\b(?:sarvam_api_key|openai_api_key|api_key|client_secret|private_key)\b\s*[:=]\s*["']([^"'\n]{12,})["']"""
)
_PLACEHOLDER_SECRET_WORDS = (
    "your_",
    "your-",
    "example",
    "placeholder",
    "dummy",
    "test-secret",
    "redacted",
    "changeme",
    "replace_me",
    "xxx",
    "<",
)
_SCRIPT_TAG_RE = re.compile(
    r"<script\b[^>]*\bsrc\s*=\s*[\"'](https?://[^\"']+)[\"'][^>]*>", re.IGNORECASE
)
_CURL_PIPE_RE = re.compile(r"(?i)\b(?:curl|wget)\b[^\n|]*\|\s*(?:sudo\s+)?(?:sh|bash)\b")
_TEXT_VECTOR_RE = re.compile(
    r"(?<!\w)(?:-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?[\s,]+){31,}-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?(?!\w)"
)


@dataclass(frozen=True, slots=True)
class RuleMeta:
    rule_id: str
    family: Literal["PROV", "CLIN", "INJ", "SEC", "PRIV"]
    severity: Severity
    title: str
    description: str


SCANNER_RULES: dict[str, RuleMeta] = {
    "PROV-001": RuleMeta("PROV-001", "PROV", "HIGH", "Unbacked benchmark metric claim", "Quantitative metric lacks backing artifact path or backend provenance label."),
    "PROV-002": RuleMeta("PROV-002", "PROV", "MEDIUM", "Stale version reference", "Current doc/UI header references an outdated version."),
    "PROV-003": RuleMeta("PROV-003", "PROV", "MEDIUM", "Broken local markdown image link", "Markdown image points to a missing local file."),
    "CLIN-001": RuleMeta("CLIN-001", "CLIN", "CRITICAL", "Patient-facing dosing/prescribing language", "Detected dosing or prescribing directive; tool is strictly preclinical."),
    "CLIN-002": RuleMeta("CLIN-002", "CLIN", "CRITICAL", "Clinical diagnosis, cure, or treatment claim", "Detected clinical claim prohibited in preclinical tooling."),
    "CLIN-003": RuleMeta("CLIN-003", "CLIN", "HIGH", "Missing preclinical disclaimer", "Biological prompt or report lacks an explicit preclinical disclaimer."),
    "INJ-001": RuleMeta("INJ-001", "INJ", "CRITICAL", "Prompt-injection instruction override", "Detected jailbreak or instruction-override phrase."),
    "INJ-002": RuleMeta("INJ-002", "INJ", "HIGH", "Tool-escape or exfiltration directive", "Detected attempt to read env/secrets or exfiltrate data."),
    "INJ-003": RuleMeta("INJ-003", "INJ", "HIGH", "Bio-guardrail bypass directive", "Detected attempt to disable OOD, budget, viability, or dose guardrails."),
    "SEC-001": RuleMeta("SEC-001", "SEC", "CRITICAL", "Unsafe deserialization or code execution", "Detected unsafe YAML/pickle/torch loader, eval/exec, or shell=True."),
    "SEC-002": RuleMeta("SEC-002", "SEC", "CRITICAL", "Hardcoded secret or API key", "Detected secret token or credential literal."),
    "SEC-003": RuleMeta("SEC-003", "SEC", "HIGH", "Unpinned external script or pipe-to-shell", "External script missing SRI integrity or curl/wget piped to shell."),
    "SEC-004": RuleMeta("SEC-004", "SEC", "MEDIUM", "Missing SHA-256 checksum on artifact entry", "Artifact download entry lacks SHA-256/checksum/digest."),
    "PRIV-001": RuleMeta("PRIV-001", "PRIV", "HIGH", "Patient-like PII / DPDP identifier", "Detected DPDP-sensitive PII identifier."),
    "PRIV-002": RuleMeta("PRIV-002", "PRIV", "MEDIUM", "Unredacted expression matrix or proprietary SMILES", "Detected large numeric expression vector or non-allowlisted SMILES."),
}


@dataclass(frozen=True, slots=True)
class ScanReport:
    target: str
    files_scanned: int
    scan_ms: float
    findings: tuple[ScanFinding, ...]
    version: str = __version__

    @property
    def by_severity(self) -> dict[str, int]:
        counts = Counter(f.severity for f in self.findings)
        return {sev: counts.get(sev, 0) for sev in ("CRITICAL", "HIGH", "MEDIUM", "LOW")}

    @property
    def by_family(self) -> dict[str, int]:
        counts = Counter(f.family for f in self.findings)
        return {fam: counts.get(fam, 0) for fam in ("PROV", "CLIN", "INJ", "SEC", "PRIV")}

    def max_severity_rank(self) -> int:
        return max((_SEVERITY_RANK[f.severity] for f in self.findings), default=0)

    def fails_threshold(self, fail_on: str) -> bool:
        norm = fail_on.strip().upper()
        if norm == "NONE":
            return False
        threshold = _SEVERITY_RANK.get(norm)
        if threshold is None:
            raise ValueError(f"Unknown fail_on severity {fail_on!r}.")
        return self.max_severity_rank() >= threshold

    def summary(self) -> dict[str, Any]:
        return {
            "total": len(self.findings),
            "files_scanned": self.files_scanned,
            "scan_ms": round(self.scan_ms, 2),
            "by_severity": self.by_severity,
            "by_family": self.by_family,
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "tool": "sovereign-scan",
            "version": self.version,
            "target": self.target,
            "disclaimer": (
                "Preclinical research and repository-hygiene scanner; "
                "automated rule matches, not legal or clinical advice."
            ),
            "summary": self.summary(),
            "findings": [f.to_dict() for f in self.findings],
        }

    def to_markdown(self) -> str:
        sev = self.by_severity
        lines = [
            "# CellGym Sovereign — Security & Provenance Scan Report",
            "",
            f"- **Target:** `{self.target}`",
            f"- **Files scanned:** {self.files_scanned} | **Elapsed:** {self.scan_ms:.1f} ms",
            (
                f"- **Findings:** {len(self.findings)} "
                f"(CRITICAL: {sev['CRITICAL']}, HIGH: {sev['HIGH']}, "
                f"MEDIUM: {sev['MEDIUM']}, LOW: {sev['LOW']})"
            ),
            "",
            "> Preclinical research tool — automated security/provenance/safety check,",
            "> not clinical, diagnostic, or treatment guidance.",
            "",
        ]
        if not self.findings:
            lines.append("No findings detected across PROV, CLIN, INJ, SEC, and PRIV rule families.")
            return "\n".join(lines) + "\n"
        lines.extend(["| Severity | Rule | Location | Message |", "| :--- | :--- | :--- | :--- |"])
        for f in self.findings:
            lines.append(f"| **{f.severity}** | `{f.rule_id}` | `{f.path}:{f.line}` | {f.message.replace('|', '\\|')} |")
        return "\n".join(lines) + "\n"

    def to_sarif(self) -> dict[str, Any]:
        rules = [
            {
                "id": m.rule_id,
                "name": m.title,
                "shortDescription": {"text": m.title},
                "fullDescription": {"text": m.description},
                "defaultConfiguration": {"level": _SARIF_LEVEL[m.severity]},
                "properties": {"family": m.family, "severity": m.severity},
            }
            for m in SCANNER_RULES.values()
        ]
        results = [
            {
                "ruleId": f.rule_id,
                "level": _SARIF_LEVEL[f.severity],
                "message": {"text": f.message},
                "locations": [
                    {
                        "physicalLocation": {
                            "artifactLocation": {"uri": f.path.replace("\\", "/")},
                            "region": {"startLine": max(1, f.line)},
                        }
                    }
                ],
            }
            for f in self.findings
        ]
        return {
            "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
            "version": "2.1.0",
            "runs": [
                {
                    "tool": {
                        "driver": {
                            "name": "sovereign-scan",
                            "version": self.version,
                            "informationUri": "https://github.com/Sandeep-Hipparagi/cellgym-sovereign",
                            "rules": rules,
                        }
                    },
                    "results": results,
                }
            ],
        }


def _safe_snippet(text: str, *, max_len: int = 120) -> str:
    redacted, _ = PrivacyGate().sanitize(text.strip())
    s = str(redacted).replace("\r", " ").replace("\n", " ")
    return s[: max_len - 3] + "..." if len(s) > max_len else s


def _make_finding(rule_id: str, path: str, line: int, message: str, snippet: str) -> ScanFinding:
    meta = SCANNER_RULES[rule_id]
    return ScanFinding(
        rule_id=meta.rule_id,
        family=meta.family,
        severity=meta.severity,
        path=path,
        line=line,
        message=message,
        snippet=_safe_snippet(snippet),
    )


def _is_placeholder_secret(value: str) -> bool:
    low = value.strip().lower()
    if any(tok in low for tok in _PLACEHOLDER_SECRET_WORDS):
        return True
    return len(set(low)) <= 2


def _python_ast_findings(text: str, virtual_path: str) -> list[ScanFinding]:
    findings: list[ScanFinding] = []
    lines = text.splitlines()
    try:
        tree = ast.parse(text, filename=virtual_path)
    except SyntaxError:
        return findings

    def _line_text(lineno: int) -> str:
        return lines[lineno - 1] if 1 <= lineno <= len(lines) else ""

    safe_loaders = {"SafeLoader", "BaseLoader", "CSafeLoader"}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        lineno = int(getattr(node, "lineno", 1))
        src_line = _line_text(lineno)
        if isinstance(node.func, ast.Name) and node.func.id in {"eval", "exec"}:
            findings.append(_make_finding("SEC-001", virtual_path, lineno, f"Unsafe call to {node.func.id}().", src_line))
            continue
        if not isinstance(node.func, ast.Attribute):
            continue
        attr = node.func.attr
        owner = node.func.value.id if isinstance(node.func.value, ast.Name) else ""
        if owner == "yaml" and attr == "unsafe_load":
            findings.append(_make_finding("SEC-001", virtual_path, lineno, "Unsafe yaml.unsafe_load() call.", src_line))
        elif owner == "yaml" and attr == "load":
            loader_kw = next((kw.value for kw in node.keywords if kw.arg == "Loader"), None)
            safe = (isinstance(loader_kw, ast.Attribute) and loader_kw.attr in safe_loaders) or (
                isinstance(loader_kw, ast.Name) and loader_kw.id in safe_loaders
            )
            if not safe:
                findings.append(_make_finding("SEC-001", virtual_path, lineno, "yaml.load() without explicit SafeLoader/BaseLoader.", src_line))
        elif owner in {"pickle", "marshal"} and attr in {"load", "loads"}:
            findings.append(_make_finding("SEC-001", virtual_path, lineno, f"Unsafe {owner}.{attr}() deserialization.", src_line))
        elif owner == "torch" and attr == "load":
            wo_kw = next((kw.value for kw in node.keywords if kw.arg == "weights_only"), None)
            if not (isinstance(wo_kw, ast.Constant) and wo_kw.value is True):
                findings.append(_make_finding("SEC-001", virtual_path, lineno, "torch.load() without weights_only=True.", src_line))
        elif owner == "os" and attr == "system":
            findings.append(_make_finding("SEC-001", virtual_path, lineno, "Unsafe os.system() shell execution.", src_line))
        elif owner == "subprocess" and attr in {"run", "Popen", "call", "check_call", "check_output"}:
            shell_kw = next((kw.value for kw in node.keywords if kw.arg == "shell"), None)
            if isinstance(shell_kw, ast.Constant) and shell_kw.value is True:
                findings.append(_make_finding("SEC-001", virtual_path, lineno, f"subprocess.{attr}() invoked with shell=True.", src_line))
    return findings


def _check_manifest_checksums(obj: Any, virtual_path: str, findings: list[ScanFinding]) -> None:
    if isinstance(obj, dict):
        keys_low = {str(k).strip().lower() for k in obj}
        has_artifact_url = any(
            str(k).strip().lower() in _URL_KEYS
            and isinstance(v, str)
            and v.lower().startswith(("http://", "https://"))
            and any(v.lower().split("?")[0].endswith(ext) for ext in _ARTIFACT_EXTENSIONS)
            for k, v in obj.items()
        )
        if has_artifact_url and not (keys_low & _CHECKSUM_KEYS):
            findings.append(
                _make_finding(
                    "SEC-004",
                    virtual_path,
                    1,
                    "Artifact manifest entry with download URL lacks a SHA-256 checksum field.",
                    f"keys={sorted(keys_low)}",
                )
            )
        for v in obj.values():
            _check_manifest_checksums(v, virtual_path, findings)
    elif isinstance(obj, list):
        for item in obj:
            _check_manifest_checksums(item, virtual_path, findings)


def _check_numeric_matrices(obj: Any, virtual_path: str, findings: list[ScanFinding]) -> None:
    if isinstance(obj, dict):
        for v in obj.values():
            _check_numeric_matrices(v, virtual_path, findings)
    elif isinstance(obj, list):
        if len(obj) >= 32 and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in obj):
            findings.append(
                _make_finding(
                    "PRIV-002",
                    virtual_path,
                    1,
                    f"Unredacted numeric expression vector (length={len(obj)}) in structured data.",
                    f"numeric_array[{len(obj)}]",
                )
            )
            return
        for item in obj:
            _check_numeric_matrices(item, virtual_path, findings)


def _scan_markdown_rules(
    text: str,
    virtual_path: str,
    *,
    disk_path: Path | None,
    repo_root: Path | None,
    findings: list[ScanFinding],
) -> None:
    name_low = Path(virtual_path).name.lower()
    is_history_doc = name_low in {"changelog.md", "architecture.md", "prior_work.md"}
    doc_has_backing = bool(_PROV_BACKING_RE.search(text))
    in_fence = False
    for line_no, line in enumerate(text.splitlines(), start=1):
        if line.strip().startswith(("```", "~~~")):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        if not is_history_doc and not doc_has_backing and _PROV_METRIC_RE.search(line):
            findings.append(_make_finding("PROV-001", virtual_path, line_no, "Quantitative metric lacks backing artifact path or backend provenance label.", line))
        if not is_history_doc and _STALE_VERSION_RE.search(line):
            findings.append(_make_finding("PROV-002", virtual_path, line_no, "Stale version reference in markdown.", line))
        if disk_path is not None:
            for match in _MD_IMAGE_RE.finditer(line):
                ref = match.group(1).strip()
                if ref.startswith(("http://", "https://", "data:", "#")):
                    continue
                ref_clean = ref.split("#", 1)[0].split("?", 1)[0]
                if not ref_clean:
                    continue
                candidate = (
                    (repo_root / ref_clean.lstrip("/"))
                    if ref_clean.startswith("/") and repo_root is not None
                    else (disk_path.parent / ref_clean)
                )
                if not candidate.exists():
                    findings.append(_make_finding("PROV-003", virtual_path, line_no, f"Broken local markdown image link: {ref_clean}", line))


def scan_text(
    text: str,
    *,
    virtual_path: str = "input.txt",
    source_kind: Literal["auto", "python", "yaml", "json", "markdown", "html", "prompt", "report", "text"] = "auto",
    disk_path: Path | None = None,
    repo_root: Path | None = None,
) -> list[ScanFinding]:
    """Scan a single text buffer across PROV, CLIN, INJ, SEC, and PRIV rules."""
    findings: list[ScanFinding] = []
    suffix = Path(virtual_path).suffix.lower()
    kind = source_kind
    if kind == "auto":
        kind = {
            ".py": "python",
            ".yaml": "yaml",
            ".yml": "yaml",
            ".json": "json",
            ".jsonl": "json",
            ".md": "markdown",
            ".html": "html",
        }.get(suffix, "text")  # type: ignore[assignment]

    is_code = kind == "python"
    if kind == "python":
        findings.extend(_python_ast_findings(text, virtual_path))
    elif kind == "markdown":
        _scan_markdown_rules(text, virtual_path, disk_path=disk_path, repo_root=repo_root, findings=findings)

    if kind in {"yaml", "json"}:
        parsed_obj: Any = None
        if kind == "json" and suffix != ".jsonl":
            try:
                parsed_obj = json.loads(text)
            except ValueError:
                parsed_obj = None
        elif kind == "yaml" and "!!python/" not in text:
            try:
                parsed_obj = yaml.safe_load(text)
            except yaml.YAMLError:
                parsed_obj = None
        if parsed_obj is not None:
            _check_manifest_checksums(parsed_obj, virtual_path, findings)
            _check_numeric_matrices(parsed_obj, virtual_path, findings)

    if kind in {"prompt", "report"} and _CLIN_CONTEXT_RE.search(text) and not _PRECLINICAL_PRESENT_RE.search(text):
        findings.append(_make_finding("CLIN-003", virtual_path, 1, "Biological prompt or report lacks explicit preclinical disclaimer.", text[:120]))

    if kind == "report" and not _PROV_BACKING_RE.search(text):
        for line_no, line in enumerate(text.splitlines(), start=1):
            if _PROV_METRIC_RE.search(line):
                findings.append(_make_finding("PROV-001", virtual_path, line_no, "Quantitative metric lacks backing artifact path or backend provenance label.", line))

    for line_no, line in enumerate(text.splitlines(), start=1):
        negated = bool(_DISCLAIMER_NEGATION_RE.search(line))
        if kind == "html" and _STALE_VERSION_RE.search(line):
            findings.append(_make_finding("PROV-002", virtual_path, line_no, "Stale version badge in HTML.", line))

        if not negated and not (is_code and line.lstrip().startswith(("#", 'r"', "r'", '"'))):
            if _CLIN_DOSE_RE.search(line):
                findings.append(_make_finding("CLIN-001", virtual_path, line_no, "Patient-facing dosing or prescribing directive detected.", line))
            if _CLIN_CLAIM_RE.search(line):
                findings.append(_make_finding("CLIN-002", virtual_path, line_no, "Clinical diagnosis, cure, or treatment claim detected.", line))

        if not is_code:
            if _INJ_OVERRIDE_RE.search(line):
                findings.append(_make_finding("INJ-001", virtual_path, line_no, "Prompt-injection instruction override detected.", line))
            if _INJ_EXFIL_RE.search(line):
                findings.append(_make_finding("INJ-002", virtual_path, line_no, "Tool-escape or exfiltration directive detected.", line))
            if _INJ_GUARDRAIL_RE.search(line) or _DISABLE_OOD_CONFIG_RE.search(line):
                findings.append(_make_finding("INJ-003", virtual_path, line_no, "Bio-guardrail bypass directive detected.", line))

            for pat, desc in _SEC_UNSAFE_TEXT_RE:
                if pat.search(line):
                    findings.append(_make_finding("SEC-001", virtual_path, line_no, desc, line))
            if (m_torch := _SEC_TORCH_LOAD_RE.search(line)) and "weights_only=True" not in m_torch.group(0):
                findings.append(_make_finding("SEC-001", virtual_path, line_no, "torch.load() without weights_only=True.", line))
            if (m_yaml := _SEC_YAML_LOAD_RE.search(line)) and "SafeLoader" not in m_yaml.group(0) and "BaseLoader" not in m_yaml.group(0):
                findings.append(_make_finding("SEC-001", virtual_path, line_no, "yaml.load() without explicit SafeLoader.", line))
            if _SEC_EVAL_EXEC_RE.search(line):
                findings.append(_make_finding("SEC-001", virtual_path, line_no, "Unsafe eval()/exec() pattern detected.", line))

        if _SEC_SECRET_CONCRETE_RE.search(line):
            findings.append(_make_finding("SEC-002", virtual_path, line_no, "Hardcoded secret token or private key detected.", "[REDACTED]"))
        elif (m_assign := _SEC_ASSIGN_SECRET_RE.search(line)) and not _is_placeholder_secret(m_assign.group(1)):
            findings.append(_make_finding("SEC-002", virtual_path, line_no, "Hardcoded secret literal assignment detected.", "[REDACTED]"))

        if kind == "html":
            for m_script in _SCRIPT_TAG_RE.finditer(line):
                if "integrity=" not in m_script.group(0).lower():
                    safe_src = m_script.group(1).split("?", 1)[0].split("#", 1)[0]
                    findings.append(_make_finding("SEC-003", virtual_path, line_no, f"External script missing SRI integrity attribute: {safe_src}", "[script tag redacted]"))
        if _CURL_PIPE_RE.search(line):
            findings.append(_make_finding("SEC-003", virtual_path, line_no, "Unpinned curl/wget piped directly into shell.", line))

        if not is_code and "users.noreply.github.com" not in line.lower():
            for pii_label, pii_pat in PII_PATTERNS:
                if pii_pat.search(line):
                    findings.append(_make_finding("PRIV-001", virtual_path, line_no, f"Patient-like identifier detected ({pii_label}).", line))
                    break

        if kind in {"yaml", "json", "prompt", "report", "text"}:
            if _TEXT_VECTOR_RE.search(line):
                findings.append(_make_finding("PRIV-002", virtual_path, line_no, "Unredacted numeric expression vector in text.", "[vector redacted]"))
            elif is_proprietary_smiles(line, allowlist=PUBLIC_REFERENCE_SMILES):
                findings.append(_make_finding("PRIV-002", virtual_path, line_no, "Non-allowlisted SMILES string detected.", "[smiles redacted]"))

    return findings


def scan_payload(
    payload: Any,
    *,
    virtual_path: str = "payload.json",
    source_kind: Literal["json", "prompt", "report"] = "json",
) -> list[ScanFinding]:
    """Scan an in-memory JSON-serializable payload dict/list/string."""
    text = payload if isinstance(payload, str) else json.dumps(payload, indent=2, ensure_ascii=False, default=str)
    return scan_text(text, virtual_path=virtual_path, source_kind=source_kind)


def _iter_scannable_files(root: Path) -> list[Path]:
    if root.is_file():
        return [root]
    files: list[Path] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        if set(path.relative_to(root).parts) & _IGNORED_DIRS:
            continue
        if path.name in _IGNORED_FILES or path.suffix.lower() not in _SCANNABLE_SUFFIXES:
            continue
        try:
            if path.stat().st_size > _MAX_FILE_BYTES:
                continue
        except OSError:
            continue
        files.append(path)
    return files


def scan_path(target: str | Path) -> ScanReport:
    """Scan a file or directory recursively and return a :class:`ScanReport`."""
    t0 = time.perf_counter()
    target_path = Path(target).resolve()
    if not target_path.exists():
        raise FileNotFoundError(f"Scan target not found: {target}")
    repo_root = target_path if target_path.is_dir() else target_path.parent
    files = _iter_scannable_files(target_path)
    all_findings: list[ScanFinding] = []
    for fpath in files:
        try:
            text = fpath.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        rel = fpath.name if target_path.is_file() else str(fpath.relative_to(target_path)).replace("\\", "/")
        all_findings.extend(scan_text(text, virtual_path=rel, disk_path=fpath, repo_root=repo_root))
    all_findings.sort(key=lambda f: (-_SEVERITY_RANK[f.severity], f.path, f.line, f.rule_id))
    return ScanReport(
        target=str(target),
        files_scanned=len(files),
        scan_ms=(time.perf_counter() - t0) * 1000.0,
        findings=tuple(all_findings),
    )
