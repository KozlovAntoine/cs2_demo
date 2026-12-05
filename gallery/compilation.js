"use strict";

/* Shared by the library panel and the Compilations page: the selection saved in this browser and the post text. */

const COMPILATION_STORAGE_KEY = "utilityCompilation";
const COMPILATION_MAX_CLIPS = 30;
// Instagram's caption limit, the shortest of the platforms.
const COMPILATION_DESCRIPTION_MAX = 2200;
const COMPILATION_KIND_WORDS = {
    smoke: ["smoke", "smokes", "#cs2smokes"],
    flash: ["flash", "flashes", "#cs2flashes"],
    molo: ["molotov", "molotovs", "#cs2molotov"],
    he: ["HE grenade", "HE grenades", "#cs2nades"],
    combo: ["utility combo", "utility combos", "#cs2utility"],
    setup: ["grenade setup", "grenade setups", "#cs2nades"],
};

// The list is made of items, each a library clip and the part of it to show:
// - "clip": a throw's whole clip;
// - "pov": the thrower's view only (a throw's lineup, or a combo's throws);
// - "view": a combo's camera angle (or its 3/4 views);
// - "throws": a combo's utilities, each as a normal clip; "skip" lists the ones switched off. For a team setup, its
//   throwers: each one's view, the last grenade followed in flight;
// - "victim": a team setup's victim view, to place anywhere in the list;
// - "enemy": a throw's enemy POV, found by "Analyser" ("enemies" names them); with it, the throw's clip stops before.
// Any item can be switched off ("off") without leaving the list.
const COMPILATION_PARTS = ["clip", "pov", "view", "throws", "victim", "enemy"];

function readCompilationItems(saved) {
    if (Array.isArray(saved.items)) {
        return saved.items.filter((item) => typeof item?.id === "string" && COMPILATION_PARTS.includes(item.part))
            .map((item) => ({
                id: item.id, part: item.part, ...(item.off === true ? { off: true } : {}),
                ...(Array.isArray(item.skip) ? { skip: item.skip.filter(Number.isInteger) } : {}),
                ...(typeof item.zone === "string" && item.zone.trim() ? { zone: item.zone.trim().slice(0, COMPILATION_ZONE_MAX) } : {}),
                ...(typeof item.enemies === "string" ? { enemies: item.enemies } : {}),
            }));
    }
    // Selections saved before the items: a list of whole clips.
    return Array.isArray(saved.ids) ? saved.ids.filter((id) => typeof id === "string").map((id) => ({ id, part: "clip" })) : [];
}

function loadCompilationState() {
    try {
        const saved = JSON.parse(localStorage.getItem(COMPILATION_STORAGE_KEY));
        if (saved && typeof saved.active === "boolean") {
            const edited = saved.descriptionEdited === true && typeof saved.description === "string";
            return {
                active: saved.active, items: readCompilationItems(saved),
                description: edited ? saved.description : "", descriptionEdited: edited,
                recapture: saved.recapture !== false,
            };
        }
    } catch { }
    return { active: false, items: [], description: "", descriptionEdited: false, recapture: true };
}

function saveCompilationState(state) {
    try {
        localStorage.setItem(COMPILATION_STORAGE_KEY, JSON.stringify(state));
    } catch { }
}

function compilationClipId(clip) {
    return clip?.exportId ? `${clip.exportId}/${clip.file}` : undefined;
}

function compilationMapLabel(name) {
    const title = name.replace(/^(de|cs|ar)_/, "").replaceAll("_", " ");
    return title.charAt(0).toUpperCase() + title.slice(1);
}

// The zone written in a compilation's titles, typed over the callout for this list only.
const COMPILATION_ZONE_MAX = 40;

function compilationZone({ item, clip, match }) {
    return item.zone || compilationCallout(clip, match);
}

function compilationCallout(clip, match) {
    const name = calloutName(clip, match);
    return name === "À définir" ? "" : name;
}

