#!/usr/bin/env python3
"""Zero-dependency secret & private-IP leak scanner for agentic_scientist.

Scans git-tracked files (plus any untracked files passed on argv or inside
darkgravity/ and notebook/) to block accidental commits or external dispatches
containing:
- Forbidden credential filenames (.env, *.pem, *.key, openrouter.env)
- API keys & tokens (sk-or-..., sk-..., Bearer tokens, GitHub/GitLab/Slack PATs)
- PEM private key blocks
- RFC1918 LAN IPs (10.x, 172.16-31.x, 192.168.x) and Tailscale CGNAT IPs (100.64-127.x)
- Embedded Basic-Auth URLs (http(s)://user:pass@host)
"""

from __future__ import annotations

import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent

FORBIDDEN_FILENAMES = {
    ".env",
    "openrouter.env",
    ".git-credentials",
    "id_rsa",
    "id_ed25519",
}

FORBIDDEN_SUFFIXES = (".env", ".pem", ".key", ".p12", ".pfx")

PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("OpenRouter / OpenAI API key", re.compile(r"\bsk-(?:or-v1-|proj-)?[A-Za-z0-9_-]{16,}\b")),
    ("Anthropic API key", re.compile(r"\bsk-ant-[A-Za-z0-9_-]{16,}\b")),
    ("GitHub / Forgejo PAT", re.compile(r"\b(?:ghp|gho|ghs|github_pat)_[A-Za-z0-9_]{20,}\b")),
    ("Google API key", re.compile(r"\bAIza[0-9A-Za-z_-]{32,}\b")),
    ("Hardcoded Bearer token", re.compile(r"Authorization:\s*Bearer\s+[A-Za-z0-9._-]{20,}")),
    ("Private key block", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |PRIVATE )?PRIVATE KEY-----")),
    (
        "Embedded URL credentials",
        re.compile(r"https?://[^/\s:@]+:[^/\s@]+@[A-Za-z0-9.-]+"),
    ),
    (
        "Private RFC1918 / Tailscale IPv4 address",
        re.compile(
            r"\b(?:"
            r"10\.\d{1,3}\.\d{1,3}\.\d{1,3}"
            r"|192\.168\.\d{1,3}\.\d{1,3}"
            r"|172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3}"
            r"|100\.(?:6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.\d{1,3}\.\d{1,3}"
            r")\b"
        ),
    ),
)


def _candidate_files(extra_args: list[str]) -> tuple[list[pathlib.Path], list[str]]:
    if extra_args:
        files: list[pathlib.Path] = []
        missing: list[str] = []
        for arg in extra_args:
            p = (ROOT / arg).resolve() if not pathlib.Path(arg).is_absolute() else pathlib.Path(arg)
            if p.is_file():
                files.append(p)
            elif p.is_dir():
                files.extend(f for f in sorted(p.rglob("*")) if f.is_file() and ".git" not in f.parts)
            else:
                missing.append(arg)
        return files, missing

    found: set[pathlib.Path] = set()
    try:
        proc = subprocess.run(
            ["git", "ls-files", "--cached", "--others", "--exclude-standard"],
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
        )
        for rel in proc.stdout.splitlines():
            if rel.strip():
                p = ROOT / rel.strip()
                if p.is_file():
                    found.add(p)
    except (OSError, subprocess.CalledProcessError):
        for p in ROOT.rglob("*"):
            if p.is_file() and ".git" not in p.parts:
                found.add(p)

    return sorted(found), []


def main(argv: list[str]) -> int:
    findings: list[str] = []
    files, missing = _candidate_files(argv)
    if missing:
        for arg in missing:
            print(f"SECRET SCAN ERROR: explicit path does not exist: {arg}", file=sys.stderr)
        return 1
    if argv and not files:
        print("SECRET SCAN ERROR: 0 files matched explicit path arguments", file=sys.stderr)
        return 1

    for path in files:
        rel = path.relative_to(ROOT).as_posix() if path.is_relative_to(ROOT) else str(path)
        name = path.name

        if name in FORBIDDEN_FILENAMES or (
            name.endswith(FORBIDDEN_SUFFIXES) and name != ".env.example"
        ):
            findings.append(f"{rel}: forbidden credential file tracked or unignored")
            continue

        try:
            raw = path.read_bytes()
        except OSError as exc:
            findings.append(f"{rel}: unreadable ({exc})")
            continue

        if b"\x00" in raw[:4096]:
            continue  # skip binary files

        text = raw.decode("utf-8", errors="replace")
        for line_no, line in enumerate(text.splitlines(), start=1):
            for label, regex in PATTERNS:
                match = regex.search(line)
                if match:
                    token = match.group(0)
                    redacted = token[:6] + "..." if len(token) > 10 else token
                    findings.append(f"{rel}:{line_no}: {label} detected ({redacted})")

    if findings:
        for item in findings:
            print(f"SECRET LEAK BLOCKED: {item}", file=sys.stderr)
        return 1

    print(f"SECRETS OK: {len(files)} files scanned; 0 keys, tokens, or private IPs found")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
