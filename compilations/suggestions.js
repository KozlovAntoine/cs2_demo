"use strict";

/* Compilation suggestions: clips tagged "Pour compilation" on one map, thrown from the same spot or landing on
   the same spot, one clip per duplicate. Nothing is generated here: "Utiliser" fills the new compilation.
   Removed suggestions and edited ones are kept in this browser, like the compilation selection. */

const SUGGESTIONS_STORAGE_KEY = "utilityCompilationSuggestions";
// About 5 m apart on the same floor (0.0254 m per game unit).
const SUGGESTION_RADIUS = 200;
const SUGGESTION_HEIGHT = 130;
const SUGGESTION_MIN_CLIPS = 2;
const SUGGESTION_MAX_CLIPS = 6;
const SUGGESTIONS_PER_PAGE = 12;
const SUGGESTION_ADD_CHOICES = 15;
const SUGGESTION_KIND_WORDS = {
    smoke: ["smoke", "smokes"], flash: ["flash", "flashs"], molo: ["molotov", "molotovs"], he: ["HE", "HE"],
};
const ANCHOR_WORDS = { launch: "depuis", impact: "sur" };

let suggestionEdits = loadSuggestionEdits();
let suggestionShown = SUGGESTIONS_PER_PAGE;
let suggestionList = [];

function loadSuggestionEdits() {
    try {
        const saved = JSON.parse(localStorage.getItem(SUGGESTIONS_STORAGE_KEY));
        if (saved && typeof saved.dismissed === "object" && typeof saved.custom === "object") {
            return { ...saved, used: saved.used && typeof saved.used === "object" ? saved.used : {} };
        }
    } catch { }
    return { dismissed: {}, custom: {}, used: {} };
}

function saveSuggestionEdits() {
    try {
        localStorage.setItem(SUGGESTIONS_STORAGE_KEY, JSON.stringify(suggestionEdits));
    } catch { }
}

function sameSpot(a, b) {
    return Math.hypot(a[0] - b[0], a[1] - b[1]) <= SUGGESTION_RADIUS && Math.abs(a[2] - b[2]) <= SUGGESTION_HEIGHT;
}

function spotDistanceMeters(a, b) {
    return Math.hypot(a[0] - b[0], a[1] - b[1]) * 0.0254;
}

// Starred first, then the score, then what the utility did to the enemies.
function suggestionQuality(clip) {
    return (clip.favorite ? 2 : 0) + (clip.potentialScore ?? 0) + (clip.effect?.kills > 0 ? 0.5 : 0)
        + Math.min(clip.effect?.enemies ?? 0, 3) * 0.1;
}

function zoneAt(point, match) {
    const radar = match?.radar;
    if (!radar || !point) return "";
    const level = radar.lower && point[2] < radar.thresholdZ ? "lower" : "upper";
    let best;
    for (const zone of match.zones ?? []) {
        if (zone.level === level && (!best || compareZoneLayers(zone, best) > 0) && zoneContains(point, zone.points)) best = zone;
    }
    return best?.name ?? "";
}

function spotName(seed, anchor, match) {
    if (anchor === "impact") {
        const name = calloutName(seed, match);
        return name === "À définir" ? "" : name;
    }
    return zoneAt(seed.launch, match);
}

function clusterSpots(picks, anchor) {
    const sorted = [...picks].sort((a, b) => suggestionQuality(b) - suggestionQuality(a));
    const used = new Set();
    const groups = [];
    for (const seed of sorted) {
        if (used.has(seed)) continue;
        const seen = new Set();
        const members = [];
        for (const clip of sorted) {
            if (used.has(clip) || !sameSpot(clip[anchor], seed[anchor])) continue;
            const key = clip.duplicateGroup ?? compilationClipId(clip);
            if (seen.has(key)) continue;
            seen.add(key);
            members.push(clip);
        }
        if (members.length < SUGGESTION_MIN_CLIPS) continue;
        const chosen = members.slice(0, SUGGESTION_MAX_CLIPS);
        for (const clip of chosen) used.add(clip);
        groups.push({ seed, clips: chosen });
    }
    return groups;
}

function publishedClipIds() {
    const ids = new Set();
    for (const item of typeof compilations === "undefined" ? [] : compilations) {
        for (const clip of item.clips ?? []) if (clip?.exportId && clip.file) ids.add(`${clip.exportId}/${clip.file}`);
    }
    return ids;
}