function isComboClip(clip) {
    return clip?.kind === "combo" && Array.isArray(clip.throws);
}

// HE grenades of several teammates on one enemy: a combo of mode "team".
function isTeamSetup(clip) {
    return isComboClip(clip) && clip.combo?.mode === "team";
}

// "KSCERATO + molodoy" for a team setup, the thrower otherwise.
function compilationPlayers(clip) {
    return isTeamSetup(clip) ? [...new Set(clip.throws.map((throw_) => throw_.player).filter(Boolean))].join(" + ")
        : clip.player;
}

// The parts a library clip can show in the list.
function compilationPartsOf(clip) {
    if (isTeamSetup(clip)) return ["throws", "victim"];
    return isComboClip(clip) ? ["pov", "view", "throws"] : ["clip", "pov", "enemy"];
}

// The items still present in the library, in the saved order: [{ item, clip, match }].
function compilationEntries(catalogue, state) {
    const clips = new Map();
    for (const match of catalogue?.matches ?? []) {
        for (const clip of match.clips) {
            const id = compilationClipId(clip);
            if (id) clips.set(id, { clip, match });
        }
    }
    if (!state) return [];
    return state.items.flatMap((item) => {
        const found = clips.get(item.id);
        if (!found) return [];
        // A combo shows its parts, a setup its throwers and its victim, a throw its clip or its POV.
        if (!compilationPartsOf(found.clip).includes(item.part)) return [];
        return [{ item, ...found }];
    });
}

// Keeps only the items still in the library, so a deleted clip leaves the list. An item of a map the page has not
// loaded yet stays: its clip is only unknown for now.
function pruneCompilationItems(state, entries, catalogue) {
    const found = new Set(entries.map(({ item }) => item));
    state.items = state.items.filter((item) => found.has(item) || compilationItemWaiting(catalogue, item));
}

/* ---------- Library maps loaded one at a time ---------- */

// The library page gets the list of maps first (catalogue.paged), then the clips of each map when it shows it, from
// /api/library/map. A per-demo gallery and an older catalogue have every clip already.
function prepareLibraryCatalogue(catalogue) {
    for (const match of catalogue?.matches ?? []) {
        match.loaded = !catalogue.paged || !match.count;
    }
    return catalogue;
}

function isLibraryMapLoaded(match) {
    return match?.loaded !== false;
}

// The maps an export has clips on, when the catalogue says so.
function libraryExportMaps(catalogue, exportId) {
    return catalogue?.paged ? catalogue.exports?.[exportId] ?? [] : [];
}

function compilationItemWaiting(catalogue, item) {
    const exportId = item.id.slice(0, item.id.lastIndexOf("/"));
    return libraryExportMaps(catalogue, exportId).some((map) =>
        !isLibraryMapLoaded(catalogue.matches.find((match) => match.map === map)));
}

// Back to the clip objects the full catalogue had. The server writes each export and thrower once and leaves out
// the open clip's lineup (library_index.py, compact_map).
function hydrateLibraryMap(match, payload) {
    match.clips = hydrateLibraryClips(payload);
    match.loaded = true;
    // Tiers come again from the whole map (rankPotentials).
    match.ranked = false;
    linkDuplicates({ matches: [match] });
    return match;
}

function hydrateLibraryClips(payload) {
    const people = payload.people.map(([steamId, player, team]) => ({ steamId, player, team }));
    const extras = [];
    const clips = payload.clips.map(({ _e, _t, _o, _d, _l, ...clip }) => {
        const [exportId, source, base] = payload.exports[_e];
        clip.video = `${base}/clips/${clip.file}`;
        clip.exportId = exportId;
        clip.source = source;
        clip.calloutOverride ??= null;
        for (const flag of ["favorite", "watched", "potentialDismissed"]) clip[flag] = clip[flag] === true;
        if (_t) clip.throwers = _t.map((index) => ({ ...people[index] }));
        if (_o) {
            clip.sideOccurrences = _o.map(([index, side, activation]) => {
                const { steamId, player, team } = people[index];
                return [steamId, player, team, side, activation];
            });
        }
        if (_l) clip.lineupPending = true;
        extras.push(_d);
        return clip;
    });
    clips.forEach((clip, index) => {
        if (extras[index]?.length) clip.duplicates = extras[index].map((other) => compilationClipId(clips[other])).sort();
    });
    return clips;
}

