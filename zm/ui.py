from __future__ import annotations

from . import constants

import re
import time

from . import core
from .constants import C


# HEART = "<3"  # ASCII fallback for older terminals

UI_WIDTH = 58
_ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


def ui_box(lines, title=""):
    """Print `lines` in a rounded box. ANSI colours don't count toward width."""
    plain = [_ANSI_RE.sub("", ln) for ln in lines]
    width = max([UI_WIDTH - 4, len(title) + 2] + [len(ln) for ln in plain])
    head = f"─ {title} " if title else ""
    print(f"  {C.CYAN}╭{head}{'─' * (width + 2 - len(head))}╮{C.RESET}")
    for raw, ln in zip(lines, plain):
        print(f"  {C.CYAN}│{C.RESET} {raw}{' ' * (width - len(ln))} {C.CYAN}│{C.RESET}")
    print(f"  {C.CYAN}╰{'─' * (width + 2)}╯{C.RESET}")


def usage_bar(percent, width=20):
    """A coloured meter: green below 70%, yellow below 90%, then red."""
    percent = max(0.0, min(100.0, float(percent)))
    filled = round(width * percent / 100)
    colour = C.GREEN if percent < 70 else C.YELLOW if percent < 90 else C.RED
    return f"{colour}{'█' * filled}{C.DIM}{'░' * (width - filled)}{C.RESET} {percent:5.1f}%"


def show_splash():
    """Startup banner."""
    print()
    for row in (" ____", "|_  / ___ _ ___ _____ _ _", " / / / -_) '_\\ V / -_) '_|",
                "/___|\\___|_|  \\_/\\___|_|   M A N A G E R"):
        print(f"  {C.CYAN}{C.BOLD}{row}{C.RESET}")
    print()
    ui_box(["Debian and Ubuntu Server setup & management",
            f"Version v{constants.SCRIPT_VERSION}  ·  by ZFRFRK",
            "github.com/ZFRFRK/Zervermanager",
            f"{C.DIM}ZFRFRK {core.HEART} Ouzuka Mai{C.RESET}"])
    print()
    time.sleep(0.8)


def show_mai_easter_egg():
    """Hidden tribute screen — triggered by typing 0831 at the main menu."""
    import datetime
    DIVIDER = "─" * 48
    BORDER = "✦ ══════════════════════════════ ✦"
    couple_line = f"ZFRFRK {core.HEART} Ouzuka Mai"

    print()
    print(f"{C.CYAN}{BORDER.center(52)}{C.RESET}")
    print(f"{C.BOLD}  ", end="")
    for char in "Oozuka Mai":
        print(char, end="", flush=True)
        time.sleep(0.07)
    print("  王塚真唯" + C.RESET)
    print(f"  {C.DIM}Super School Darling{C.RESET}")
    print(f"  {C.DIM}August 31{C.RESET}")
    print(f"{C.CYAN}  {DIVIDER}{C.RESET}")
    
    quote = "\"Somehow, it seems like I've fallen in love with you.\""
    print(f"{C.DIM}{quote.center(52)}{C.RESET}")
    print(f"{C.CYAN}  {DIVIDER}{C.RESET}")
    print(f"{core.MAI_PERSONAL_MESSAGE.center(52)}")
    print(f"{C.CYAN}  {DIVIDER}{C.RESET}")
    
    today = datetime.date.today()
    if today.month == 8 and today.day == 31:
        print("✦ Happy Birthday, Mai ✦".center(52))
        
    print(f"{C.DIM}{couple_line.center(52)}{C.RESET}")
    print(f"{C.CYAN}{BORDER.center(52)}{C.RESET}")
    print()

    # OPTION A — Fixed duration: show for N seconds then return to main menu
    time.sleep(4)
    # OPTION B — Wait for keypress
    # input("  Press Enter to continue...")
    # OPTION C — No delay (useful for testing)
    # pass


#  Reload tracker

_pending = set()
