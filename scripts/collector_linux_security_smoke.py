from pathlib import Path
import os
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps" / "api"))

from opspilot_api.collector import read_token

with tempfile.TemporaryDirectory(prefix="opspilot-collector-security-") as directory:
    root = Path(directory)
    token = root / "credential"
    token.write_text("opspilot_ing_" + "x" * 32, encoding="utf-8")
    token.chmod(0o600)
    assert read_token(token).startswith("opspilot_ing_")

    token.chmod(0o640)
    try:
        read_token(token)
    except PermissionError:
        print("group-readable credential rejected")
    else:
        raise AssertionError("group-readable credential was accepted")

    token.chmod(0o600)
    link = root / "credential-link"
    link.symlink_to(token)
    try:
        read_token(link)
    except OSError:
        print("symlink credential rejected")
    else:
        raise AssertionError("symlink credential was accepted")

print(f"effective_uid={os.geteuid() if hasattr(os, 'geteuid') else 'n/a'}")
