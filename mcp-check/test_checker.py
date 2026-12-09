"""The page runs mcpaudit's own config checker; these tests pin down what it shows. Run: python -m pytest mcp-check"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import checker  # noqa: E402
from mcpaudit import config as cfg  # noqa: E402

VENDOR = json.loads((HERE / "vendor.json").read_text(encoding="utf-8"))
VECTORS = json.loads((HERE / "config_vectors.json").read_text(encoding="utf-8"))
EXAMPLES = json.loads((HERE / "examples.json").read_text(encoding="utf-8"))
TOKENS = {k: "".join(v) for k, v in {**VECTORS["tokens"], **EXAMPLES["tokens"]}.items()}


def _fill(text: str) -> str:
    for k, v in TOKENS.items():
        text = text.replace("{{" + k + "}}", v)
    return text


def _rules(result: dict) -> list[str]:
    assert "error" not in result, result
    return sorted({f["rule"] for f in result["findings"]})


@pytest.mark.parametrize("name", sorted(VENDOR["sha256"]))
def test_vendored_files_are_unmodified(name: str) -> None:
    """Edits belong in mcpaudit; refresh the copy with sync_mcpaudit.py."""
    assert hashlib.sha256((HERE / name).read_bytes()).hexdigest() == VENDOR["sha256"][name]


@pytest.mark.parametrize("case", VECTORS["cases"], ids=[c["name"] for c in VECTORS["cases"]])
def test_shared_vectors_through_the_page_glue(case: dict) -> None:
    raw = case["text"] if "text" in case else json.dumps(case["config"], indent=2)
    assert _rules(json.loads(checker.analyze(_fill(raw)))) == case["expect"]


@pytest.mark.parametrize("ex", EXAMPLES["examples"], ids=[e["id"] for e in EXAMPLES["examples"]])
def test_examples_show_what_the_page_says(ex: dict) -> None:
    result = json.loads(checker.analyze(_fill(ex["text"]), ex["kind"]))
    assert _rules(result) == ex["expect"]
    assert all(f["line"] for f in result["findings"]), "every finding should point at a line"
    assert ex["kind"] in checker.FILES


def test_secrets_never_reach_the_page() -> None:
    for ex in EXAMPLES["examples"]:
        out = checker.analyze(_fill(ex["text"]), ex["kind"])
        for token in TOKENS.values():
            assert token not in out and token[8:24] not in out
    out = checker.analyze(_fill(next(e for e in EXAMPLES["examples"] if e["id"] == "autoapprove")["text"]), "cline")
    assert "Tr0ub4dor-and-3" not in out


def test_no_file_paths_leave_the_checker() -> None:
    out = json.loads(checker.analyze(_fill(EXAMPLES["examples"][0]["text"]), "claude-desktop"))
    assert all("file" not in f and "client" not in f for f in out["findings"])
    assert "mcp-check-" not in json.dumps(out)


def test_committed_file_makes_a_secret_critical() -> None:
    text = _fill(EXAMPLES["examples"][0]["text"])
    plain = json.loads(checker.analyze(text, "claude-desktop"))
    committed = json.loads(checker.analyze(text, "claude-desktop", committed=True))
    sev = {f["rule"]: f["severity"] for f in plain["findings"]}
    sev_c = {f["rule"]: f["severity"] for f in committed["findings"]}
    assert sev["MCP102"] == "high" and sev_c["MCP102"] == "critical"


def test_page_options_match_the_checker() -> None:
    html = (HERE / "index.html").read_text(encoding="utf-8")
    select = re.search(r'<select id="kind".*?</select>', html, re.S)
    assert select is not None
    assert re.findall(r'<option value="([^"]+)"', select.group(0)) == list(checker.FILES)


@pytest.mark.parametrize("kind", [k for k in checker.FILES if k != "other"])
def test_each_file_kind_is_recognised_as_its_client(kind: str) -> None:
    client = json.loads(checker.analyze('{"mcpServers": {}}', kind))["client"]
    assert client != "MCP config" and client == cfg.guess_client(Path("/x") / checker.FILES[kind])


def test_errors_are_messages_not_exceptions() -> None:
    assert "not valid JSON" in json.loads(checker.analyze('{"mcpServers": {', "cursor"))["error"]
    assert "characters" in json.loads(checker.analyze(" " * (checker.MAX_CHARS + 1)))["error"]
    assert json.loads(checker.analyze("{}"))["servers"] == []


def test_lookups_follow_mcpaudit_pin_rules() -> None:
    text = json.dumps({"mcpServers": {
        "a": {"command": "npx", "args": ["-y", "@playwright/mcp@latest"]},
        "b": {"command": "uvx", "args": ["--from", "mcp-server-fetch", "mcp-server-fetch"]},
        "c": {"command": "npx", "args": ["some-pkg@^1.2.0"]},          # a range: left to the user
        "d": {"command": "docker", "args": ["run", "-i", "mcp/time"]},  # images are not looked up
        "e": {"command": "npx", "args": ["@playwright/mcp"]},           # same package as a: asked once
    }})
    lookups = json.loads(checker.analyze(text))["lookups"]
    assert lookups == [{"ecosystem": "npm", "name": "@playwright/mcp"}, {"ecosystem": "pypi", "name": "mcp-server-fetch"}]


def test_pin_keeps_comments_and_reports_skips() -> None:
    text = _fill(next(e for e in EXAMPLES["examples"] if e["id"] == "vscode")["text"]).replace(
        '"mcp/postgres"', '"mcp/postgres"\n      ]\n    },\n    "pw": {\n      "command": "npx",\n      "args": [\n'
                          '        "@playwright/mcp@latest"')
    versions = {"npm:@playwright/mcp": "0.0.86"}
    out = json.loads(checker.pin(text, "vscode", json.dumps(versions)))
    assert out["applied"] == 1 and '"@playwright/mcp@0.0.86"' in out["text"]
    assert "// .vscode/mcp.json" in out["text"]
    notes = {c["old"]: c["note"] for c in out["changes"]}
    assert "digest" in notes["mcp/postgres"]
    # pinning changes nothing but the package strings
    assert out["text"].replace("@0.0.86", "@latest") == text


def test_pin_uvx_from_uses_double_equals() -> None:
    text = json.dumps({"mcpServers": {"f": {"command": "uvx", "args": ["--from", "mcp-server-fetch", "mcp-server-fetch"]}}},
                      indent=2)
    out = json.loads(checker.pin(text, "other", json.dumps({"pypi:mcp-server-fetch": "2026.12.5"})))
    assert '"mcp-server-fetch==2026.12.5"' in out["text"] and out["applied"] == 1
    out = json.loads(checker.pin(text, "other", json.dumps({"pypi:mcp-server-fetch": None})))
    assert out["applied"] == 0 and "no package named" in out["changes"][0]["note"]


def test_pin_failed_or_odd_lookups_change_nothing() -> None:
    text = json.dumps({"mcpServers": {"a": {"command": "npx", "args": ["@playwright/mcp"]},
                                      "b": {"command": "uvx", "args": ["mcp-server-fetch"]}}}, indent=2)
    versions = {"npm:@playwright/mcp": {"error": "network down"}, "pypi:mcp-server-fetch": "1.0\"; rm -rf ~"}
    out = json.loads(checker.pin(text, "other", json.dumps(versions)))
    assert out["applied"] == 0 and out["text"] == text
    notes = sorted(c["note"] for c in out["changes"])
    assert notes == ["lookup failed: network down", "no package named mcp-server-fetch on PyPI"]


def test_no_network_from_the_page_glue(monkeypatch: pytest.MonkeyPatch) -> None:
    import urllib.request

    def refuse(*a, **k):
        raise AssertionError("the page must not make requests from Python")

    monkeypatch.setattr(urllib.request, "urlopen", refuse)
    checker.analyze(_fill(EXAMPLES["examples"][0]["text"]), "claude-desktop")
    checker.pin(_fill(EXAMPLES["examples"][0]["text"]), "claude-desktop", "{}")


if __name__ == "__main__":
    sys.exit(pytest.main([os.path.dirname(__file__), "-q"]))
