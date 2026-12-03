"""CS2 only records on one Steam account, with that account's video settings and crosshair.

CS Demo Manager starts CS2 on its own config folder, filled from the recording account before each capture. CS2 would
still save that folder's settings to the connected account's Steam Cloud when it closes: HLAE blocks it.
"""

import json
import re
import shutil
import subprocess
import time
import winreg
from contextlib import contextmanager
from pathlib import Path

from job_control import check_job_cancelled, current_control


# https://steamcommunity.com/id/hyperloop2018/
ACCOUNT_NAME = "hyperloop2018"
ACCOUNT_ID = 886145141
STEAM_KEY = r"Software\Valve\Steam"
CAPTURE_CONFIG = Path.home() / ".csdm" / "cfg" / "cfg"
CSDM_SETTINGS = Path.home() / ".csdm" / "settings.json"
# CS Demo Manager gives this option to HLAE's launcher, where it does nothing: HLAE reads it in CS2's own options.
NO_CLOUD = "-afxDisableSteamStorage"
CONVARS = "cs2_user_convars_0_slot0.vcfg"
CROSSHAIR_LINE = re.compile(r'^\s*"(?:crosshair|cl_crosshair\w*)"\s.*\n', re.M)
CAPTURE_COMMANDS = (
    # The recording account's crosshair, whatever the player used.
    "cl_show_observer_crosshair 0",
    # CS2 swaps in a full-screen grenade crosshair (-1x / 1x / 1y marks) when a grenade is held for a while:
    # the clips keep the account's crosshair instead.
    "cl_grenadecrosshair_smoke 0",
    "cl_grenadecrosshair_flash 0",
    "cl_grenadecrosshair_fire 0",
    "cl_grenadecrosshair_explosive 0",
    "cl_grenadecrosshair_decoy 0",
    # Server announcements and chat from the match stay out of the clips (cl_chatfilters has no effect in CS2).
    "sv_cheats 1",
    "hidehud 128",
)

# True while a capture waits for the recording account: the app shows a popup.
notice = False


def steam_value(name, key=STEAM_KEY):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as handle:
            return winreg.QueryValueEx(handle, name)[0]
    except OSError:
        return None


def process_running(name):
    try:
        # tasklist writes in the console's code page: undecodable bytes must not hide the process.
        result = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {name}", "/NH"], capture_output=True, text=True,
                                errors="replace", timeout=10, creationflags=subprocess.CREATE_NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        return False
    return name in (result.stdout or "").lower()


def account_connected():
    return steam_value("ActiveUser", STEAM_KEY + r"\ActiveProcess") == ACCOUNT_ID and process_running("steam.exe")


def wait_until(condition, timeout):
    deadline = time.monotonic() + timeout
    while not condition():
        if time.monotonic() > deadline:
            return False
        time.sleep(1)
    return True


def require_account():
    """Returns once Steam is on the recording account. The app asks the user to choose it meanwhile: Steam shows its
    account list when it starts, so it can't be done for them."""
    global notice
    try:
        while not account_connected():
            if current_control() is None:
                raise ValueError(f"Connecte Steam au compte {ACCOUNT_NAME} avant d’enregistrer.")
            notice = True
            check_job_cancelled()
            time.sleep(1)
    finally:
        notice = False


def disable_cloud():
    """Adds NO_CLOUD to the CS2 launch options of CS Demo Manager, keeping the rest of its settings as they are."""
    text = CSDM_SETTINGS.read_text(encoding="utf-8")
    options = json.loads(text)["playback"].get("launchParameters") or ""
    if NO_CLOUD in options.split():
        return
    updated = text.replace(f'"launchParameters": {json.dumps(options, ensure_ascii=False)}',
                           f'"launchParameters": {json.dumps(f"{options} {NO_CLOUD}".strip(), ensure_ascii=False)}')
    if NO_CLOUD not in (json.loads(updated)["playback"].get("launchParameters") or "").split():
        raise ValueError("Impossible de protéger les réglages Steam Cloud : réglages de CS Demo Manager inattendus.")
    CSDM_SETTINGS.write_text(updated, encoding="utf-8", newline="")


def copy_settings():
    """Gives CS Demo Manager's CS2 the recording account's video settings and crosshair."""
    account = Path(steam_value("SteamPath") or "") / "userdata" / str(ACCOUNT_ID) / "730" / "local" / "cfg"
    if not (account / "cs2_video.txt").is_file() or not (account / CONVARS).is_file():
        raise ValueError(f"Réglages CS2 du compte {ACCOUNT_NAME} introuvables : lance CS2 une fois sur ce compte.")
    CAPTURE_CONFIG.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(account / "cs2_video.txt", CAPTURE_CONFIG / "cs2_video.txt")
    convars = (account / CONVARS).read_text(encoding="utf-8")
    crosshair = "".join(CROSSHAIR_LINE.findall(convars))
    for name in (CONVARS, f"{CONVARS}_lastclouded"):
        file = CAPTURE_CONFIG / name
        current = CROSSHAIR_LINE.sub("", file.read_text(encoding="utf-8") if file.is_file() else convars)
        file.write_text(re.sub(r'("convars"\s*\{[^\n]*\n)', lambda start: start[1] + crosshair, current, count=1),
                        encoding="utf-8", newline="\r\n")


@contextmanager
def recording_settings():
    disable_cloud()
    copy_settings()
    try:
        yield
    finally:
        # CS2 writes its config while it closes: the next capture's copy must come after.
        wait_until(lambda: not process_running("cs2.exe"), 90)
        time.sleep(2)