// The Compilations page's suggestions need only the starred and very probable favorite clips of each map. The server
// sends those, with the tier and duplicate group they have on the whole map (library_index.py, compilation_picks).
// A map whose clips all load later (for the selection) replaces them.
async function loadCompilationPicks(catalogue, ids = []) {
    const response = await fetch("/api/library/picks", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ ids }),
    });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error ?? "Les suggestions n’ont pas pu être chargées.");
    for (const match of catalogue.matches) {
        const picks = payload.maps[match.map];
        if (!picks || isLibraryMapLoaded(match)) continue;
        match.clips = hydrateLibraryClips(picks);
        match.ranked = true;
        linkDuplicates({ matches: [match] });
    }
}

const libraryMapRequests = new Map();

// Loads a map's clips once; several callers share the same request.
function loadLibraryMap(match) {
    if (isLibraryMapLoaded(match)) return Promise.resolve(match);
    let pending = libraryMapRequests.get(match);
    if (!pending) {
        pending = fetch(`/api/library/map?${new URLSearchParams({ map: match.map })}`).then(async (response) => {
            const payload = await response.json();
            if (!response.ok) throw new Error(payload.error ?? "Cette carte n’a pas pu être chargée.");
            if (!isLibraryMapLoaded(match)) hydrateLibraryMap(match, payload);
            return match;
        }).finally(() => libraryMapRequests.delete(match));
        libraryMapRequests.set(match, pending);
    }
    return pending;
}

// Loads the maps of the compilation's items that are not loaded yet. Resolves true when it loaded any.
async function loadCompilationMaps(catalogue, state) {
    const maps = new Set();
    for (const item of state?.items ?? []) {
        const exportId = item.id.slice(0, item.id.lastIndexOf("/"));
        for (const map of libraryExportMaps(catalogue, exportId)) maps.add(map);
    }
    const missing = catalogue.matches.filter((match) => maps.has(match.map) && !isLibraryMapLoaded(match));
    await Promise.all(missing.map(loadLibraryMap));
    return missing.length > 0;
}

// The lineup (keys, position, angles) of the open clip, asked for when it opens.
function loadClipLineup(clip) {
    if (!clip?.lineupPending) return Promise.resolve(clip);
    clip.lineupRequest ??= fetch(`/api/library/clip?${new URLSearchParams({ exportId: clip.exportId, file: clip.file })}`)
        .then(async (response) => {
            const detail = await response.json();
            if (!response.ok) throw new Error(detail.error ?? "Lineup indisponible.");
            clip.lineup = detail.lineup;
            (clip.throws ?? []).forEach((throw_, index) => {
                if (detail.throws?.[index] != null) throw_.lineup = detail.throws[index];
            });
            return clip;
        })
        .catch(() => clip)
        .finally(() => {
            delete clip.lineupPending;
            delete clip.lineupRequest;
        });
    return clip.lineupRequest;
}

function hasCompilationClip(state, clip) {
    const id = compilationClipId(clip);
    return state.items.some((item) => item.id === id && !["pov", "enemy"].includes(item.part)) || (isComboClip(clip)
        && state.items.some((item) => item.id === id));
}

// A throw adds its clip; a combo adds its POV, its camera angle and its utilities; a setup its throwers, then its
// victim's view. All switched on.
function compilationItemsFor(clip) {
    const id = compilationClipId(clip);
    if (!isComboClip(clip)) return [{ id, part: "clip" }];
    return compilationPartsOf(clip).map((part) => ({ id, part }));
}

