"""Refresh the vendored copy of mcpaudit's config checker from a local mcpaudit checkout.

    python mcp-check/sync_mcpaudit.py /path/to/mcpaudit

Copies mcpaudit/config.py, mcpaudit/findings.py, mcpaudit/__init__.py and the shared test cases
(tests/data/config_vectors.json) unmodified, and records the commit and file hashes in vendor.json.
The files must be committed in that checkout, so the recorded commit is the code that was copied. The bytes come
from git (HEAD:<path>), not the working tree, so line-ending conversion in a Windows checkout cannot change them.
Then run the tests:
    python -m pytest mcp-check
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys

FILES = {
    "mcpaudit/__init__.py": "mcpaudit/__init__.py",
    "mcpaudit/config.py": "mcpaudit/config.py",
    "mcpaudit/findings.py": "mcpaudit/findings.py",
    "config_vectors.json": "tests/data/config_vectors.json",
}
HERE = os.path.dirname(os.path.abspath(__file__))


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    src = os.path.abspath(sys.argv[1])
    git = ["git", "-C", src]
    dirty = subprocess.run([*git, "status", "--porcelain", "--", *FILES.values()], capture_output=True, text=True,
                           check=True).stdout.strip()
    if dirty:
        sys.exit(f"commit these first, so vendor.json names the code that was copied:\n{dirty}")
    commit = subprocess.run([*git, "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    hashes = {}
    for dest, rel in FILES.items():
        out = os.path.join(HERE, dest)
        os.makedirs(os.path.dirname(out), exist_ok=True)
        blob = subprocess.run([*git, "show", f"HEAD:{rel}"], capture_output=True, check=True).stdout
        with open(out, "wb") as f:
            f.write(blob)
        hashes[dest] = hashlib.sha256(blob).hexdigest()
    record = {"repository": "https://github.com/Pyhroff/mcpaudit", "commit": commit, "sha256": hashes}
    with open(os.path.join(HERE, "vendor.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(record, f, indent=2)
        f.write("\n")
    print(f"copied {len(FILES)} files from mcpaudit@{commit[:12]}")


if __name__ == "__main__":
    main()
