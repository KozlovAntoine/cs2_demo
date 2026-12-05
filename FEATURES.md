# CS2 Utilities — Website Features

## Overview

CS2 Utilities is a local, browser-based application for turning Counter-Strike 2 GOTV demos into grenade clips and exploring them on map radars. The interface is in French. The server, source files, generated videos, and library data remain on the user's Windows PC.

## Demo import and clip generation

- Select one or more `.dem` files or HLTV `.rar` archives through a file picker.
- When a single archive is selected, choose a specific demo inside it; batch imports process all demos in each selected archive.
- See which demos have already been imported.
- Generate clips for all utility types or restrict the export to smokes, flashbangs, Molotovs, or HE grenades.
- Optionally set a maximum number of clips per map.
- Automatically analyze demos, launch CS2 for capture, and close it after the last capture for each demo.
- Start clips in the thrower's point of view three seconds before the throw, follow the projectile, and continue for three seconds after activation. Clip boundaries may be shorter at the start or end of a demo. If activation is unavailable, the end is estimated from the available projectile data.
- Detect duplicate throws across current and previous exports using both launch and activation positions, and skip capturing those duplicates. Deleted clips remain registered for duplicate detection.
- Keep valid clips if a capture is incomplete, report missing sequences, and allow the demo to be imported again to capture missing throws.

## Export management

- Follow the current processing phase, latest message, and expandable log in the interface.
- Pause between demos, resume processing, or cancel the active job. Cancellation retains finalized clips and cleans up working files.
- Recover the current job's state and controls after refreshing the browser.
- Browse completed individual export galleries from the export screen.
- Save timestamped export and portrait-render logs under `exports/logs/`.
- Automatically clean temporary demo and capture files, including leftovers detected after an interrupted run.

## Video library

- Browse a unified library organized by map and open individual exported galleries.
- Pick the map from a menu that shows each map's collection emblem and clip count.
- See each clip in the list with a thumbnail taken just before the throw and its duration. Thumbnails are created when clips are exported, and a missing one is created the first time it is shown. `python clip_thumbnails.py` creates the missing thumbnails of every existing export.
- Play clips in the browser and inspect their player, round, utility type, callout, and available throw information.
- Filter clips by utility type, round, frequency, favorites, or unwatched status. Favorites and unwatched are mutually exclusive. Each utility type shows how many clips match the other filters.
- Mark clips as favorites; opening a clip marks it as watched. These states are saved locally.
- Suggest potential favorites on two levels per map: very probable (best 10 % of open clips) and possible (up to 35 %). A duplicate of a favorite is never suggested.
- Treat two throws as duplicates when both the launch and the activation fall within a 2 m cube. The **Doublons** filter groups the remaining duplicates, the clip details link to the other clip, and starring a duplicate of a favorite asks to replace that favorite.
- Tag **Pour compilation** the good lineups (favorite or very probable) that affected enemies: blinded at least 1 s, 5 HP of damage, or a kill helped by the utility; any good smoke lineup qualifies. The effect is saved at import and can be computed for older demos with `favorite_throw_context.py`.
- Use keyboard shortcuts: **F** toggles the selected clip's favorite state, **N** moves forward, and **B** moves backward through clip navigation.
- Delete a selected clip after confirmation. Its MP4 and thumbnail are removed and the library and radar update accordingly; its throw positions are retained for duplicate detection.
- On a wide screen, the list, the player and the radar each scroll on their own so the library fits in the window.
- Preserve the current map, clip, radar group, and filters in the URL. Browser Back and Forward restore navigation state; copied links work on the same PC.

## Compilations and enemy POV