function buildSuggestions() {
    const suggestions = [];
    const memberSets = new Set();
    for (const match of catalogue?.matches ?? []) {
        rankPotentials(match);
        const picks = match.clips.filter((clip) => clip.exportId && isCompilationPick(clip) && clip.launch && clip.impact);
        for (const anchor of ["launch", "impact"]) {
            const runs = Object.keys(SUGGESTION_KIND_WORDS).map((kind) => [kind, picks.filter((clip) => clip.kind === kind)]);
            runs.push(["mix", picks]);
            for (const [mode, pool] of runs) {
                for (const { seed, clips } of clusterSpots(pool, anchor)) {
                    if (mode === "mix" && new Set(clips.map((clip) => clip.kind)).size < 2) continue;
                    const ids = clips.map(compilationClipId);
                    const members = [...ids].sort().join(",");
                    // The same clips found from their launch and from their landing make one suggestion.
                    if (memberSets.has(members)) continue;
                    memberSets.add(members);
                    suggestions.push({ id: `${match.map}|${anchor}|${mode}|${compilationClipId(seed)}`,
                        map: match.map, match, anchor, mode, seed, ids });
                }
            }
        }
    }
    return suggestions;
}

function suggestionClips(suggestion) {
    const clipsById = new Map(suggestion.match.clips.map((clip) => [compilationClipId(clip), clip]));
    const custom = suggestionEdits.custom[suggestion.id];
    return (custom?.ids ?? suggestion.ids).map((id) => clipsById.get(id)).filter(Boolean);
}

function isDismissed(suggestion) {
    if (suggestionEdits.dismissed[suggestion.id]) return true;
    // A suggestion whose seed changed comes back with a new id: it stays removed if it is mostly the same clips.
    const prefix = suggestion.id.split("|").slice(0, 3).join("|");
    return Object.entries(suggestionEdits.dismissed).some(([id, ids]) => id.startsWith(`${prefix}|`)
        && suggestion.ids.filter((clip) => ids.includes(clip)).length * 2 >= suggestion.ids.length);
}

function suggestionTitle(suggestion, clips) {
    const kinds = new Set(clips.map((clip) => clip.kind));
    const kind = kinds.size === 1 ? [...kinds][0] : undefined;
    const words = kind ? SUGGESTION_KIND_WORDS[kind] : ["utilitaire", "utilitaires"];
    const spot = spotName(suggestion.seed, suggestion.anchor, suggestion.match);
    return `${compilationMapLabel(suggestion.map)} · ${clips.length} ${clips.length === 1 ? words[0] : words[1]} `
        + `${ANCHOR_WORDS[suggestion.anchor]} ${spot || "le même spot"}`;
}

// Ranked on the clips first suggested, so an edited suggestion keeps its place in the list.
function rankSuggestions(list, published) {
    const value = ({ generated: clips }) => clips.filter((clip) => clip.favorite).length + clips.length * 0.5
        + clips.reduce((sum, clip) => sum + (clip.potentialScore ?? 0), 0) * 0.2
        - clips.filter((clip) => published.has(compilationClipId(clip))).length;
    // Suggestions already used or published come after the ones still to make.
    const used = (suggestion) => Number(suggestion.used);
    return list.sort((a, b) => used(a) - used(b) || value(b) - value(a) || a.id.localeCompare(b.id));
}

function suggestionFilters() {
    return { map: byId("sugg-map").value, mode: byId("sugg-mode").value, anchor: byId("sugg-anchor").value,
        status: byId("sugg-status").value };
}

function renderSuggestionMaps() {
    const select = byId("sugg-map");
    const current = select.value;
    const maps = [...new Set((catalogue?.matches ?? []).filter((match) => match.clips.length || match.count)
        .map((match) => match.map))];
    select.replaceChildren(new Option("Toutes les cartes", ""), ...maps.map((map) => new Option(compilationMapLabel(map), map)));
    if (maps.includes(current)) select.value = current;
}

function renderCompilationSuggestions() {
    const section = byId("comp-suggestions");
    if (!catalogue || !section) return;
    if (!byId("sugg-map").options.length) renderSuggestionMaps();
    const published = publishedClipIds();
    const filters = suggestionFilters();
    const all = buildSuggestions();
    const dismissedCount = all.filter(isDismissed).length;
    suggestionList = rankSuggestions(all.filter((suggestion) => !isDismissed(suggestion)
        && (!filters.map || suggestion.map === filters.map)
        && (!filters.anchor || suggestion.anchor === filters.anchor)
        && (!filters.mode || (filters.mode === "mix") === (suggestion.mode === "mix")))
        .map((suggestion) => {
            const clips = suggestionClips(suggestion);
            const publishedCount = clips.filter((clip) => published.has(compilationClipId(clip))).length;
            const usedAt = suggestionEdits.used[suggestion.id];
            // Half of its clips or more already in a generated compilation: shown as published.
            const isPublished = clips.length > 0 && publishedCount * 2 >= clips.length;
            return { ...suggestion, clips, generated: suggestionClips({ ...suggestion, id: "" }),
                publishedCount, usedAt, isPublished, used: Boolean(usedAt) || isPublished };
        })
        // Already published as a whole: nothing new to make.
        .filter(({ clips, publishedCount, used }) => clips.length && publishedCount < clips.length
            && (!filters.status || (filters.status === "used") === used)), published);
    byId("sugg-count").textContent = `${suggestionList.length} ${suggestionList.length === 1 ? "suggestion" : "suggestions"}`;
    const restore = byId("sugg-restore");
    restore.hidden = dismissedCount === 0;
    restore.textContent = `Rétablir les suggestions supprimées (${dismissedCount})`;
    byId("sugg-empty").hidden = suggestionList.length > 0;
    const grid = byId("sugg-grid");
    grid.replaceChildren(...suggestionList.slice(0, suggestionShown).map((suggestion) => suggestionCard(suggestion, published)));
    const more = byId("sugg-more");
    more.hidden = suggestionList.length <= suggestionShown;
    more.textContent = `Voir plus (${suggestionList.length - suggestionShown})`;
}

