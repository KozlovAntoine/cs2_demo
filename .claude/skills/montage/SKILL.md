---
name: montage
description: Create or change a montage of the site's Montage page (9:16 CS2 utility videos with voice-over, captions and effects). Use when the user asks for a montage or video, pastes a list that starts with "Montage : <id>, version N", or asks to film, voice or export one.
---

# Montages

The user sees every montage on the **Montages** page of the site (`/?view=montages`) and can edit it there. Never build a montage anywhere else. A change saved in its project shows in the open page within 2 seconds.

`python montage_tool.py -h` lists the commands. `montage_project.py` starts with the format of a project.

## Pasted comments

The user copies their comments from the page:

```text
Montage : fallen-mirage, version 3
1. [00:08.9] plan-4 / mini-carte : plus grande
```

1. Run `python montage_tool.py show fallen-mirage`. `plan-4` is the shot and `mini-carte` the name of its effect. `plan-4 / texte` is its caption.
2. Change the project with `edit()`.
3. Look at the result, then run `python montage_tool.py fixed fallen-mirage r1 r2…`. The user checks and validates each one in the page: never set "ok" yourself.

## New montage

1. Pick throws with `search`. The user wants rare lineups, not basic utility. Show the candidates and let them choose before editing:
   - a lineup lands where the thrower cannot see it: a throw straight at a spot in sight is not one, however far;
   - one side per video (T or CT), and only throws that land right on the spot;
   - give a link to each clip (`http://127.0.0.1:38473/exports/<export>/clips/<file>.mp4`), its spot and its keys, never names alone, and no view counts.
2. `new "Nom" --source <model>` starts from a model (`list` shows them). Models are free: keep what fits, and save a new kind of video with `--template`.
3. `throw` puts the throws in, with `--index` to replace the model's. Names and zones are replaced in the texts.
4. `film ID 0 pov follow place result --replace` opens CS2 without HUD but the crosshair. Steam must be on the recording account: the user picks it, never restart or switch Steam. FACEIT must be closed (`tasklist`).
5. Write the texts, one phrase per shot: `*` before a coloured word, `|` between two captions. Start with what the throw gives in the game, at a calm pace. English, no whoosh.
   - Name the spot the way players call the exact place the thrower stands, not its wider zone: "Elevator" rather than "CT Ramp", "car" rather than "A Car".
   - Read the frame (`frame`) before naming the aim: say exactly what the crosshair sits on ("the hole in this metal sheet", "the bottom of the white cable"), not a building nearby.
   - A smoke "smokes" a spot: "Doors smoked", never "Doors closed".
   - Every shot teaches something. Leave out a shot that only comments ("From far back, out of sight").
6. `voice ID` reads the script with a temporary Windows voice. The user makes the real one in the page with one button, "Générer la voix": VoiceStudio reads it on this PC (montage_voicestudio.py, started in the background when closed), or they drop an .mp3.
7. Hang the effects on words (`{"word": 3}`), so that a new recording moves them.
8. The follow banner of the compilations is an effect, `{"type": "banner", "y": 1550, "seconds": 3}`: it plays from `from`, over the next shots, without its sound; with `seconds` (2.6 to 5) it closes earlier. Add it only when the user asks. The user liked it for 3 s, around 3 s into the video, ending just before a cut, just under the aim loupe (y 1550), with no minimap under it.
9. Put the minimap on the right side of the frame.
10. `frame ID SECONDS picture.png` gives the 1080 × 1920 picture to read where an effect goes: x and y are its middle, except for a `box` (its top left corner).

## Freezes

Freeze the picture only while the viewer reads an exact mark: where to stand, what to line up with, where to aim. Everything else keeps moving until the next shot: the hook, the flight, the throw, the result and the end.

- A video that is shorter than its shot freezes on its last picture. Set `out` well after the need, because the real voice changes how long the shots last.
- When the video has nothing more to show, start it earlier, slow it down (`speed`) or use another take.
- For the throw itself, use the `follow` take: it starts in the player's view, then flies with the grenade. The `pov` take turns away right after the throw.
- A cut from the `pov` shot to the `follow` shot goes on at the same game moment: the pov `out` and the follow `in` are the same time before the launch (follow takes start 1 s before it, pov takes 4 s). Otherwise the game jumps back ("mini rollback").
- The place shot shows the player walking to his spot: do not start its take once he already stands there.
- The aim loupe shows the moment before the throw, while the aimed spot is in sight: never a moment where the view is already in a smoke.
- Once the real voice is in, check each shot again: the page marks the frozen part with ❄. `show` only warns above 2.5 s.

## Checking

- Open the page in the built-in browser with the `utilitaires-cs2-test` server, at `http://127.0.0.1:<its port>/montages/index.html?montage=ID` (not localhost). In the console, `seek(8.9)` shows a moment. A hidden pane stops the playback, not `seek`.
- The page reads the plan from the server: after a change to a Python file, restart the test server, and tell the user to click Quitter and relaunch the site, or the preview will differ from the export.
- `show` lists the alerts. Fix those of the level "warning" and "error".
- `export ID` takes 2 minutes. Export only when the user asks for the video or when it is the goal.
- You cannot hear the voice: tell the user to listen to it before publishing.