- Capture the top N throws by score of a demo or archive, ranked across every demo of the archive.
- Optionally end each clip in enemies' points of view, never a teammate's: for a smoke, one enemy inside it or right next to it and looking at it; for a flash, up to two flashed enemies (at least 1 s, or any time when the flash helped kill them); for an HE or incendiary, up to two damaged enemies. Enemies killed with the utility's help come first, the camera follows them in the order they are hit and killed, and the clip is extended to show the kill. The grenade camera stays 1 s on the detonation, then the demo goes back to 1 s before it for each enemy's view in turn, so the detonation is seen from the thrower's side and from every enemy. The compilation badge names each enemy with the blindness, damage or kill.
- Capture new clips in 1080p or 720p.
- Capture only on the hyperloop2018 Steam account, with that account's CS2 video settings and crosshair, and without the match's chat and server announcements. When Steam is on another account, the capture waits and a popup asks to switch. Captures leave the settings of every Steam account, and their Steam Cloud copies, as they are.
- Before a compilation, optionally capture its clips again in 1080p with the enemy POV. The demo comes from the copy kept with the replay or from the original archive (recorded path, Downloads, Desktop or Documents); captures are kept in each export's `hq/` folder and reused. When a demo cannot be found, the compilation stops and lists the matches to import again with teams, score, date, event and an HLTV search link.
- Build a 1080 × 1920 compilation from the clips shown in the library, ordered by score or by the list: full game frame over a blurred background, with map, utility, callout, thrower, team, throw inputs, and a POV badge. The titles are animated as a HUD, drawn as ASS subtitles by FFmpeg: typed lines, a decoding callout, keys that light up while the thrower holds them, the click drawn as a mouse whose held button (left, right or both) lights up in orange with a ring at the press, read from the demo at export (once at the release for clips exported before), and a flash of the utility colour at the detonation.
- Render one version per platform (TikTok, Instagram Reels, YouTube Shorts) with titles laid out around each app's interface, a taller game frame without CS2's health bar, and a 0.65 s freeze zoomed twice on the crosshair just before each throw (before the jump on jump throws). On every platform, a 5 s follow banner comes 3 s into the video on the bottom of the game frame, across clip cuts: the account's flash (`docs/branding/flash-logo.svg`) spins in and pops in a white flash inside the banner, which holds the handle, a line and a **FOLLOW** button that gets clicked. The banner is drawn once into a transparent video, `docs/branding/follow-banner.mov` (drawn again with `python follow_banner.py`), laid over every version. A CS2 agent's "Follow me" (`docs/branding/follow-voice.wav`) plays at 22 % volume 0.4 s before the click.
- Manage compilations on a dedicated **Compilations** page: the current selection with its order, post text and generation progress, then every generated video with a poster, playback, date, clip count, duration and size. Store each video's YouTube and TikTok links, edit or copy its post text, show the file in Explorer, or delete it after confirmation. Each compilation is kept in its own folder under `exports/compilations/` with its video, post text and history entry; older loose videos are moved into folders automatically.
- Connect a YouTube channel and upload a compilation as a private Short from its history card; the Short's link is saved automatically. For TikTok and Instagram, **Publier ↗** copies the post text, opens the platform's upload page and shows the video in Explorer.
- Write the post for TikTok, Instagram Reels and YouTube Shorts alongside the compilation: an English title line, one line per clip with its map, callout, utility and player, and hashtags. The text follows the list until it is edited, can be copied, and is saved as a `.txt` next to the video.

## Guided montages

- Make a 9:16 video with a voice-over on the **Montages** page, in seven guided steps: throws, filming, text, voice, pictures, effects and export. It runs on this computer and is separate from Compilations.
- Start from an empty montage or a model. Three models come from published videos, and any montage can be saved as a new one. Replacing a throw changes its player, team, zone and keys in the texts, and marks the pictures to film again.
- Film library throws again in CS2, with no HUD but the crosshair: the player's view, the utility in flight, the stance from several sides and the landing. A new angle can be set by its side, distance and height.
- Time everything on the voice: one phrase is one shot, and effects hang on words. A recording (`.mp3`, or generated on this PC by VoiceStudio in one click, which replaces the previous voice) is aligned word by word with faster-whisper, for the whole script or one phrase. A word can be moved by hand.
- Edit on a timeline: reorder, cut, lengthen and delete shots. Set slow motion, zoom, a frame that follows the player and up to three stacked pictures.
- Place effects on the picture: minimap, dashed path with a badge, keys, tags that follow the player, crosshair ring with a magnifier, frames, zones, numbers and steps.
- Preview with the code that draws the export (`montages/stage.js`), see what each app hides, and get alerts for text that is too fast, effects out of the picture and missing pictures.
- Comment on an element at a moment, copy the open comments for Claude, then validate each fix. Changes made by Claude (`montage_tool.py`) show in the open page.
- Export each version with HyperFrames, with one post text per platform. Keep the views of published videos to compare the models.

## Utility combos

