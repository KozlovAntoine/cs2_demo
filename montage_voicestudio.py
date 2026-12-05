"""The voice of a montage, read on this computer by VoiceStudio (free, nothing leaves the PC).

The voice is "E6c": VoiceStudio's OmniVoice engine clones REFERENCE, a recording of the designed voice "Essai - 6",
and reads with SETTINGS. When VoiceStudio is closed, its command line starts it in the background, with no window.

OmniVoice's weights are CC BY-NC: fine for videos that earn nothing, to be replaced before they do.
"""
import json
import subprocess
import urllib.error
import urllib.request
import uuid
import winreg
from pathlib import Path

ROOT = Path(__file__).resolve().parent
API = "http://127.0.0.1:3900"
REFERENCE = ROOT / ".local" / "voice" / "reference" / "essai-6-modele.wav"
REFERENCE_TEXT = ("FalleN smokes Jungle and Stairs from T spawn. Same spot, same aim, two smokes. Run to this wall, and slide into "
                  "the corner. Aim at this roof edge. For Jungle, press W as you jump throw. For Stairs, jump throw without W. "
                  "Both in the air six seconds into the round. Which pro should I do next?")
# Chosen by ear on 2026-12-05: the seed sets the delivery, speed and pauses a calm pace.
SETTINGS = {"engine": "omnivoice", "language": "English", "seed": 303, "speed": 0.94, "paragraph_gap_ms": 350}
START_SECONDS, SPEAK_SECONDS = 300, 900


def cli():
    """voicestudio.exe, where the installer put the app."""
    folders = [Path("E:/VoiceStudio")]
    for key in (r"Software\Microsoft\Windows\CurrentVersion\Uninstall", r"Software\Wow6432Node\Microsoft\Windows\CurrentVersion\Uninstall"):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as root:
                for index in range(winreg.QueryInfoKey(root)[0]):
                    with winreg.OpenKey(root, winreg.EnumKey(root, index)) as app:
                        try:
                            if "VoiceStudio" in winreg.QueryValueEx(app, "DisplayName")[0]:
                                folders.insert(0, Path(winreg.QueryValueEx(app, "InstallLocation")[0]))
                        except OSError:
                            pass
        except OSError:
            pass
    for folder in folders:
        if (exe := folder / "resources" / "cli" / "voicestudio.exe").is_file():
            return exe
    raise ValueError("VoiceStudio n’est pas installé. Installe-le depuis github.com/debpalash/VoiceStudio.")


def running():
    try:
        with urllib.request.urlopen(API + "/profiles", timeout=3):
            return True
    except (urllib.error.URLError, OSError):
        return False


def start(report):
    """Starts VoiceStudio in the background: any command of its command line does, when the app is closed."""
    if running():
        return
    report("Voix", "Démarrage de VoiceStudio en arrière-plan (environ une minute)…")
    try:
        subprocess.run([str(cli()), "--json", "status"], capture_output=True, timeout=60, creationflags=0x08000000)
        subprocess.run([str(cli()), "--json", "--timeout", str(START_SECONDS), "voices", "list"], capture_output=True,
                       timeout=START_SECONDS + 30, creationflags=0x08000000)
    except subprocess.TimeoutExpired:
        pass
    if not running():
        raise ValueError("VoiceStudio n’a pas démarré. Ouvre l’application une fois, puis réessaie.")


def speak(text, target, report=lambda phase, message: None):
    """Writes the voice reading text to target (a .wav)."""
    if not REFERENCE.is_file():
        raise ValueError(f"Le modèle de la voix manque : {REFERENCE}")
    start(report)
    report("Voix", "VoiceStudio lit le texte…")
    boundary = uuid.uuid4().hex
    fields = {"text": text, "ref_text": REFERENCE_TEXT, **SETTINGS}
    body = b"".join(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode()
                    for name, value in fields.items())
    body += (f'--{boundary}\r\nContent-Disposition: form-data; name="ref_audio"; filename="{REFERENCE.name}"\r\n'
             f"Content-Type: audio/wav\r\n\r\n").encode() + REFERENCE.read_bytes() + f"\r\n--{boundary}--\r\n".encode()
    request = urllib.request.Request(API + "/generate", body, {"Content-Type": f"multipart/form-data; boundary={boundary}"})
    try:
        with urllib.request.urlopen(request, timeout=SPEAK_SECONDS) as response:
            target.write_bytes(response.read())
    except urllib.error.HTTPError as error:
        try:
            detail = json.loads(error.read()).get("detail")
        except ValueError:
            detail = ""
        raise ValueError(f"VoiceStudio : erreur {error.code}. {detail or ''}".strip()) from None
    except (urllib.error.URLError, OSError):
        raise ValueError("VoiceStudio ne répond pas. Ouvre l’application pour voir ce qui bloque.") from None