function toggleCompilationItems(state, clip) {
    const id = compilationClipId(clip);
    if (!id) return;
    if (hasCompilationClip(state, clip)) {
        state.items = state.items.filter((item) => item.id !== id || (!isComboClip(clip) && ["pov", "enemy"].includes(item.part)));
    } else {
        state.items.push(...compilationItemsFor(clip));
    }
}

// The POV of a throw, as its own item, just after the throw's clip when it is in the list.
function toggleCompilationPov(state, clip) {
    const id = compilationClipId(clip);
    if (!id || isComboClip(clip)) return;
    const index = state.items.findIndex((item) => item.id === id && item.part === "pov");
    if (index >= 0) {
        state.items.splice(index, 1);
        return;
    }
    const after = state.items.findIndex((item) => item.id === id && item.part === "clip");
    // The POV keeps the zone typed on its clip.
    const zone = state.items.find((item) => item.id === id && item.zone)?.zone;
    const pov = { id, part: "pov", ...(zone ? { zone } : {}) };
    if (after >= 0) state.items.splice(after + 1, 0, pov);
    else state.items.push(pov);
}

function hasCompilationPov(state, clip) {
    const id = compilationClipId(clip);
    return state.items.some((item) => item.id === id && item.part === "pov");
}

function moveCompilationItem(state, item, offset) {
    const index = state.items.indexOf(item);
    const target = index + offset;
    if (index < 0 || target < 0 || target >= state.items.length) return;
    [state.items[index], state.items[target]] = [state.items[target], state.items[index]];
}

function removeCompilationItem(state, item) {
    state.items = state.items.filter((other) => other !== item);
}

// The pieces of video an item makes, each one a segment of the compilation.
function entrySegments({ item, clip }) {
    if (item.off) return 0;
    if (item.part !== "throws") return 1;
    return clip.throws.filter((_, index) => !item.skip?.includes(index)).length;
}

function compilationSegmentCount(entries) {
    return entries.reduce((total, entry) => total + entrySegments(entry), 0);
}

// The entries that end up in the video, for the post text.
function activeCompilationEntries(entries) {
    return entries.filter((entry) => entrySegments(entry) > 0);
}

// Combos are numbered in the order they appear in the list: "Combo 1.2" is the second utility of the first combo.
function compilationComboNumbers(entries) {
    const numbers = new Map();
    for (const { item, clip } of entries) {
        if (isComboClip(clip) && !numbers.has(item.id)) numbers.set(item.id, numbers.size + 1);
    }
    return numbers;
}

const COMPILATION_THROW_LABELS = { smoke: "Smoke", flash: "Flash", molo: "Molotov", he: "HE" };

function compilationPartLabel({ item, clip }, numbers) {
    const number = numbers.get(item.id);
    if (isTeamSetup(clip)) return item.part === "victim" ? `POV victime ${number}` : `Grenades ${number}`;
    if (item.part === "pov") return number ? `POV combo ${number}` : "POV lanceur";
    if (item.part === "enemy") return item.enemies ? `POV ennemie · ${item.enemies}` : "POV ennemie";
    if (item.part === "view") return `${clip.combo?.mode === "shared" ? "Caméra angle" : "Vues 3/4"} ${number}`;
    if (item.part === "throws") {
        // Each utility as a normal clip, the camera following it: "Smokes 1 · lancers suivis".
        const smokes = clip.throws.every((throw_) => throw_.kind === "smoke");
        return `${smokes ? "Smokes" : "Utilitaires"} ${number} · lancers suivis`;
    }
    return "";
}

