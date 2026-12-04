"""CS2 only records on one Steam account, with that account's video settings and crosshair.

CS Demo Manager starts CS2 on its own config folder, filled from the recording account before each capture. CS2 would
still save that folder's settings to the connected account's Steam Cloud when it closes: HLAE blocks it.
"""

import ctypes
import json
import re
import shutil
import subprocess
import time
import winreg
from contextlib import contextmanager
from ctypes import wintypes
from datetime import datetime
from pathlib import Path

from job_control import check_job_cancelled, current_control


# https://steamcommunity.com/id/hyperloop2018/
ACCOUNT_NAME = "hyperloop2018"
ACCOUNT_ID = 886145141
STEAM_KEY = r"Software\Valve\Steam"
ACTIVE_PROCESS_KEY = STEAM_KEY + r"\ActiveProcess"
LOG_ON = re.compile(r"LogOnResponse\(\) : \[U:1:(\d+)\] 'OK'")
# SetSteamID comes when Steam starts, drops its account or is about to log on to one.
LOG_OFF = re.compile(r"LogOff\(\)|RecvMsgClientLoggedOff\(|SetSteamID\(")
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


def process_ids(name):
    try:
        # tasklist writes in the console's code page: undecodable bytes must not hide the process.
        result = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {name}", "/NH"], capture_output=True, text=True,
                                errors="replace", timeout=10, creationflags=subprocess.CREATE_NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        return []
    return [int(pid) for pid in re.findall(rf"^{re.escape(name)}\s+(\d+)", result.stdout or "", re.M | re.I)]


def process_running(name):
    return bool(process_ids(name))


def process_start(pid):
    """When the process started, in local time, or None if it is gone."""
    kernel = ctypes.WinDLL("kernel32")
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = kernel.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return None
    try:
        created, *others = (wintypes.FILETIME() for _ in range(4))
        if not kernel.GetProcessTimes(handle, created, *others):
            return None
    finally:
        kernel.CloseHandle(handle)
    # FILETIME counts 100 ns steps from 1601.
    return datetime.fromtimestamp(((created.dwHighDateTime << 32) + created.dwLowDateTime) / 1e7 - 11644473600)


def logged_account(since):
    """The account Steam's own log shows as logged on, from the lines written after that time."""
    try:
        log = Path(steam_value("SteamPath") or "", "logs", "connection_log.txt").read_text(encoding="utf-8",
                                                                                           errors="replace")
    except OSError:
        return None
    # The log's times have no fraction of a second.
    since = since.strftime("[%Y-%m-%d %H:%M:%S]")
    account = None
    for line in log.splitlines():
        if line[:len(since)] < since:
            continue
        if logged_on := LOG_ON.search(line):
            account = int(logged_on[1])
        elif LOG_OFF.search(line):
            account = None
    return account


def account_connected():
    running = process_ids("steam.exe")
    if not running:
        return False
    if steam_value("pid", ACTIVE_PROCESS_KEY) in running:
        return steam_value("ActiveUser", ACTIVE_PROCESS_KEY) == ACCOUNT_ID
    # Steam doesn't always update these values when it starts: they can be an earlier launch's.
    starts = [start for start in map(process_start, running) if start]
    return bool(starts) and logged_account(min(starts)) == ACCOUNT_ID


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
