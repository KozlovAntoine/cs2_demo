"""The voice of a montage: the moment each word is said, found on this computer by faster-whisper.

Setup, once: python -m pip install --target .local/speech faster-whisper. Its model (140 MB) is downloaded into
.local/speech-models the first time. Without a recording, the Windows English voice reads the script meanwhile.

The recognition runs in its own process (python montage_voice.py FILE): its numpy is not the app's.
"""
import array
import json
import math
import os
import sys
import tempfile
import wave
from difflib import SequenceMatcher
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parent
SPEECH, MODELS = ROOT / ".local" / "speech", ROOT / ".local" / "speech-models"
MODEL = "base.en"
RATE = 48000
# An even voice, loud enough over the game: no rumble, the quiet words raised.
CLEAN = ("highpass=f=70,acompressor=threshold=-24dB:ratio=3:attack=4:release=120:makeup=2,"
         "loudnorm=I=-15:TP=-1.5:LRA=7,aresample=48000,"
         # A long blank makes the recognition lose the end of the recording.
         "silenceremove=stop_periods=-1:stop_duration=0.9:stop_silence=0.6:stop_threshold=-45dB")
SILENCE_LEVEL, SILENCE_SECONDS = -38, 0.09
# A shot whose words were mostly not heard is not in the recording.
HEARD_SHARE = 0.55


def transcribe(file):
    """[[word, start, end], …] as heard in the file. The script is not given as a hint: the model would skip what it
    already knows."""
    sys.path.insert(0, str(SPEECH))
    from faster_whisper import WhisperModel

    model = WhisperModel(MODEL, device="cpu", compute_type="int8", download_root=str(MODELS))
    segments, _ = model.transcribe(file, word_timestamps=True, language="en", temperature=0.0,
                                     condition_on_previous_text=False)
    return [[word.word.strip(), float(word.start), float(word.end)] for segment in segments for word in segment.words]


def heard_words(file):
    from utility_video import run

    if not (SPEECH / "faster_whisper").is_dir():
        raise ValueError("La synchro de la voix n’est pas installée. Lance « python -m pip install --target .local/speech "
                         "faster-whisper » dans le dossier du site.")
    python = Path(sys.executable)
    if python.name.lower() == "pythonw.exe":
        python = python.with_name("python.exe")
    result = run([python, "-I", __file__, file], capture_output=True, encoding="utf-8", errors="replace",
                 env={**os.environ, "PYTHONIOENCODING": "utf-8"}, creationflags=0x08000000 if os.name == "nt" else 0)
    return json.loads(result.stdout.splitlines()[-1])


def clean_audio(source, target):
    from compilation_video import ffmpeg_tools
    from utility_video import run

    run([ffmpeg_tools()[0], "-v", "error", "-y", "-i", source, "-af", CLEAN, "-ac", "1", "-ar", str(RATE), target],
        capture_output=True)


def silences(file):
    """(start, end) of each pause, and the duration of the file."""
    with wave.open(str(file)) as sound:
        rate, data = sound.getframerate(), array.array("h", sound.readframes(sound.getnframes()))
    step = rate // 100
    limit = 32768 * 10 ** (SILENCE_LEVEL / 20)
    quiet = [math.sqrt(sum(value * value for value in data[k:k + step]) / step) < limit for k in range(0, len(data) - step, step)]
    found, start = [], None
    for index, value in enumerate([*quiet, False]):
        if value and start is None:
            start = index
        elif not value and start is not None:
            if (index - start) / 100 >= SILENCE_SECONDS:
                found.append((start / 100, index / 100))
            start = None
    return found, len(data) / rate


def letters(text):
    return "".join(character for character in text.lower() if character.isalnum())