// What a list row adds for its item: the on/off switch, the part's badge, the zone field and, for a combo's
// utilities, one switch per utility. A zone typed on one item goes to every item of the same clip in items.
function compilationItemControls(entry, numbers, onChange, items = [entry.item]) {
    const { item, clip, match } = entry;
    const zone = document.createElement("input");
    zone.type = "text";
    zone.className = "compilation-zone";
    zone.maxLength = COMPILATION_ZONE_MAX;
    zone.value = item.zone ?? "";
    zone.placeholder = compilationCallout(clip, match) || "Zone à définir";
    zone.title = "Zone écrite dans le titre de la compilation · vide pour garder celle de la vidéothèque";
    zone.setAttribute("aria-label", "Zone dans la compilation");
    zone.addEventListener("click", (event) => event.stopPropagation());
    zone.addEventListener("keydown", (event) => {
        event.stopPropagation();
        if (event.key === "Enter") zone.blur();
    });
    zone.addEventListener("change", () => {
        const value = zone.value.trim().slice(0, COMPILATION_ZONE_MAX);
        for (const other of items) {
            if (other.id !== item.id) continue;
            if (value) other.zone = value;
            else delete other.zone;
        }
        onChange();
    });
    const toggle = document.createElement("input");
    toggle.type = "checkbox";
    toggle.className = "compilation-item-toggle";
    toggle.checked = !item.off;
    toggle.title = item.off ? "Activer dans la compilation" : "Désactiver sans retirer";
    toggle.setAttribute("aria-label", toggle.title);
    toggle.addEventListener("click", (event) => event.stopPropagation());
    toggle.addEventListener("change", () => {
        if (toggle.checked) delete item.off;
        else item.off = true;
        onChange();
    });
    const label = compilationPartLabel(entry, numbers);
    let badge = null;
    if (label) {
        badge = document.createElement("span");
        badge.className = "compilation-part";
        badge.textContent = label;
    }
    let throws = null;
    if (item.part === "throws") {
        throws = document.createElement("span");
        throws.className = "compilation-throws";
        clip.throws.forEach((throw_, index) => {
            const option = document.createElement("label");
            option.className = "compilation-throw";
            const box = document.createElement("input");
            box.type = "checkbox";
            box.checked = !item.skip?.includes(index);
            box.disabled = Boolean(item.off);
            box.addEventListener("change", () => {
                const skip = new Set(item.skip ?? []);
                if (box.checked) skip.delete(index);
                else skip.add(index);
                item.skip = [...skip].sort((a, b) => a - b);
                if (!item.skip.length) delete item.skip;
                onChange();
            });
            const name = COMPILATION_THROW_LABELS[throw_.kind] ?? throw_.kind;
            // A setup's grenades come from different players.
            option.append(box, ` ${numbers.get(item.id)}.${index + 1} ${name}${isTeamSetup(clip) && throw_.player ? ` ${throw_.player}` : ""}`);
            option.addEventListener("click", (event) => event.stopPropagation());
            throws.append(option);
        });
    }
    return { toggle, badge, throws, zone };
}

/* ---------- Library tags shared by both pages: duplicates, potential favorites, compilation picks ---------- */

// Duplicates: same kind, launch and activation within the 2 m box used to skip throws at import.
function linkDuplicates(catalogue) {
    for (const match of catalogue?.matches ?? []) {
        const byClipId = new Map(match.clips.map((clip) => [compilationClipId(clip), clip]));
        for (const clip of match.clips) {
            clip.duplicateClips = (clip.duplicates ?? []).map((id) => byClipId.get(id)).filter(Boolean);
        }
        // Clips chained by duplicate links share one group, listed together in the Doublons filter.
        for (const clip of match.clips) {
            if (!clip.duplicateClips.length || clip.duplicateGroup) continue;
            const members = [clip];
            for (let index = 0; index < members.length; index += 1) {
                for (const other of members[index].duplicateClips) if (!members.includes(other)) members.push(other);
            }
            const group = members.map(compilationClipId).sort()[0];
            for (const member of members) member.duplicateGroup = group;
        }
    }
}

