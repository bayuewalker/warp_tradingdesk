"""Local secret scan over git-tracked files (§12). Exit 1 on any finding; prints locations, never the match."""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

PATTERNS: dict[str, re.Pattern[str]] = {
    "nvidia_api_key": re.compile(r"nvapi-[A-Za-z0-9_-]{20,}"),
    "openrouter_key": re.compile(r"sk-or-(v1-)?[A-Za-z0-9]{20,}"),
    "openai_style_key": re.compile(r"\bsk-[A-Za-z0-9]{32,}"),
    "github_token": re.compile(r"\b(ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{30,}"),
    "github_pat": re.compile(r"github_pat_[A-Za-z0-9_]{40,}"),
    "telegram_bot_token": re.compile(r"\b\d{8,10}:[A-Za-z0-9_-]{35}\b"),
    "fly_token": re.compile(r"\bFlyV1 [A-Za-z0-9+/=_,-]{20,}|fm[12]_[A-Za-z0-9+/=_-]{20,}"),
    "aws_access_key": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    "private_key": re.compile(r"-----BEGIN (RSA |EC |OPENSSH |)PRIVATE KEY-----"),
    "supabase_jwt": re.compile(r"\beyJ[A-Za-z0-9_-]{15,}\.eyJ[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{20,}"),
    "postgres_url_with_password": re.compile(
        r"postgres(?:ql)?(?:\+\w+)?://[^:\s/<>]+:[^@\s<>]{6,}@(?!example\.invalid)"
    ),
}
SKIP_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".ico", ".woff", ".woff2", ".pdf"}
SKIP_FILES = {"frontend/package-lock.json"}


def tracked_files(root: Path) -> list[Path]:
    out = subprocess.run(["git", "ls-files", "-z"], cwd=root, capture_output=True, check=True)  # noqa: S607
    return [root / p for p in out.stdout.decode().split("\0") if p]


def scan(root: Path) -> list[tuple[str, int, str]]:
    findings: list[tuple[str, int, str]] = []
    for path in tracked_files(root):
        rel = path.relative_to(root).as_posix()
        if rel in SKIP_FILES or path.suffix in SKIP_SUFFIXES or not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        for lineno, line in enumerate(text.splitlines(), start=1):
            if "secret-scan: allow" in line:
                continue
            for name, pattern in PATTERNS.items():
                if pattern.search(line):
                    findings.append((rel, lineno, name))
    return findings


def main() -> int:
    cmd = ["git", "rev-parse", "--show-toplevel"]
    root = Path(subprocess.run(cmd, capture_output=True, check=True, text=True).stdout.strip())  # noqa: S603
    findings = scan(root)
    for rel, lineno, name in findings:
        print(f"secret-scan: {rel}:{lineno}: possible {name}")
    print(f"secret-scan: {len(findings)} finding(s)")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