function suggestionClipRow(suggestion, clip, published, onRemove, onOpen) {
    const item = document.createElement("li");
    item.style.setProperty("--tint", KIND_COLORS[clip.kind] ?? "");
    const image = document.createElement("img");
    image.alt = "";
    image.loading = "lazy";
    const thumbnail = clip.video?.replace(/clips\/([\w-]+)\.mp4$/, "thumbs/$1.jpg");
    if (thumbnail && thumbnail !== clip.video) image.src = thumbnail;
    const text = document.createElement("div");
    const title = document.createElement("strong");
    title.textContent = [clip.favorite ? "★" : "", compilationCallout(clip, suggestion.match) || "Zone à définir"].filter(Boolean).join(" ");
    const details = document.createElement("small");
    details.textContent = [KIND_LABELS[clip.kind], clip.player, effectLabel(clip),
        published.has(compilationClipId(clip)) && "déjà publié"].filter(Boolean).join(" · ");
    text.append(title, details);
    const remove = document.createElement("button");
    remove.type = "button";
    remove.className = "zone-button";
    remove.textContent = "✕";
    remove.title = `Retirer · ${clip.player}`;
    remove.setAttribute("aria-label", remove.title);
    remove.addEventListener("click", onRemove);
    item.append(clipOpenButton(clip, image, text, onOpen), remove);
    return item;
}

function editSuggestion(suggestion, ids) {
    suggestionEdits.custom[suggestion.id] = { ids };
    saveSuggestionEdits();
    renderCompilationSuggestions();
}

function addChoices(suggestion) {
    const inList = new Set(suggestion.clips.map(compilationClipId));
    const covered = new Set(suggestion.clips.map((clip) => clip.duplicateGroup).filter(Boolean));
    const kinds = suggestion.mode === "mix" ? undefined : new Set(suggestion.clips.map((clip) => clip.kind));
    const spot = suggestion.seed[suggestion.anchor];
    return suggestion.match.clips
        .filter((clip) => clip.exportId && !inList.has(compilationClipId(clip)) && !(clip.duplicateGroup && covered.has(clip.duplicateGroup))
            && (!kinds || kinds.has(clip.kind)) && (clip.favorite || isCompilationPick(clip)) && clip[suggestion.anchor])
        .sort((a, b) => spotDistanceMeters(a[suggestion.anchor], spot) - spotDistanceMeters(b[suggestion.anchor], spot))
        .slice(0, SUGGESTION_ADD_CHOICES);
}