function favoriteTwin(clip) {
    return clip?.duplicateClips?.find((other) => other.favorite);
}

// Per map, among clips still open (not starred, not refused, no starred duplicate):
// the best 10 % are "très probables", the next ones up to 35 % are "possibles".
const POTENTIAL_TOP_SHARE = 0.10;
const POTENTIAL_SHARE = 0.35;
const potentialTierLabels = { 1: "Très probable", 2: "Possible" };

function openForSuggestion(clip) {
    return !clip.favorite && !clip.potentialDismissed && !favoriteTwin(clip);
}

function rankPotentials(match) {
    // Only some clips of the map are here: the server already ranked them on the whole map.
    if (!match || match.ranked) return;
    const open = match.clips.filter(openForSuggestion);
    const ranked = open.filter((clip) => clip.potentialScore > 0)
        .sort((a, b) => b.potentialScore - a.potentialScore || compilationClipId(a).localeCompare(compilationClipId(b)));
    const top = Math.ceil(open.length * POTENTIAL_TOP_SHARE);
    const shown = Math.ceil(open.length * POTENTIAL_SHARE);
    for (const clip of match.clips) clip.potentialTier = 0;
    ranked.slice(0, shown).forEach((clip, index) => { clip.potentialTier = index < top ? 1 : 2; });
}

function isPotential(clip) {
    return clip?.potentialTier > 0 && openForSuggestion(clip);
}

// Compilation pick: a good lineup (starred, or very probable favorite) that also did something to the enemies.
// A smoke only needs the lineup. The effect follows the enemy POV rules: blinded 1 s, 5 HP, or a helped kill.
function isCompilationPick(clip) {
    const goodLineup = clip.favorite || (isPotential(clip) && clip.potentialTier === 1);
    return goodLineup && (clip.kind === "smoke" || clip.effect?.enemies > 0);
}

function effectLabel(clip) {
    const { enemies, kills } = clip.effect ?? {};
    if (!(enemies > 0)) return clip.effect ? (clip.kind === "flash" ? "Aucun ennemi aveuglé" : "Aucun ennemi touché") : undefined;
    const verb = clip.kind === "flash" ? "aveuglé" : "touché";
    return [`${enemies} ${enemies > 1 ? `ennemis ${verb}s` : `ennemi ${verb}`}`,
        kills > 0 && `${kills} kill${kills > 1 ? "s" : ""}`].filter(Boolean).join(" · ");
}

function joinWords(words) {
    return words.length < 2 ? words.join("") : `${words.slice(0, -1).join(", ")} & ${words.at(-1)}`;
}

// An English post for TikTok, Instagram Reels and YouTube Shorts, without emoji:
// a title line, the call to action, who threw the lineups, hashtags.
function compilationDescription(entries) {
    if (!entries.length) return "";
    const maps = [...new Set(entries.map(({ match }) => compilationMapLabel(match.map)))];
    const kindKeys = [...new Set(entries.map(({ clip }) => isTeamSetup(clip) ? "setup" : clip.kind))]
        .filter((kind) => COMPILATION_KIND_WORDS[kind]);
    const callouts = [...new Set(entries.map(compilationZone).filter(Boolean))];
    const single = entries.length === 1;
    const what = kindKeys.length === 1 ? COMPILATION_KIND_WORDS[kindKeys[0]][single ? 0 : 1] : (single ? "lineup" : "lineups");
    const zone = callouts.length && callouts.length <= 2 ? ` for ${joinWords(callouts)}` : "";
    const where = maps.length <= 3 ? ` on ${joinWords(maps)}` : "";
    const title = `${single ? "" : `${entries.length} `}CS2 ${what}${zone}${where}`;
    // Every thrower of a team setup is credited.
    const credits = [...new Set(entries.flatMap(({ clip }) => (isTeamSetup(clip) ? clip.throws : [clip])
        .map((thrower) => [thrower.player, thrower.team].filter(Boolean).join(", "))).filter(Boolean))];
    const creditsLabel = `${what.charAt(0).toUpperCase()}${what.slice(1)} from:`;
    const tags = ["#cs2", "#counterstrike", "#cs2lineups", "#cs2tips",
        ...maps.slice(0, 3).map((map) => `#${map.toLowerCase().replace(/[^a-z0-9]/g, "")}`),
        ...kindKeys.map((kind) => COMPILATION_KIND_WORDS[kind][2]), "#gaming"];
    return [title.slice(0, 100), "", "Save this for your next match", "Which spot should I do next? Comment the map",
        ...(credits.length ? ["", creditsLabel, ...credits] : []), "", [...new Set(tags)].join(" ")]
        .join("\n").slice(0, COMPILATION_DESCRIPTION_MAX);
}