def align(wanted, heard, pauses, duration):
    """The moment of each word of the script, and the share of its letters that were heard. The letters are compared,
    so that "Fall in" is FalleN."""
    sound, times = "", []
    for word, start, end in heard:
        clean = letters(word)
        for index in range(len(clean)):
            times.append((start + (end - start) * index / len(clean), start + (end - start) * (index + 1) / len(clean)))
        sound += clean
    text, owner = "", []
    for index, word in enumerate(wanted):
        clean = letters(word)
        text += clean
        owner += [index] * len(clean)
    spans, counts = [None] * len(wanted), [0] * len(wanted)
    for block in SequenceMatcher(None, text, sound, autojunk=False).get_matching_blocks():
        for offset in range(block.size):
            index, (start, end) = owner[block.a + offset], times[block.b + offset]
            spans[index] = [min(spans[index][0], start), max(spans[index][1], end)] if spans[index] else [start, end]
            counts[index] += 1
    shares = [count / max(1, len(letters(word))) for word, count in zip(wanted, counts)]
    known = [index for index, span in enumerate(spans) if span]
    if not known:
        return None, shares
    # A word that was not understood lies between its neighbours.
    for index in range(len(spans)):
        if spans[index] is None:
            left = max((k for k in known if k < index), default=None)
            right = min((k for k in known if k > index), default=None)
            start = spans[left][1] if left is not None else max(0.0, spans[right][0] - 0.3 * (right - index))
            end = spans[right][0] if right is not None else min(duration, start + 0.3)
            spans[index] = [start, max(start + 0.05, start + (end - start) / ((right or index + 1) - index))]
    # The pauses say exactly where a phrase stops and where the next one starts, more likely after a punctuation mark.
    stops = [0.0, *(0.25 if word[-1] in ",.;:!?…" else 0.0 for word in wanted)]
    for start, end in pauses:
        middle = (start + end) / 2
        border = min(range(len(spans) + 1), key=lambda k: abs(middle - (
            spans[0][0] if k == 0 else spans[-1][1] if k == len(spans) else (spans[k - 1][1] + spans[k][0]) / 2)) - stops[k])
        # The model often lets a word last into the silence, on both sides, or ends the last word of a phrase too early.
        if border < len(spans) and spans[border][0] - 0.4 < end < spans[border][1] - 0.05:
            spans[border][0] = end
        if border > 0 and spans[border - 1][0] + 0.05 < start < spans[border - 1][1] + 1:
            spans[border - 1][1] = start
    for index, span in enumerate(spans):
        if index:
            span[0] = max(span[0], spans[index - 1][0] + 0.02)
        span[1] = max(span[1], span[0] + 0.04)
        if index + 1 < len(spans):
            span[1] = min(span[1], max(span[0] + 0.04, spans[index + 1][0]))
    return [[round(start, 3), round(end, 3)] for start, end in spans], shares


def import_voice(folder, project, source, *, shots=None, kind="voix", report=lambda phase, message: None):
    """Reads a recording of the script (or of some shots): each shot gets its words' moments. Returns the project and
    the shots that were not heard."""
    from montage_project import parse_text

    chosen = [shot for shot in project["shots"] if parse_text(shot["text"]) and (not shots or shot["id"] in shots)]
    if not chosen:
        raise ValueError("Écris d’abord le texte du montage.")
    report("Voix", "Nettoyage du son…")
    (folder / "voice").mkdir(parents=True, exist_ok=True)
    track = folder / "voice" / f"{kind}-{uuid4().hex[:8]}.wav"
    clean_audio(source, track)
    words = [[word["text"] for word in parse_text(shot["text"])] for shot in chosen]
    flat = [word for group in words for word in group]
    report("Voix", "Recherche de chaque mot…")
    heard = heard_words(track)
    spans, shares = align(flat, heard, *silences(track))
    missing, at = [], 0
    for shot, group in zip(chosen, words):
        share = sum(shares[at:at + len(group)]) / len(group)
        if spans and share >= HEARD_SHARE:
            shot["voice"] = {"track": track.name, "said": group, "words": spans[at:at + len(group)]}
        else:
            missing.append(shot["id"])
        at += len(group)
    if len(missing) == len(chosen):
        track.unlink(missing_ok=True)
        raise ValueError("Cet enregistrement ne dit pas le texte du montage. Vérifie que c’est le bon fichier.")
    return project, missing


GUIDE = """Add-Type -AssemblyName System.Speech
$voice = New-Object System.Speech.Synthesis.SpeechSynthesizer
$english = $voice.GetInstalledVoices() | Where-Object { $_.Enabled -and $_.VoiceInfo.Culture.Name -like 'en-*' } | Select-Object -First 1
if ($english) { $voice.SelectVoice($english.VoiceInfo.Name) }
$voice.SetOutputToWaveFile($args[1])
$voice.Speak([System.IO.File]::ReadAllText($args[0]))
$voice.Dispose()
"""


def guide_voice(folder, project, *, shots=None, report=lambda phase, message: None):
    """The Windows English voice reads the script, until the real recording is there."""
    from montage_project import plain
    from utility_video import run

    chosen = [shot for shot in project["shots"] if plain(shot["text"]) and (not shots or shot["id"] in shots)]
    with tempfile.TemporaryDirectory(prefix="montage-voice-") as directory:
        text, sound, code = (Path(directory) / name for name in ("script.txt", "guide.wav", "speak.ps1"))
        text.write_text("\n\n".join(plain(shot["text"]) for shot in chosen), encoding="utf-8")
        code.write_text(GUIDE, encoding="utf-8")
        report("Voix", "Lecture du texte par la voix de Windows…")
        run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", code, text, sound], capture_output=True,
            creationflags=0x08000000 if os.name == "nt" else 0)
        return import_voice(folder, project, sound, shots=shots, kind="guide", report=report)


if __name__ == "__main__":
    print(json.dumps(transcribe(sys.argv[1])))
