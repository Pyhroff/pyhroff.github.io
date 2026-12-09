"""Glue between the page and mcpaudit's config checker (the vendored mcpaudit/ package next to this file).

The page writes nothing but the pasted text, into a temporary folder in the browser's in-memory file system,
under the name the chosen client uses. That way the checker sees the same file name and contents it would see
on disk, and line numbers come from the real text. Every function returns JSON for the page.
"""
from __future__ import annotations

import json
import shutil
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

from mcpaudit import __version__
from mcpaudit import config as cfg

MAX_CHARS = 500_000
_EXACT = cfg._EXACT_VERSION  # the page sends registry answers; only exact versions are written in

# The <select id="kind"> options on the page; test_checker.py checks they match.
FILES: dict[str, str] = {
    "claude-desktop": "claude_desktop_config.json",
    "claude-code": ".mcp.json",
    "cursor": ".cursor/mcp.json",
    "vscode": ".vscode/mcp.json",
    "cline": "Code/User/globalStorage/saoudrizwan.claude-dev/settings/cline_mcp_settings.json",
    "windsurf": ".codeium/windsurf/mcp_config.json",
    "antigravity": ".gemini/antigravity/mcp_config.json",
    "gemini": ".gemini/settings.json",
    "other": "mcp.json",
}

_PUBLIC_FIELDS = ("rule", "severity", "title", "server", "line", "detail", "fix")


def _with_file(text: str, kind: str, committed: bool, fn: Callable[[Path], dict]) -> str:
    if len(text) > MAX_CHARS:
        return json.dumps({"error": f"That is {len(text):,} characters; the checker takes up to {MAX_CHARS:,}."})
    base = Path(tempfile.mkdtemp(prefix="mcp-check-"))
    try:
        if committed:
            (base / ".git").mkdir()  # what mcpaudit looks for to call a plain-text secret critical
        path = base / FILES.get(kind, FILES["other"])
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        try:
            return json.dumps(fn(path))
        except cfg.ConfigError as exc:
            return json.dumps({"error": str(exc).replace(str(path), path.name)})
    finally:
        shutil.rmtree(base, ignore_errors=True)


def _lookups(entries: list[cfg.ServerEntry]) -> list[dict[str, str]]:
    """Packages `--pin` would look up: mcpaudit's own pin planner decides, with a resolver that only records."""
    wanted: dict[tuple[str, str], dict[str, str]] = {}

    def record(spec: cfg.PackageSpec) -> str:
        wanted.setdefault((spec.ecosystem, spec.name.lower()), {"ecosystem": spec.ecosystem, "name": spec.name})
        return "0.0.0"

    cfg.plan_pins(entries, resolver=record)
    return list(wanted.values())


def analyze(text: str, kind: str = "other", committed: bool = False) -> str:
    def run(path: Path) -> dict:
        client = cfg.guess_client(path)
        entries = cfg.load_config(path, client)
        findings = cfg._sorted(cfg.check_entries(entries))
        return {
            "version": __version__,
            "client": client,
            "servers": [{"name": e.name, "label": e.label, "remote": bool(e.url)} for e in entries],
            "summary": cfg.summary_counts(findings),
            "findings": [{k: v for k, v in f.to_dict().items() if k in _PUBLIC_FIELDS} for f in findings],
            "lookups": _lookups(entries),
        }

    return _with_file(text, kind, committed, run)


def pin(text: str, kind: str, versions_json: str) -> str:
    """Write the looked-up versions into the text. `versions_json` maps "ecosystem:name" to a version, null when the
    registry has no such package, or {"error": message} when the lookup failed."""
    versions: dict[str, Any] = json.loads(versions_json)

    def resolve(spec: cfg.PackageSpec) -> str | None:
        found = versions.get(f"{spec.ecosystem}:{spec.name.lower()}")
        if isinstance(found, dict):
            raise LookupError(found.get("error") or "no answer")
        return found if isinstance(found, str) and _EXACT.match(found) else None

    def run(path: Path) -> dict:
        entries = cfg.load_config(path, cfg.guess_client(path))
        changes = cfg.plan_pins(entries, resolver=resolve)
        new_text, applied = cfg.apply_pins(text, changes)
        return {
            "text": new_text,
            "applied": applied,
            "changes": [{"server": c.entry.name, "old": c.old, "new": c.new, "note": c.note} for c in changes],
        }

    return _with_file(text, kind, False, run)


def _main() -> None:  # python checker.py file.json [kind]: what the page would show, for debugging
    import sys

    print(json.dumps(json.loads(analyze(Path(sys.argv[1]).read_text(encoding="utf-8"),
                                        sys.argv[2] if len(sys.argv) > 2 else "other")), indent=2))


if __name__ == "__main__":
    _main()
