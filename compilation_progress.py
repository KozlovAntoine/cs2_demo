"""How far a compilation job is, read from the messages it reports.

A compilation goes through up to two stages:
- the 1080p captures, one CS2 session per demo ("Réenregistrement · Démo 2/3 · …");
- the montage of each platform version, clip by clip, then the assembly ("TikTok · Clip 2/5 · …").
The captures weigh more than the montage when there are any: CS2 is the slow part. The remaining time of the stage
under way is estimated from its pace, once it has gone on long enough to tell.
"""

import re
import time

from compilation_video import VERSION_LABELS


CAPTURE_WEIGHT = 0.6
# Within one demo's capture: its analysis, then CS2 until its clips are moved into the library.
CAPTURE_STEPS = (("Analyse", 0.1), ("CS2 enregistre", 0.2))
ESTIMATE_AFTER = 0.08
DEMO = re.compile(r"Démo (\d+)/(\d+)")
CLIP = re.compile(r"Clip (\d+)/(\d+)")


# A sequence counts as recorded, then as encoded into its MP4: the encoding is the shorter part.
RECORDED_SHARE = 0.75


class CompilationProgress:
    def __init__(self, segments, captures=0, platforms=tuple(VERSION_LABELS.values())):
        self.segments, self.platforms = max(1, segments), list(platforms)
        self.capture_weight = CAPTURE_WEIGHT if captures else 0.0
        self.started = time.monotonic()
        self.stage, self.stage_started, self.stage_value = None, self.started, 0.0
        self.value, self.title, self.step = 0.0, "Préparation", ""
        self.demo, self.demos = 1, 1
        self.cs2 = None

    def capturing(self, capture):
        """Follows the sequences of the CS2 session that starts (capture_progress.CaptureProgress)."""
        self.cs2 = capture

    def cs2_progress(self):
        """While CS2 records a demo: the share of its capture done, and what it is doing."""
        state = self.cs2.snapshot()
        total = self.cs2.total
        recorded, encoded = state["captured"] or 0, state["generated"]
        share = (RECORDED_SHARE * recorded + (1 - RECORDED_SHARE) * encoded) / total
        if state["state"] == "starting":
            text = "CS2 se lance…"
        elif recorded < total and state["state"] != "generating":
            text = f"CS2 enregistre · séquence {min(total, recorded + 1)}/{total}"
        else:
            text = f"Encodage des vidéos · {encoded}/{total}"
        return share, text

    def enter(self, stage):
        if stage != self.stage:
            self.stage, self.stage_started, self.stage_value = stage, time.monotonic(), 0.0

    def capture(self, message):
        self.enter("capture")
        fraction = None
        if demo := DEMO.search(message):
            self.demo, self.demos, fraction = int(demo[1]), int(demo[2]), 0.0
            self.step = message[demo.end():].strip(" ·") or message
        else:
            fraction = next((value for start, value in CAPTURE_STEPS if message.startswith(start)), None)
            self.step = message
        if not message.startswith("CS2 enregistre"):
            # Any other message: that CS2 session is over.
            self.cs2 = None
        if fraction is not None:
            self.stage_value = max(self.stage_value, (self.demo - 1 + fraction) / self.demos)
        self.title = f"Réenregistrement 1080p dans CS2 · démo {self.demo}/{self.demos}"
        self.value = self.capture_weight * self.stage_value

    def montage(self, phase, message):
        self.enter("montage")
        platform, per_version = self.platforms.index(phase), self.segments + 1
        if clip := CLIP.search(message):
            done = platform * per_version + int(clip[1]) - 1
            details = [part for part in message[clip.end():].split(" · ") if part.strip()]
            self.step = " · ".join([f"Clip {clip[1]}/{clip[2]}", *details])
        elif message.startswith("Assemblage"):
            done, self.step = platform * per_version + self.segments, "Assemblage des clips"
        else:
            done, self.step = (platform + 1) * per_version, message
        self.stage_value = max(self.stage_value, done / (len(self.platforms) * per_version))
        self.title = f"Montage {phase} · version {platform + 1}/{len(self.platforms)}"
        self.value = self.capture_weight + (1 - self.capture_weight) * self.stage_value

    def update(self, phase, message):
        """Follows one reported message and returns the progress. Other messages leave it where it is."""
        if phase == "Réenregistrement" and self.capture_weight:
            self.capture(message)
        elif phase in self.platforms:
            self.montage(phase, message)
        elif phase == "Compilation terminée":
            self.value, self.title, self.step = 1.0, "Compilation terminée", message
        return self.snapshot()

    def snapshot(self):
        now = time.monotonic()
        if self.cs2 is not None and self.stage == "capture":
            try:
                share, self.step = self.cs2_progress()
            except OSError:
                share = 0.0
            start = CAPTURE_STEPS[-1][1]
            self.stage_value = max(self.stage_value, (self.demo - 1 + start + (1 - start) * share) / self.demos)
            self.value = self.capture_weight * self.stage_value
        remaining = None
        if self.stage and self.stage_value >= ESTIMATE_AFTER and self.value < 1:
            remaining = round((now - self.stage_started) / self.stage_value * (1 - self.stage_value))
        stages = 2 if self.capture_weight else 1
        number = 2 if self.stage == "montage" and self.capture_weight else 1
        return {"value": round(self.value, 3), "title": self.title, "step": self.step,
                "stage": f"Étape {number}/{stages}", "lastStage": number == stages,
                "elapsed": round(now - self.started), "remaining": remaining}