// The text shown for a selection: generated from the list until it is edited.
function compilationText(state, entries) {
    // One line per clip shown, however many of its parts are in the list.
    const seen = new Set();
    const clips = activeCompilationEntries(entries).filter(({ clip }) => {
        const id = compilationClipId(clip);
        if (seen.has(id)) return false;
        seen.add(id);
        return true;
    });
    if (!state.descriptionEdited) state.description = compilationDescription(clips);
    return state.description;
}

function compilationRequest(entries, description, recapture = true) {
    return {
        recapture,
        clips: activeCompilationEntries(entries).map(({ item, clip, match }) => ({
            exportId: clip.exportId, file: clip.file, part: item.part, title: compilationZone({ item, clip, match }),
            ...(item.skip?.length ? { skip: item.skip } : {}),
        })),
        description: description.trim(),
    };
}

// The clips the "Analyser" button looks at: every throw of the list, once.
function compilationAnalysisRequest(entries) {
    const seen = new Set();
    return {
        clips: entries.filter(({ clip }) => !isComboClip(clip)).flatMap(({ clip }) => {
            const id = compilationClipId(clip);
            if (seen.has(id)) return [];
            seen.add(id);
            return [{ exportId: clip.exportId, file: clip.file }];
        }),
    };
}

// After the analysis: each throw gets its POV, its enemy POV when an enemy is seen or hit, and the combos it belongs
// to, just after it, all switched off, with the zone typed on the throw. The parts
// a combo does not have (a setup has no camera angle) leave the list with the next render.
function applyCompilationAnalysis(state, analysis) {
    // Older jobs answered with the combos only.
    const links = analysis?.combos ?? analysis;
    const enemies = analysis?.enemy ?? {};
    const items = [];
    const present = new Set(state.items.map((item) => `${item.id}#${item.part}`));
    const add = (item) => {
        const key = `${item.id}#${item.part}`;
        if (present.has(key)) return;
        present.add(key);
        items.push(item);
    };
    for (const item of state.items) {
        items.push(item);
        if (item.part !== "clip") continue;
        const zone = item.zone ? { zone: item.zone } : {};
        add({ id: item.id, part: "pov", off: true, ...zone });
        const seen = enemies[item.id] ?? [];
        if (seen.length) {
            const names = [...new Set(seen.map((enemy) => enemy.player).filter(Boolean))].join(", ");
            add({ id: item.id, part: "enemy", off: true, ...zone, ...(names ? { enemies: names } : {}) });
        }
        for (const combo of links?.[item.id] ?? []) {
            for (const part of ["pov", "view", "throws", "victim"]) add({ id: combo, part, off: true, ...zone });
        }
    }
    state.items = items;
}

// The analysis runs as a job; its links are applied once, after the page is loaded again with the new combos.
const COMPILATION_ANALYSIS_KEY = "utilityCompilationAnalysis";

function rememberCompilationAnalysis(jobId) {
    try {
        localStorage.setItem(COMPILATION_ANALYSIS_KEY, jobId);
    } catch { }
}

