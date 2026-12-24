from __future__ import annotations

import hashlib
import json
import os
import sys
from datetime import datetime

from . import core
from . import ui
from .constants import C


#  Terms and agreement
#  EDIT THE TEMPLATE BELOW. Replace every [BRACKETED] part.
#  Any change to the text asks every user to agree again.

TERMS_TEXT = """\
ZERVERMANAGER TERMS AND AGREEMENT
Last updated: [DATE]

1. Acceptance. By typing I AGREE you accept these terms.
2. Permitted use. Use this program only on servers you own or
   are authorised to administer. [ADD RESTRICTIONS]
3. Changes to your system. It runs as root and can install,
   change and delete software, sites, databases and settings.
4. Backups. You are responsible for keeping and testing your
   own backups.
5. No warranty. Provided "as is", without warranty of any kind.
6. Liability. [AUTHOR NAME] is not liable for data loss,
   downtime or damage, as far as the law allows.
7. Data. [DESCRIBE WHAT IS LOGGED OR COLLECTED]
8. Contact: [EMAIL OR WEBSITE]
"""

TERMS_FILE = "/etc/zervermanager/terms_accepted.json"


def _terms_record() -> dict:
    try:
        with open(TERMS_FILE) as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def terms_accepted() -> bool:
    return _terms_record().get("sha256") == hashlib.sha256(TERMS_TEXT.encode()).hexdigest()


def require_terms():
    """Return only if the current terms are agreed to; otherwise exit."""
    if terms_accepted():
        return
    print()
    ui.ui_box(TERMS_TEXT.rstrip().split("\n"), "Please read")
    print(f"\n  Type {C.BOLD}I AGREE{C.RESET} to continue. Anything else exits.")
    try:
        answer = input("  > ").strip()
    except (EOFError, KeyboardInterrupt):
        answer = ""
    if answer.upper() != "I AGREE":
        core.err("Terms not accepted. Session terminated.")
        sys.exit(1)
    if core.DRY_RUN:
        return
    try:
        os.makedirs(os.path.dirname(TERMS_FILE), mode=0o700, exist_ok=True)
        with open(TERMS_FILE, "w") as f:
            json.dump({"sha256": hashlib.sha256(TERMS_TEXT.encode()).hexdigest(),
                       "accepted_at": datetime.now().isoformat(timespec="seconds")}, f)
        core.ok("Agreement saved.")
    except OSError as e:
        core.warn(f"Could not save your agreement, so you'll be asked again: {e}")