- Detect combos while analysing each demo: one player throwing at least two smokes in a row from the same spot, with any flash, Molotov or HE thrown there in between (at most 5 s between throws, the thrower staying within less than 2 m of the first throw's spot, height included, at each throw and in between, read from the demo). Every combo is captured, without a score threshold; each of its utilities is also a normal throw. **Combos only** captures nothing else.
- Record a combo in parts: the thrower's view from 3 s before the first throw to the last one, then fixed cameras that never follow the grenades. One camera faces the trajectories from the far side of the landings and sees every landing from 2 s before the first detonation to 2 s after the last; it is searched in the map geometry, read from CS2's own map files with 7-Zip and cached in `exports/.map-geometry/`, keeps whole smoke clouds and fires inside the 9:16 frame, looks nearly level (about 15°) and stays at most 7.6 m above the highest landing (`SHARED_VIEW_MAX_HEIGHT`). Without one, each utility gets its own 3/4 view from above, facing the thrower.
- Show combos in the library under their own **Combo** type, with their utilities and camera height under the video and one radar line from the spot to each landing.
- Build a compilation from an ordered list of items: whole clips, a clip's **POV** as an item of its own, a combo's **POV combo**, **camera angle** and **utilities** (each utility switchable). **Analyser** also adds a throw's **enemy POV** (from its 1080p capture, or found in the demo without CS2) as an item of its own; the throw's clip always stops before the enemy view, which is in the video only as that item, switched on. Any item can be switched off without leaving the list; switched-off items are neither captured in 1080p nor rendered. **Analyser** looks for the combos of the listed clips, importing their demos again for combos only when needed, then adds each clip's POV (off) and its combos.

## Round replays

- List every demo with recorded player positions, including earlier imports, with match score, map, date, rounds, and disk usage.
- Replay any round on the map radar: players with view direction and health, grenades in flight with trails, smokes and incendiaries for their recorded duration, flash and HE bursts, kill lines, bomb plant, defuse, and explosion.
- Navigate by round (colored by winner, with side-swap gaps), timeline with kill and bomb markers, playback speed, keyboard shortcuts, zoom and pan, and a kill feed that seeks to each kill.
- Import demos or archives in **Replay only** mode, without CS2 and without touching the clip library or utility index.
- Keep the analysed demo next to its replay, delete the stored demo or the whole replay to free space, and update older simplified replays from a stored demo.

## Radar and heatmap

- Show grenade activation points or launch points on the map radar.
- Group nearby throws into numbered markers. Selecting a marker filters the list and shows related launch and activation positions joined by dotted lines; clicking the radar background clears the selection.
- Progressively split marker clusters as the radar is zoomed in, while retaining the selected group's list.
- Switch between upper and lower radar levels on maps that support them.
- Zoom with the mouse wheel or the **−** and **+** controls, and pan by dragging when zoomed in.
- Display an activation heatmap with a density legend. The heatmap reflects active filters and weights throws by their recorded occurrence count when available.
- Continue browsing clips in the list when a compatible radar is unavailable.

## Throw frequency

- Count occurrences of a throw in processed demos, including duplicates skipped during capture. Reimporting a demo updates its count.
- Show the average number of occurrences per match in which the throw was observed, along with a frequency badge.
- Filter by **Rare** (average below 2), **Common** (2 through 10), or **Very frequent** (above 10). Existing clips gain frequency data when a subsequent analysis matches them.

## Callouts and lineup information

- Automatically label throws using the callout zone covering their activation point; throws outside defined zones show an undefined label.
- Create callout zones on a selected map and level by drawing polygons on the radar. Undo the last vertex, close or resume a shape, move vertices, rename zones, and delete them.
- Reorder overlapping zones to determine which callout takes priority. Zone changes are saved locally.
- Override the callout for an individual clip by selecting or entering a name, and restore automatic assignment when desired.
- Display detected throw inputs, including indicators for a half-power throw, when the optional demo parser is installed and data is available.
- Copy the detected CS2 position and view angles as console commands for practicing on the same map with `sv_cheats 1`. For a jump throw, the position uses the last detected grounded input when available.

## Portrait video and sharing

- Generate a 9:16 version of a selected clip with FFmpeg. The output is a centered 720 × 1280 crop that preserves aspect ratio and audio.
- Open the output folder after rendering; the filename identifies the player, map, utility type, and render date.
- Move the complete library, videos, favorites, and callout zones by copying the `exports/` folder.
- Share an individual gallery by sending its complete export folder; its `index.html` can be opened in a browser to view the clips. Some library management features require the running local application.

## Comments and giveaway draw

- Gather the comments of @mbablyat_cs on YouTube, Instagram and TikTok for a date-time range with `social_comments.py`, optionally only under posts published in a second range. The result is written to `exports/comments/` as JSON and CSV; the account's own comments are kept but marked.
- YouTube is read through the Data API with a read-only key in `.local/youtube/api_key.txt`. Instagram and TikTok are read in the running Chrome, in the profile signed in to the account, by the unpacked extension in `comments_extension/` (installed once; see its README). A TikTok puzzle or a signed-out tab is retried every 10 seconds.
- Draw a winner and reserves with `giveaway_draw.py`: one chance per account and per platform, the account's own comments and `--exclude` accounts left out. The draw page, made to be filmed, lists every participant and draws on its button; the draw is saved in `exports/giveaways/` and checked again with `--verify`, since each score is SHA-256 of the random seed and the participant.
- During the giveaway window set in `giveaway_outro.py`, every platform version ends with a 6.4-second card: the prize inspected in game, cropped around the weapon, the steps to enter and the draw date, with a voice over. The follow banner and its voice are left out meanwhile. The inspect recording and the voice stay in `.local/giveaway/`; `GIVEAWAY_OUTRO=1` or `0` forces the card on or off, and `python giveaway_outro.py` renders a preview per platform.

## Runtime requirements and configuration

- Python 3.10 or later on Windows is required to run the local application. The default address is `http://127.0.0.1:38473`.
- Clip generation requires CS Demo Manager, CS2, Steam, HLAE, and FFmpeg; 7-Zip is needed for RAR archives. The **Montages** page also needs HyperFrames and faster-whisper (see the README). The optional demo parser enables detected throw inputs and console commands.
- Command-line options allow a custom CS Demo Manager location, output directory, and server port.
- The application can be stopped using **Quitter** in the interface or Ctrl+C in the terminal.