function takeCompilationAnalysis(job, state) {
    let pending;
    try {
        pending = localStorage.getItem(COMPILATION_ANALYSIS_KEY);
    } catch { }
    if (!pending || job?.jobId !== pending || !job.analysis) return false;
    try {
        localStorage.removeItem(COMPILATION_ANALYSIS_KEY);
    } catch { }
    applyCompilationAnalysis(state, job.analysis);
    saveCompilationState(state);
    return true;
}

// "1 min 05 s".
function compilationDuration(seconds) {
    const minutes = Math.floor(seconds / 60);
    const rest = Math.round(seconds % 60);
    return minutes ? `${minutes} min ${String(rest).padStart(2, "0")} s` : `${rest} s`;
}

// A running compilation: a bar with its percentage, the stage and what it is doing, the time spent and left.
// Hidden when progress is missing.
function renderCompilationProgress(container, progress) {
    container.hidden = !progress;
    if (!progress) return;
    if (!container.firstChild) {
        container.innerHTML = '<div class="compilation-progress-head"><strong></strong><span></span></div>'
            + '<div class="compilation-progress-bar" role="progressbar" aria-valuemin="0" aria-valuemax="100"><span></span></div>'
            + '<p class="compilation-progress-step"></p><p class="compilation-progress-time"></p>';
    }
    const percent = Math.round(Math.max(0, Math.min(1, progress.value ?? 0)) * 100);
    container.querySelector(".compilation-progress-head strong").textContent = progress.title || "Compilation en cours…";
    container.querySelector(".compilation-progress-head span").textContent = `${percent} %`;
    const bar = container.querySelector(".compilation-progress-bar");
    bar.setAttribute("aria-valuenow", String(percent));
    bar.querySelector("span").style.width = `${percent}%`;
    container.querySelector(".compilation-progress-step").textContent = [progress.stage, progress.step].filter(Boolean).join(" · ");
    const remaining = Number.isFinite(progress.remaining)
        ? `environ ${compilationDuration(progress.remaining)} restantes${progress.lastStage ? "" : " pour cette étape"}`
        : "temps restant en cours d’estimation";
    container.querySelector(".compilation-progress-time").textContent =
        `${compilationDuration(progress.elapsed ?? 0)} écoulées · ${remaining}`;
}

// Matches whose demo is gone: what to look for on HLTV before importing them again.
function renderMissingDemos(container, missing, onImport) {
    container.replaceChildren();
    container.hidden = !missing?.length;
    if (!missing?.length) return;
    const title = document.createElement("p");
    title.className = "missing-demos-title";
    title.textContent = "Démo introuvable · réimporte ces matchs :";
    const list = document.createElement("ul");
    for (const item of missing) {
        const row = document.createElement("li");
        const name = document.createElement("strong");
        name.textContent = item.label;
        const details = document.createElement("small");
        const date = item.date ? new Date(item.date).toLocaleDateString("fr-FR", { day: "numeric", month: "short", year: "numeric" }) : "";
        details.textContent = [item.event, item.score ? `Score ${item.score}` : "", date,
            `${item.clips} ${item.clips === 1 ? "clip" : "clips"}`, item.archive].filter(Boolean).join(" · ");
        const link = document.createElement("a");
        link.href = item.hltv;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        link.textContent = "Chercher sur HLTV ↗";
        row.append(name, details, link);
        list.append(row);
    }
    container.append(title, list);
    if (onImport) {
        const button = document.createElement("button");
        button.type = "button";
        button.className = "zone-button";
        button.textContent = "Importer une démo";
        button.addEventListener("click", onImport);
        container.append(button);
    }
}

async function copyCompilationText(text, field) {
    try {
        await navigator.clipboard.writeText(text);
        return true;
    } catch {
        if (!field) return false;
        field.select();
        return document.execCommand("copy");
    }
}