function suggestionCard(suggestion, published) {
    const card = document.createElement("li");
    const custom = Boolean(suggestionEdits.custom[suggestion.id]);
    const { usedAt, isPublished } = suggestion;
    card.className = suggestion.used ? "sugg-card is-used" : "sugg-card";
    const heading = document.createElement("div");
    heading.className = "sugg-heading";
    const title = document.createElement("h3");
    title.textContent = suggestionTitle(suggestion, suggestion.clips);
    const meta = document.createElement("p");
    meta.className = "comp-muted";
    const favorites = suggestion.clips.filter((clip) => clip.favorite).length;
    meta.textContent = [suggestion.anchor === "launch" ? "Même lancer" : "Même cible",
        `${favorites} ${favorites === 1 ? "favori" : "favoris"}`, custom && "modifiée"].filter(Boolean).join(" · ");
    heading.append(title, meta);
    if (suggestion.used) {
        const badge = document.createElement("span");
        badge.className = "sugg-used";
        const date = new Date(usedAt);
        const when = usedAt && !Number.isNaN(date.getTime())
            ? ` le ${date.toLocaleDateString("fr-FR", { day: "numeric", month: "short" })}` : "";
        badge.textContent = [usedAt && `✓ Utilisée${when}`,
            isPublished && `${suggestion.publishedCount}/${suggestion.clips.length} clips déjà publiés`].filter(Boolean).join(" · ");
        heading.prepend(badge);
    }

    const list = document.createElement("ol");
    list.className = "comp-draft-list sugg-list";
    const ids = suggestion.clips.map(compilationClipId);
    const playable = suggestion.clips.map((clip) => ({ clip, match: suggestion.match }));
    list.append(...suggestion.clips.map((clip, index) => suggestionClipRow(suggestion, clip, published,
        () => editSuggestion(suggestion, ids.filter((_, other) => other !== index)), () => openClipPlayer(playable, index))));

    const add = document.createElement("select");
    add.className = "sugg-add";
    add.setAttribute("aria-label", "Ajouter un clip à cette suggestion");
    const choices = addChoices(suggestion);
    add.append(new Option(choices.length ? "＋ Ajouter un clip proche…" : "Aucun autre clip proche", ""),
        ...choices.map((clip) => new Option(`${clip.favorite ? "★ " : ""}${KIND_LABELS[clip.kind]} · `
            + `${compilationCallout(clip, suggestion.match) || "Zone à définir"} · ${clip.player} · `
            + `${spotDistanceMeters(clip[suggestion.anchor], suggestion.seed[suggestion.anchor]).toFixed(0)} m`,
        compilationClipId(clip))));
    add.disabled = !choices.length || ids.length >= COMPILATION_MAX_CLIPS;
    add.addEventListener("change", () => { if (add.value) editSuggestion(suggestion, [...ids, add.value]); });

    const actions = document.createElement("div");
    actions.className = "comp-card-actions";
    const use = document.createElement("button");
    use.type = "button";
    use.className = "primary-button comp-small";
    use.className = suggestion.used ? "zone-button comp-small" : "primary-button comp-small";
    use.textContent = `${suggestion.used ? "Réutiliser" : "Utiliser"} (${ids.length})`;
    use.disabled = ids.length === 0;
    use.addEventListener("click", () => {
        if (!useSuggestion(ids)) return;
        suggestionEdits.used[suggestion.id] = new Date().toISOString();
        saveSuggestionEdits();
        renderCompilationSuggestions();
    });
    const remove = document.createElement("button");
    remove.type = "button";
    remove.className = "zone-button comp-small comp-card-delete";
    remove.textContent = "Supprimer";
    remove.addEventListener("click", () => {
        suggestionEdits.dismissed[suggestion.id] = suggestion.ids;
        delete suggestionEdits.custom[suggestion.id];
        saveSuggestionEdits();
        renderCompilationSuggestions();
    });
    actions.append(use, remove);
    if (usedAt) {
        const unmark = document.createElement("button");
        unmark.type = "button";
        unmark.className = "zone-button comp-small";
        unmark.textContent = "Marquer à faire";
        unmark.addEventListener("click", () => {
            delete suggestionEdits.used[suggestion.id];
            saveSuggestionEdits();
            renderCompilationSuggestions();
        });
        actions.append(unmark);
    }
    if (custom) {
        const reset = document.createElement("button");
        reset.type = "button";
        reset.className = "zone-button comp-small";
        reset.textContent = "Réinitialiser";
        reset.addEventListener("click", () => {
            delete suggestionEdits.custom[suggestion.id];
            saveSuggestionEdits();
            renderCompilationSuggestions();
        });
        actions.append(reset);
    }
    card.append(heading, list, add, actions);
    return card;
}

function useSuggestion(ids) {
    const current = state.items.map((item) => item.id);
    if (current.length && current.join() !== ids.join()
        && !confirm(`Remplacer les ${current.length} éléments de la nouvelle compilation par cette suggestion ?`)) return false;
    state.items = ids.map((id) => ({ id, part: "clip" }));
    state.active = true;
    state.description = "";
    state.descriptionEdited = false;
    renderDraft();
    byId("comp-draft-title").scrollIntoView({ behavior: "smooth", block: "start" });
    showStatus("Suggestion chargée. Vérifie l’ordre puis génère la compilation.");
    return true;
}

for (const id of ["sugg-map", "sugg-mode", "sugg-anchor", "sugg-status"]) {
    byId(id).addEventListener("change", () => {
        suggestionShown = SUGGESTIONS_PER_PAGE;
        renderCompilationSuggestions();
    });
}
byId("sugg-more").addEventListener("click", () => {
    suggestionShown += SUGGESTIONS_PER_PAGE;
    renderCompilationSuggestions();
});
byId("sugg-restore").addEventListener("click", () => {
    suggestionEdits.dismissed = {};
    saveSuggestionEdits();
    renderCompilationSuggestions();
});
