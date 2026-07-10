"""GitHub 업로드 전 API 키·비밀 정보 유출 여부를 검사한다.

.gitignore에 등록된 파일(secrets.toml, api key txt 등)은 검사 대상에서 제외합니다.

사용법:
    python check_secrets.py
"""

from __future__ import annotations

import fnmatch
import re
import sys
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parent

SKIP_DIRS = {
    ".git",
    "venv",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".streamlit/cache",
}

SKIP_FILES = {
    "check_secrets.py",
}

PLACEHOLDER_MARKERS = (
    "발급받은",
    "your_api_key",
    "your-api-key",
    "example",
    "placeholder",
    "xxx",
    "changeme",
)

SECRET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("Google API key (AIza...)", re.compile(r"AIza[0-9A-Za-z\-_]{20,}")),
    ("Gemini / GCP key (AQ....)", re.compile(r"AQ\.[0-9A-Za-z\-_]{20,}")),
    (
        "GEMINI_API_KEY assignment",
        re.compile(
            r"GEMINI_API_KEY\s*[=:]\s*[\"']?([^\"'\s#]+)",
            re.IGNORECASE,
        ),
    ),
]


def _load_gitignore_rules() -> list[tuple[str, bool]]:
    gitignore = ROOT / ".gitignore"
    if not gitignore.exists():
        return []

    rules: list[tuple[str, bool]] = []
    for raw_line in gitignore.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        negate = line.startswith("!")
        pattern = line[1:] if negate else line
        rules.append((pattern, negate))
    return rules


def _match_gitignore(relative_posix: str, is_dir: bool, rules: list[tuple[str, bool]]) -> bool:
    ignored = False
    for pattern, negate in rules:
        if pattern.endswith("/"):
            if not is_dir:
                continue
            pattern = pattern.rstrip("/")

        if "/" in pattern:
            matched = fnmatch.fnmatch(relative_posix, pattern)
        else:
            matched = fnmatch.fnmatch(relative_posix, pattern)
            if not matched:
                matched = fnmatch.fnmatch(PurePosixPath(relative_posix).name, pattern)

        if matched:
            ignored = not negate
    return ignored


def _is_ignored(path: Path, rules: list[tuple[str, bool]]) -> bool:
    try:
        relative = path.relative_to(ROOT).as_posix()
    except ValueError:
        return True
    return _match_gitignore(relative, path.is_dir(), rules)


def _is_placeholder(value: str) -> bool:
    lowered = value.lower()
    return any(marker in lowered for marker in PLACEHOLDER_MARKERS)


def _should_skip(path: Path, rules: list[tuple[str, bool]]) -> bool:
    if path.name in SKIP_FILES:
        return True
    if path.name.endswith(".example"):
        return True
    if any(part in SKIP_DIRS for part in path.parts):
        return True
    return _is_ignored(path, rules)


def scan_file(path: Path) -> list[str]:
    findings: list[str] = []
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except OSError as exc:
        return [f"{path}: 파일을 읽을 수 없습니다 ({exc})"]

    for label, pattern in SECRET_PATTERNS:
        for match in pattern.finditer(text):
            if label.startswith("GEMINI_API_KEY"):
                value = match.group(1)
                if _is_placeholder(value):
                    continue
                if len(value) < 10:
                    continue
            findings.append(f"{path.relative_to(ROOT).as_posix()}: {label} 패턴 감지")
            break
    return findings


def main() -> int:
    rules = _load_gitignore_rules()
    findings: list[str] = []

    for path in sorted(ROOT.rglob("*")):
        if not path.is_file() or _should_skip(path, rules):
            continue
        if path.suffix.lower() in {".pyc", ".pyo", ".pyd", ".exe", ".dll", ".so"}:
            continue
        findings.extend(scan_file(path))

    if findings:
        print("Git에 포함될 파일 중 API 키가 감지되었습니다.")
        print("GitHub에 올리기 전에 아래 파일을 확인하세요.\n")
        for item in findings:
            print(f"  - {item}")
        print(
            "\nAPI 키는 `.streamlit/secrets.toml`에만 보관하고, "
            "`.streamlit/secrets.toml.example`만 커밋하세요."
        )
        return 1

    print("검사 완료: Git에 올릴 파일에서 API 키를 찾지 못했습니다.")
    print("(.streamlit/secrets.toml, api key txt 등은 .gitignore로 제외됩니다.)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
