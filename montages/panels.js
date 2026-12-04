"use strict";
// The steps of a montage, on the left, and the comments and alerts, on the right.
const PLATFORMS = { tiktok: "TikTok", instagram: "Instagram", youtube: "YouTube" };
const VIEWS = { pov: "Vue du joueur", follow: "Suivi de l’utilitaire", place: "Placement", result: "Résultat" };
const SWATCHES = ["#f29423", "#8dd3f3", "#7fe08a", "#ffffff", "#e5484d"];
const EFFECTS = {
    radar: ["Mini-carte", "mini-carte"], path: ["Pointillés + badge", "trajet"], badge: ["Badge", "badge"], keys: ["Touches", "touches"],
    tag: ["Étiquette ou nom", "etiquette"], aim: ["Cercle et loupe sur le viseur", "viseur"], box: ["Cadre", "cadre"], zone: ["Zone colorée", "zone"],
    number: ["Numéro", "numero"], steps: ["Étapes 1, 2, 3", "etapes"],
};
const feedback = { picking: false, draft: null };

// A take filmed for a throw that another one replaced since (montage_project.is_outdated).
const isOutdated = (take) => {
    const item = editor.project.throws[take.throw];
    return Boolean(take.source && item && take.source !== `${item.export}/${item.file}`);
};
const isSaid = (shot) => Boolean(shot.voice) && shot.exact && !shot.voice.startsWith("guide");
const STEPS = [
    ["throws", "Lancers", () => editor.project.throws.length],
    ["film", "Tournage", () => Object.values(editor.project.takes).some((take) => !isOutdated(take))],
    ["text", "Texte", () => editor.plan.captions.length],
    ["voice", "Voix", () => editor.plan.captions.length && editor.plan.shots.every((shot) => !shot.words.length || isSaid(shot))],
    ["pictures", "Images", () => editor.plan.shots.length && editor.plan.shots.every((shot) => shot.clips.length)],
    ["effects", "Effets", () => editor.plan.effects.length],
    ["export", "Export", () => editor.project.exports.length],
];
const PANELS = { throws: throwsPanel, film: filmPanel, text: textPanel, voice: voicePanel, pictures: picturesPanel, effects: effectsPanel, export: exportPanel };

const help = (text) => node("p", { class: "mtg-help" }, text);
const field = (label, ...content) => node("label", { class: "mtg-field" }, node("span", {}, label), ...content);
const input = (key, value, oninput, properties = {}) => node("input", { class: "mtg-input", type: "text", ...properties, data: { key }, value, oninput: (event) => oninput(event.target.value) });
const checkbox = (label, checked, onchange) => node("label", { class: "mtg-check" }, node("input", { type: "checkbox", checked, onchange: (event) => onchange(event.target.checked) }), label);
const picker = (key, value, options, onchange) => node("select", { data: { key }, onchange: (event) => onchange(event.target.value) },
    ...options.map(([id, label]) => node("option", { value: id, selected: String(id) === String(value) }, label)));
const slider = (key, value, [min, max, step], unit, oninput) => node("span", { class: "mtg-slider" },
    node("input", { type: "range", data: { key }, min, max, step, value, oninput: (event) => {
        event.target.nextSibling.textContent = `${event.target.value}${unit}`;
        oninput(Number(event.target.value));
    } }), node("output", {}, `${round(Number(value), 2)}${unit}`));
const colors = (value, choose) => node("span", { class: "mtg-colors" }, ...SWATCHES.map((color) =>
    button("", () => choose(color), "mtg-swatch", { style: `background:${color}`, title: "Couleur", "aria-label": `Couleur ${color}`, "aria-pressed": String(color === value) })));
const projectShot = (id = editor.shotId) => editor.project.shots.find((shot) => shot.id === id);
const plannedShot = (id = editor.shotId) => editor.plan.shots.find((shot) => shot.id === id);
const copy = async (text, message) => {
    try {
        await navigator.clipboard.writeText(text);
        toast(message);
    } catch {
        toast("Le navigateur a refusé la copie. Clique dans la page, puis réessaie.");
    }
};

function drawSteps() {
    $("steps").replaceChildren(...STEPS.map(([id, label, done], position) => button(`${done() ? "✓" : position + 1} ${label}`, () => showStep(id),
        `mtg-step${done() ? " done" : ""}`, { "aria-current": id === editor.step ? "step" : undefined })));
}

function drawPanel() {
    const index = STEPS.findIndex(([id]) => id === editor.step), following = STEPS[index + 1];
    fill($("panel"), PANELS[editor.step](),
        following && node("div", { class: "mtg-next" }, button(`Étape suivante : ${following[1]} →`, () => showStep(following[0]), "zone-button")));
}

/* 1. Throws */

function throwsPanel() {
    const { project } = editor;
    return [help("Choisis les lancers de ta vidéothèque. Le joueur, la zone et les touches se remplissent tout seuls."),
        ...project.throws.map((item, index) => node("div", { class: "mtg-item" },
            node("b", {}, node("i", { class: "mtg-dot", style: `background:${item.color}` }), item.label || `Lancer ${index + 1}`),
            node("small", {}, [item.player, item.team, item.map.replace("de_", ""), item.round && `round ${item.round}`].filter(Boolean).join(" · ")),
            node("small", {}, `Touches : ${editor.keys[index].join(" + ")}`),
            field("Nom de la zone", input(`label-${index}`, item.label, (value) => change((edited) => { edited.throws[index].label = value; }, `label-${index}`), { maxLength: 40 })),
            colors(item.color, (color) => change((edited) => { edited.throws[index].color = color; })),
            node("div", { class: "mtg-row" }, button("Remplacer", () => openLibrary(index)), button("Retirer", () => removeThrow(index), "delete-clip mtg-small")))),
        button("＋ Ajouter un lancer", () => openLibrary(null), "primary-button")];
}

function removeThrow(index) {
    const shift = (value) => value === index ? null : value > index ? value - 1 : value;
    change((project) => {
        project.throws.splice(index, 1);
        for (const take of Object.values(project.takes)) if (take.throw !== undefined) take.throw = shift(take.throw);
        for (const effect of project.shots.flatMap((shot) => shot.effects)) {
            if (effect.throws) effect.throws = effect.throws.map(shift).filter((value) => value !== null);
        }
    });
}

async function openLibrary(index) {
    const dialog = $("library"), grid = node("div", { class: "mtg-grid" });
    const search = node("input", { class: "mtg-input", type: "search", placeholder: "Map, zone, joueur, smoke…", "aria-label": "Rechercher un lancer" });
    const maps = picker("maps", "", [["", "Toutes les maps"]], () => load());
    let request_ = 0, timer;
    const load = async () => {
        const number = ++request_;
        const data = await attempt(() => request(`/library?map=${encodeURIComponent(maps.value)}&q=${encodeURIComponent(search.value)}`));
        if (!data || number !== request_) return;
        if (maps.options.length === 1) maps.append(...data.maps.map((name) => node("option", { value: name }, name.replace("de_", ""))));
        grid.replaceChildren(...data.throws.map((item) => {
            const picture = node("div", { class: "mtg-thumb" }, node("img", { src: item.thumbnail, alt: "", loading: "lazy" }));
            return node("button", { type: "button", class: "mtg-card", onclick: async () => {
                if (!await attempt(async () => adopt(await request("/throw", { id: editor.project.id, index, exportId: item.exportId, file: item.file }), true) ?? true)) return;
                dialog.close();
                if (index !== null) toast("Lancer remplacé, avec son nom et sa zone dans les textes. Il reste à le filmer.");
            }, onmouseenter: () => picture.append(node("video", { src: item.video, muted: true, autoplay: true, loop: true })),
            onmouseleave: () => picture.querySelector("video")?.remove() }, picture,
            node("b", {}, `${item.favorite ? "★ " : ""}${item.label || item.kind}`), node("small", {}, [item.kind, item.player, item.map.replace("de_", "")].filter(Boolean).join(" · ")));
        }));
        if (!data.throws.length) grid.append(help("Aucun lancer ne correspond."));
    };
    search.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(load, 250); });
    dialog.replaceChildren(node("div", { class: "mtg-row" }, node("h2", { id: "library-title" }, index === null ? "Ajouter un lancer" : "Remplacer le lancer"), node("span", { class: "mtg-space" }), maps, search,
        button("Fermer", () => dialog.close())), grid);
    grid.append(help("Lecture de la vidéothèque…"));
    dialog.showModal();
    search.focus();
    load();
}

/* 2. Filming */

const filming = { wanted: new Map(), camera: new Map() };

function filmPanel() {
    const { project } = editor, running = editor.busy;
    // The missing views, unless their box was clicked.
    const wanted = (index, view) => filming.wanted.get(`${project.id}/${index}/${view}`)
        ?? !Object.values(project.takes).some((take) => take.throw === index && take.view === view && !isOutdated(take));
    const requests = project.throws.map((item, index) => ({ throw: index, views: Object.keys(VIEWS).filter((view) => wanted(index, view)), replace: Object.values(project.takes).some((take) => take.throw === index && isOutdated(take)) }))
        .filter((item) => item.views.length);
    const count = requests.reduce((sum, item) => sum + item.views.length, 0);
    const film = (list) => attempt(async () => {
        const result = await request("/film", { id: project.id, requests: list });
        filming.wanted.clear();
        return result;
    });
    if (!project.throws.length) return [help("Ajoute d’abord un lancer à l’étape 1.")];
    return [help("CS2 s’ouvre et filme sans interface, avec seulement le viseur. Plusieurs angles sont essayés : garde le meilleur. Ferme FACEIT avant."),
        ...project.throws.map((item, index) => node("div", { class: "mtg-item" }, node("b", {}, node("i", { class: "mtg-dot", style: `background:${item.color}` }), [item.label || `Lancer ${index + 1}`, item.player].filter(Boolean).join(" · ")),
            node("div", { class: "mtg-row" }, ...Object.entries(VIEWS).map(([view, label]) => checkbox(label, wanted(index, view), (checked) => {
                filming.wanted.set(`${project.id}/${index}/${view}`, checked);
                drawSide();
            }))))),
        button(count ? `🎥 Filmer ${count} ${count > 1 ? "vues" : "vue"} dans CS2` : "Coche une vue à filmer", () => film(requests), "primary-button", { disabled: !count || running }),
        node("h3", {}, "Prises"),
        Object.keys(project.takes).length > 0 && help("Ajoute tes prises dans l’ordre de la vidéo : chacune fait un plan dans la timeline. Clique sur une prise pour la regarder."),
        ...Object.entries(project.takes).map(([name, take]) => takeCard(name, take, film))];
}

// A take as first shown: from just before the throw, as the utility leaves the hand, or the smoke as it opens.
function clipOf(name) {
    const take = editor.project.takes[name];
    return { take: name, in: round(Math.max(0, (take.zero ?? 0) - ({ result: .3, follow: 0 }[take.view] ?? 1.5)), 2), out: take.duration, keys: [[0, .5, .5]] };
}

// Puts a take in the selected shot or the next one if it is empty, or in a new shot at the end.
function placeTake(name) {
    let id;
    pause();
    change((project) => {
        let shot = [projectShot(), ...project.shots].find((item) => item && !item.clips.length);
        if (!shot) project.shots.push(shot = { id: newShotId(project), text: "", seconds: 2, clips: [], effects: [] });
        shot.clips = [clipOf(name)];
        id = shot.id;
    });
    Object.assign(editor, { shotId: id, seekTo: id, clip: 0 });
    toast(`Prise ajoutée dans ${id}. Règle-la à l’étape Images.`);
}

function takeCard(name, take, film) {
    const used = editor.project.shots.filter((shot) => shot.clips.some((clip) => clip.take === name)).map((shot) => shot.id);
    const settings = filming.camera.get(name) ?? { side: 180, distance: take.view === "result" ? 700 : 240, height: take.view === "result" ? 300 : 60, ...take.camera };
    const tune = (key, label, range, unit) => field(label, slider(`${name}-${key}`, settings[key], range, unit, (value) => filming.camera.set(name, { ...settings, ...filming.camera.get(name), [key]: value })));
    const screen = node("video", { controls: true, preload: "metadata" });
    const toggle = (event) => {
        if (event.target.open) filming.open = name;
        else if (filming.open === name) filming.open = null;
        if (event.target.open && !screen.src) screen.src = fileUrl("proxy", take.file);
    };
    return node("details", { class: "mtg-item", open: filming.open === name, ontoggle: toggle },
        node("summary", {}, node("video", { src: `${fileUrl("proxy", take.file)}#t=${take.zero ?? 1}`, preload: "metadata", muted: true, tabIndex: -1 }),
            node("span", {}, node("b", {}, take.label || name), node("small", {}, isOutdated(take) ? "Ancien lancer, à refilmer" : used.length ? `Dans ${used.join(", ")}` : "Pas utilisée"),
                button("＋ Ajouter au montage", () => placeTake(name)))),
        screen,
        ["place", "result"].includes(take.view) && Number.isInteger(take.throw) && [
            tune("side", "Côté (0 = de face)", [-180, 180, 5], "°"), tune("distance", "Distance", [80, 2000, 10], ""), tune("height", "Hauteur", [-100, 1200, 10], ""),
            button("🎥 Filmer un nouvel angle", () => film([{ throw: take.throw, views: [take.view], camera: { ...settings, ...filming.camera.get(name) } }]), "zone-button mtg-small", { disabled: editor.busy })],
        !used.length && button("Supprimer la prise", () => change((project) => { delete project.takes[name]; }), "delete-clip mtg-small"));
}

/* 3. Text */

// The text of a shot from its words: "*" before a coloured one, "|" or the line breaks of the old text between two captions.
function writeWords(words, old) {
    const starts = new Set();
    let count = 0;
    for (const line of old.split("\n")) {
        starts.add(count);
        count += line.match(/[^\s|]+/g)?.length ?? 0;
    }
    return words.map((word, index) => {
        const cut = index && word.caption !== words[index - 1].caption;
        return `${!index ? "" : !cut ? " " : starts.has(index) ? "\n" : " | "}${word.accent ? "*" : ""}${word.text}`;
    }).join("");
}

function textPanel() {
    const { project } = editor;
    return [help("Une phrase = un plan. Écris ce que la voix dit, puis clique sur un mot pour le colorer, ou entre deux mots pour couper le sous-titre."),
        ...project.shots.map((shot) => {
            const planned = plannedShot(shot.id), selected = shot.id === editor.shotId;
            const area = node("textarea", { class: "mtg-input", rows: 2, maxLength: 400, data: { key: `text-${shot.id}` }, value: shot.text, placeholder: "Plan sans texte",
                oninput: () => changeShot(shot.id, (target) => { target.text = area.value; }, `text-${shot.id}`),
                onfocus: () => { if (editor.shotId !== shot.id) { seek(planned.start + .01); selectShot(shot.id); } } });
            const edit = (change_) => {
                const words = structuredClone(planned.words);
                change_(words);
                changeShot(shot.id, (target) => { target.text = writeWords(words, target.text); });
            };
            const chips = selected && planned?.words.length > 0 && node("div", { class: "mtg-chips" }, ...planned.words.flatMap((word, index) => {
                const cut = index > 0 && word.caption !== planned.words[index - 1].caption;
                return [index > 0 && button(cut ? "|" : "", () => edit((words) => { for (const item of words.slice(index)) item.caption += cut ? -1 : 1; }), `mtg-cut${cut ? " on" : ""}`,
                    { title: cut ? "Recoller ces deux sous-titres" : "Couper le sous-titre ici" }),
                button(word.text, () => edit((words) => { words[index].accent = !word.accent; }), `mtg-chip${word.accent ? " on" : ""}`, { title: "Colorer ce mot" })];
            }));
            return node("div", { class: `mtg-item${selected ? " selected" : ""}`, data: { shot: shot.id } },
                node("div", { class: "mtg-row" }, node("b", {}, shot.id), node("small", {}, planned ? `${planned.duration.toFixed(1)} s` : ""), node("span", { class: "mtg-space" }),
                    button("＋ dessous", () => { editor.shotId = shot.id; addShot(); }), button("✕", () => removeShot(shot.id), "delete-clip mtg-small", { title: "Supprimer ce plan" })), area, chips);
        }),
        !project.shots.length && button("＋ Premier plan", () => addShot(), "primary-button")];
}

/* 4. Voice */

const voices = { shots: "", list: null, ready: null, chosen: localStorage.getItem("montage-voice") || "" };

async function readVoices() {
    voices.ready = false;
    const data = await attempt(() => request("/elevenlabs?voices"));
    if (!data) return;
    Object.assign(voices, { ready: data.ready, list: data.voices });
    if (!data.voices.some((voice) => voice.id === voices.chosen)) voices.chosen = data.voices[0]?.id ?? "";
    drawSide();
}

function voicePanel() {
    const { project, plan } = editor, running = editor.busy, spokenShots = plan.shots.filter((shot) => shot.words.length);
    if (!spokenShots.length) return [help("Écris d’abord le texte à l’étape 3.")];
    if (voices.ready === null) readVoices();
    if (!spokenShots.some((shot) => shot.id === voices.shots)) voices.shots = "";
    const shots = voices.shots ? [voices.shots] : null;
    const text = voices.shots ? spokenShots.find((shot) => shot.id === voices.shots).words.map((word) => word.text).join(" ") : editor.script;
    const send = (file) => file && attempt(() => request(`/voice?id=${project.id}&shots=${voices.shots}`, file));
    const file = node("input", { type: "file", accept: "audio/*,.mp3,.wav,.m4a", hidden: true, onchange: () => send(file.files[0]) });
    const drop = button("Dépose ton .mp3 ici, ou clique pour le choisir", () => file.click(), "mtg-drop", { disabled: running,
        ondragover: (event) => { event.preventDefault(); drop.classList.add("over"); }, ondragleave: () => drop.classList.remove("over"),
        ondrop: (event) => { event.preventDefault(); drop.classList.remove("over"); send(event.dataTransfer.files[0]); } });
    const key = node("input", { class: "mtg-input", type: "password", autocomplete: "off", placeholder: "Ta clé API ElevenLabs", "aria-label": "Clé API ElevenLabs", data: { key: "elevenlabs" } });
    return [help("Les plans et les effets se calent tout seuls sur la voix. Un mot mal calé se corrige dans la timeline, avec la souris."),
        field("Enregistrer", picker("voice-shots", voices.shots, [["", "Tout le texte"], ...spokenShots.map((shot) => [shot.id, `Seulement ${shot.id} : ${shot.words.slice(0, 5).map((word) => word.text).join(" ")}`])],
            (value) => { voices.shots = value; drawSide(); })),
        node("div", { class: "mtg-item" }, node("b", {}, "Avec un fichier .mp3"), node("p", { class: "mtg-script" }, text), button("Copier le texte pour ElevenLabs", () => copy(text, "Texte copié.")), drop, file),
        node("div", { class: "mtg-item" }, node("b", {}, "Automatique, avec ElevenLabs"),
            voices.ready ? [field("Voix", picker("voice", voices.chosen, voices.list.map((voice) => [voice.id, voice.name]), (value) => { voices.chosen = value; localStorage.setItem("montage-voice", value); })),
                node("small", {}, `Coûte ${text.length} crédits ElevenLabs.`),
                button("Générer la voix", () => attempt(() => request("/speak", { id: project.id, shots, voice: voices.chosen })), "primary-button", { disabled: running || !voices.chosen })]
                : [node("small", {}, "La clé reste sur ton PC, dans le dossier du site."), key, button("Enregistrer la clé", async () => {
                    if (await attempt(() => request("/elevenlabs", { key: key.value }))) { voices.ready = null; drawSide(); }
                })]),
        node("div", { class: "mtg-item" }, node("b", {}, "Voix provisoire"), node("small", {}, "La voix de Windows lit le texte, pour régler le montage en attendant."),
            button("Lire avec Windows", () => attempt(() => request("/guide", { id: project.id, shots })), "zone-button mtg-small", { disabled: running }))];
}

/* 5. Pictures */

function picturesPanel() {
    const shot = projectShot(), planned = plannedShot(), { project } = editor;
    if (!shot || !planned) return [help("Choisis un plan dans la timeline.")];
    const clip = shot.clips[editor.clip], part = planned.clips[editor.clip], takes = Object.entries(project.takes);
    const edit = (change_, key) => changeShot(shot.id, (target) => change_(target.clips[editor.clip]), key && `${shot.id}-${editor.clip}-${key}`);
    const choose = (name) => changeShot(shot.id, (target) => { target.clips[editor.clip] = clipOf(name); });
    const now = () => round(sourceTime(part, player.time - planned.start), 3);
    const panels = [1, 2, 3].map((count) => button(["Une image", "En 2", "En 3"][count - 1], () => {
        editor.clip = 0;
        changeShot(shot.id, (target) => {
            const last = target.clips.at(-1);
            while (target.clips.length < count && last) target.clips.push(structuredClone(last));
            target.clips.splice(count);
        });
    }, "zone-button mtg-small", { "aria-pressed": String(Math.max(1, shot.clips.length) === count), disabled: !shot.clips.length }));
    return [help(part ? "Glisse l’image dans l’aperçu pour la cadrer." : `Choisis la prise de ${shot.id}.`),
        node("div", { class: "mtg-row" }, node("b", {}, shot.id), ...panels),
        shot.clips.length > 1 && node("div", { class: "mtg-row" }, ...shot.clips.map((_, index) => button(`Image ${index + 1}`, () => { editor.clip = index; drawSide(); }, "zone-button mtg-small", { "aria-pressed": String(index === editor.clip) }))),
        part && [
            field("Début dans la prise", slider("in", clip.follow ? part.in : clip.in ?? 0, [0, project.takes[clip.take].duration, .05], " s", (value) => {
                edit((target) => { target.in = value; delete target.follow; if (target.out <= value) target.out = value + .1; }, "in");
                seek(planned.start + .01, false);
            })),
            part.in > 0 && button("⏮ Depuis le début de la prise", () => trimStart(planned, -Infinity)),
            field("Fin dans la prise", slider("out", clip.out ?? project.takes[clip.take].duration, [0, project.takes[clip.take].duration, .05], " s", (value) => {
                edit((target) => { target.out = Math.max(value, part.in + .05); }, "out");
                seek(planned.start + planned.duration - .02, false);
            })),
            field("Vitesse", picker("speed", clip.speed ?? 1, [[1, "Normale"], [.75, "Un peu ralentie"], [.5, "Ralenti ×0,5"], [.45, "Ralenti ×0,45"], [.3, "Ralenti ×0,3"], ["fit", "Étalée sur tout le plan"]]
                .concat([1, .75, .5, .45, .3, "fit"].includes(clip.speed ?? 1) ? [] : [[clip.speed, `×${clip.speed}`]]), (value) => edit((target) => { target.speed = value === "fit" ? value : Number(value); }))),
            planned.words.length > 0 && field("Caler ce moment sur un mot", picker("sync", clip.word ?? "", [["", "Non"], ...planned.words.map((word, index) => [index, word.text])], (value) => {
                const at = now();
                edit((target) => { if (value === "") { delete target.word; delete target.at; } else Object.assign(target, { word: Number(value), at }); });
            })),
            help("Quand la prise est finie, sa dernière image reste affichée."),
            field("Zoom", slider("zoom", clip.zoom ?? 1, [1, 4, .05], "×", (value) => edit((target) => { target.zoom = value; }, "zoom"))),
            field("Luminosité", slider("bright", clip.bright ?? 1, [.7, 2, .05], "×", (value) => edit((target) => { target.bright = value; }, "bright"))),
            field("Cadrage", node("span", { class: "mtg-row" },
                button("Suivre : point ici", () => {
                    const time = now(), [x, y] = keyedPlace(part.keys, time);
                    edit((target) => setFrameKey(target, time, [round((x + part.width / 2) / part.source[0], 4), round((y + part.height / 2) / part.source[1], 4)], true));
                    toast("Avance dans le plan, puis glisse l’image : le cadre ira d’un point à l’autre.");
                }),
                (clip.keys?.length ?? 0) > 1 && button(`Cadre fixe (${clip.keys.length} points)`, () => edit((target) => { target.keys = [[0, ...target.keys[0].slice(1)]]; })))),
            field("Son du jeu", slider("volume", shot.volume ?? .25, [0, 1, .05], "", (value) => changeShot(shot.id, (target) => { target.volume = value; }, "volume"))),
            field(planned.words.length ? "Pause après la voix" : "Durée du plan", slider("after", planned.words.length ? pauseAfter(shot, project) : shot.seconds ?? 2, planned.words.length ? [0, 5, .05] : [.2, 10, .05], " s",
                (value) => changeShot(shot.id, (target) => { target[planned.words.length ? "after" : "seconds"] = value; }, "after"))),
        ],
        part && node("h3", {}, "Changer la prise"),
        node("div", { class: "mtg-grid small" }, ...takes.map(([name, take]) => node("button", { type: "button", class: "mtg-card", "aria-pressed": String(clip?.take === name), onclick: () => choose(name) },
            node("div", { class: "mtg-thumb" }, node("video", { src: `${fileUrl("proxy", take.file)}#t=${take.zero ?? 1}`, preload: "metadata", muted: true, tabIndex: -1 })), node("small", {}, take.label || name)))),
        !takes.length && help("Aucune prise pour l’instant : filme-les à l’étape 2.")];
}

/* 6. Effects */

const shotThrow = (shot) => {
    const index = editor.project.takes[shot.clips[0]?.take]?.throw;
    return Number.isInteger(index) && editor.project.throws[index] ? index : 0;
};

const newEffectId = (effects) => `e${Math.max(0, ...effects.map((effect) => Number(effect.id.slice(1)) || 0)) + 1}`;

function freeName(shot, base) {
    const names = new Set(shot.effects.map((effect) => effect.name));
    let name = base;
    for (let number = 2; names.has(name); number += 1) name = `${base}-${number}`;
    return name;
}

function addEffect(type) {
    const shot = projectShot(), planned = plannedShot(), { project } = editor;
    if (!shot) return;
    pause();
    const index = shotThrow(shot), item = project.throws[index], effects = project.shots.flatMap((other) => other.effects);
    const id = newEffectId(effects), name = freeName(shot, EFFECTS[type][1]);
    const details = {
        radar: { x: 274, y: 1420, size: 448 }, path: { points: [], color: "#ffffff", text: item?.label || "" },
        badge: { text: [item?.player, item?.team].filter(Boolean).join(", ") || "Badge" }, keys: { keys: editor.keys[index] ?? ["Left click"] },
        tag: { x: 540, y: 1240, text: item?.label || "Smoke", color: item?.color ?? "#ffffff" }, aim: { x: 540, y: 960, loupe: true },
        box: { x: 340, y: 700, w: 400, h: 500, color: "#f29423" }, zone: { points: [], color: "#8dd3f3" },
        number: { x: 540, y: 960, text: String(1 + shot.effects.filter((effect) => effect.type === "number").length), color: "#8dd3f3" },
        steps: { labels: ["", "", ""], active: 0 },
    }[type];
    const local = player.time - planned.start;
    changeShot(shot.id, (target) => target.effects.push({ id, type, name, ...details, from: local > .25 ? anchorAt(planned, player.time) : { t: 0 } }));
    editor.effectId = id;
    if (details.points) startDrawing(id);
}

function removeEffect(id) {
    change((project) => { for (const shot of project.shots) shot.effects = shot.effects.filter((effect) => effect.id !== id); });
    editor.effectId = null;
}

function effectsPanel() {
    const shot = projectShot(), planned = plannedShot();
    if (!shot || !planned) return [help("Choisis un plan dans la timeline.")];
    const effect = shot.effects.find((item) => item.id === editor.effectId);
    const earlier = editor.plan.effects.filter((item) => item.shot !== shot.id && item.start < planned.start && item.end > planned.start + .01);
    return [help("Place la barre de lecture au bon moment, ajoute un effet, puis glisse-le sur l’image."),
        node("div", { class: "mtg-palette" }, ...Object.entries(EFFECTS).map(([type, [label]]) => button(`＋ ${label}`, () => addEffect(type)))),
        node("h3", {}, `Effets de ${shot.id}`),
        node("div", { class: "mtg-row" }, ...[...earlier, ...shot.effects].map((item) => button(item.name, () => {
            const placed = editor.plan.effects.find((other) => other.id === item.id);
            pause();
            if (placed && !isShown(placed)) seek(Math.min(placed.end - .05, placed.start + .5));
            selectEffect(item.id);
        }, "zone-button mtg-small", { "aria-pressed": String(item.id === editor.effectId) }))),
        !shot.effects.length && !earlier.length && help("Aucun effet dans ce plan."),
        effect && effectFields(effect, planned)];
}

function effectFields(effect, planned) {
    const edit = (change_, key) => changeEffect(effect.id, change_, key && `${effect.id}-${key}`);
    const text = (key, label, value, read = (written) => written) => field(label, input(`${effect.id}-${key}`, value, (written) => edit((target) => { target[key] = read(written); }, key), { maxLength: 120 }));
    const moments = (side, label, first) => {
        const anchor = effect[side], known = anchor?.word !== undefined;
        const { shots } = editor.plan, later = side === "to" && effect.type !== "aim" ? shots.slice(shots.indexOf(planned) + 1) : [];
        const within = anchor && (known || anchor.t !== undefined), isOther = within && (anchor.shot || !known);
        const others = isOther ? [["t", anchor.shot ? `Pendant ${anchor.shot}` : `À ${anchor.t} s`]] : [];
        return field(label, picker(`${effect.id}-${side}`, !anchor ? "" : isOther ? "t" : within ? anchor.word : anchor.shot, [["", first], ...others,
            ...later.map(({ id }) => [id, `À la fin de ${id}`]), ...planned.words.map((word, index) => [index, `Sur « ${word.text} »${!isOther && index === anchor?.word && anchor.offset ? ` + ${anchor.offset} s` : ""}`])],
            (value) => value !== "t" && edit((target) => { if (value === "") delete target[side]; else target[side] = later.some(({ id }) => id === value) ? { shot: value } : { word: Number(value) }; })));
    };
    const list = (value) => value.split(",").map((item) => item.trim());
    const own = {
        tag: () => [text("text", "Texte", effect.text), checkbox("Suit le joueur : glisse-le à plusieurs moments", isFollowing(effect), (checked) => edit((target) => {
            if (checked) target.keys = [[round(Math.max(0, player.time - planned.start), 2), target.x, target.y]];
            else {
                [target.x, target.y] = target.keys[0].slice(1);
                delete target.keys;
            }
        }))],
        badge: () => [text("text", "Texte", effect.text)],
        number: () => [text("text", "Numéro", effect.text)],
        keys: () => [text("keys", "Touches, séparées par des virgules", effect.keys.join(", "), list), button("Remettre les touches du lancer", () => edit((target) => { target.keys = editor.keys[shotThrow(projectShot())] ?? target.keys; }))],
        steps: () => [text("labels", "Noms, séparés par des virgules", effect.labels.join(", "), list),
            field("Étape en cours", picker(`${effect.id}-active`, effect.active, effect.labels.map((_, index) => [index, index + 1]), (value) => edit((target) => { target.active = Number(value); })))],
        aim: () => [checkbox("Loupe", effect.loupe === true, (checked) => edit((target) => { target.loupe = checked; })),
            effect.loupe && field("Grossissement", slider(`${effect.id}-zoom`, effect.zoom ?? 2.8, [1.5, 6, .1], "×", (value) => edit((target) => { target.zoom = value; }, "zoom")))],
        radar: () => [field("Taille", slider(`${effect.id}-size`, effect.size ?? 448, [280, 900, 10], "", (value) => edit((target) => { target.size = value; }, "size"))),
            ...editor.project.throws.map((item, index) => checkbox(item.label || `Lancer ${index + 1}`, !effect.throws || effect.throws.includes(index), (checked) => edit((target) => {
                const shown = new Set(target.throws ?? editor.project.throws.map((_, other) => other));
                shown[checked ? "add" : "delete"](index);
                target.throws = [...shown].sort();
            })))],
        box: () => [checkbox("Rempli", effect.fill === true, (checked) => edit((target) => { target.fill = checked; }))],
        path: () => [text("text", "Badge au bout", effect.text ?? ""), button("Redessiner les points", () => startDrawing(effect.id))],
        zone: () => [button("Redessiner la zone", () => startDrawing(effect.id))],
    }[effect.type]?.() ?? [];
    return node("div", { class: "mtg-item selected" }, node("b", {}, `${planned.id} / ${effect.name}`), ...own.filter(Boolean),
        ["tag", "number", "box", "zone", "path"].includes(effect.type) && colors(effect.color, (color) => edit((target) => { target.color = color; })),
        moments("from", "Apparaît", "Au début"), moments("to", "Disparaît", "À la fin du plan"),
        button("Supprimer l’effet", () => removeEffect(effect.id), "delete-clip mtg-small"));
}

/* 7. Export */

function exportPanel() {
    const { project, plan } = editor, blocking = plan.notes.filter((note) => note.level === "error");
    const entry = (item, index) => {
        const views = (name) => field(PLATFORMS[name], input(`views-${index}-${name}`, item.views?.[name] ?? "", (value) => change((edited) => {
            edited.exports[index].views = { ...edited.exports[index].views, [name]: value === "" ? undefined : Number(value) };
        }, `views-${index}-${name}`), { type: "number", min: 0 }));
        return node("div", { class: "mtg-item" }, node("b", {}, `Version ${item.version}`), node("small", {}, `${item.seconds} s · ${dateOf(item.date)}`),
            node("video", { src: fileUrl("export", item.file), controls: true, preload: "none" }),
            node("div", { class: "mtg-row" }, button("Ouvrir le dossier", () => attempt(() => request("/open", { id: project.id, file: item.file }))),
                checkbox("En ligne", Boolean(item.online), (checked) => change((edited) => { edited.exports[index].online = checked ? new Date().toLocaleDateString("fr-FR") : undefined; }))),
            item.online && [node("small", {}, `Modèle : ${project.model || "aucun"}. Note les vues pour comparer tes modèles.`), node("div", { class: "mtg-row mtg-views" }, ...Object.keys(PLATFORMS).map(views))]);
    };
    const post = (name) => {
        const area = node("textarea", { class: "mtg-input", rows: 9, data: { key: `post-${name}` }, value: editor.posts[name], oninput: () => change((edited) => { edited.posts = { ...edited.posts, [name]: area.value }; }, `post-${name}`) });
        return node("details", { class: "mtg-item", open: filming.post === name, ontoggle: (event) => { if (event.target.open) filming.post = name; else if (filming.post === name) filming.post = null; } },
            node("summary", {}, PLATFORMS[name]), area, node("div", { class: "mtg-row" }, button("Copier", () => copy(area.value, `Texte ${PLATFORMS[name]} copié.`)),
                project.posts?.[name] && button("Régénérer", () => change((edited) => { delete edited.posts[name]; }))));
    };
    return [help("L’export prend environ 2 minutes. Chaque version est gardée."),
        blocking.length > 0 && help(`À régler avant : ${blocking.map((note) => `${note.shot ?? "montage"}, ${note.text}`).join(" ; ")}.`),
        button(`Exporter la version ${project.version}`, () => attempt(() => request("/export", { id: project.id })), "primary-button", { disabled: editor.busy || blocking.length > 0 }),
        node("h3", {}, "Textes à publier"), help("La première ligne sert de titre YouTube."), ...Object.keys(PLATFORMS).map(post),
        project.exports.length > 0 && node("h3", {}, "Versions"), ...project.exports.map(entry)];
}

/* Comments */

const clockOf = (seconds) => `${String(Math.floor(seconds / 60)).padStart(2, "0")}:${(seconds % 60).toFixed(1).padStart(4, "0")}`;

function pickTarget(target) {
    feedback.picking = false;
    feedback.draft = { text: "", ...feedback.draft, target, at: round(player.time, 1), to: null };
    $("frame").classList.remove("picking");
    showHint();
    drawSide();
    document.querySelector("[data-key=feedback]")?.focus();
}

function startPicking() {
    pause();
    feedback.picking = true;
    $("frame").classList.add("picking");
    showHint("Clique sur l’élément à commenter.", "Annuler", () => {
        feedback.picking = false;
        $("frame").classList.remove("picking");
        showHint();
    });
}

function saveComment() {
    const { draft } = feedback;
    if (!draft?.text.trim()) return toast("Écris ton retour.");
    change((project) => {
        const id = `r${Math.max(0, ...project.feedback.map((note) => Number(note.id.slice(1)) || 0)) + 1}`;
        project.feedback.push({ id, at: draft.at, to: draft.to, target: draft.target, text: draft.text.trim(), status: "open", version: project.version });
    });
    feedback.draft = null;
    drawSide();
    return undefined;
}

function drawFeedback() {
    const { draft } = feedback, notes = editor.project.feedback, open = notes.filter((note) => note.status === "open").length;
    const setStatus = (id, status) => change((project) => { project.feedback.find((note) => note.id === id).status = status; });
    const form = draft && node("div", { class: "mtg-item selected" },
        node("b", {}, draft.at === null ? "Toute la vidéo" : `[${clockOf(draft.at)}${draft.to ? ` → ${clockOf(draft.to)}` : ""}] ${draft.target}`),
        node("textarea", { class: "mtg-input", rows: 3, maxLength: 1000, data: { key: "feedback" }, value: draft.text, placeholder: "Par exemple : plus grande", oninput: (event) => { draft.text = event.target.value; },
            onkeydown: (event) => { if (event.key === "Enter" && event.ctrlKey) saveComment(); } }),
        node("div", { class: "mtg-row" }, button("Ajouter", saveComment, "primary-button mtg-small"),
            draft.at !== null && button("Jusqu’ici", () => { if (player.time > draft.at) draft.to = round(player.time, 1); drawSide(); }, "zone-button mtg-small", { title: "Avance la lecture, puis clique : le retour porte sur toute cette partie" }),
            button("Annuler", () => { feedback.draft = null; drawSide(); })));
    fill($("feedback"), node("div", { class: "mtg-row" }, node("h2", {}, "Retours"), node("span", { class: "mtg-space" }),
        button("Copier", () => copy(editor.feedback, "Retours copiés. Colle-les dans le chat."), "zone-button mtg-small", { disabled: !open })),
    form || node("div", { class: "mtg-row" }, button("＋ Sur un élément", startPicking, "primary-button mtg-small"),
        button("＋ Général", () => { feedback.draft = { text: "", target: null, at: null, to: null }; drawSide(); document.querySelector("[data-key=feedback]").focus(); })),
    ...notes.toReversed().map((note) => node("div", { class: `mtg-item mtg-note ${note.status}` },
        button(`${note.at === null ? "Général" : `[${clockOf(note.at)}${note.to ? ` → ${clockOf(note.to)}` : ""}]`} ${note.target ?? ""}`, () => { if (note.at !== null) { pause(); seek(note.at); selectShot(shotAt(player.time)?.id); } }, "mtg-link"),
        node("span", {}, note.text), node("div", { class: "mtg-row" }, node("small", {}, { open: "À corriger", fixed: "Corrigé, à valider", ok: "Validé" }[note.status]), node("span", { class: "mtg-space" }),
            note.status === "fixed" && [button("✓ Valider", () => setStatus(note.id, "ok")), button("Pas encore", () => setStatus(note.id, "open"))],
            note.status !== "fixed" && button("Supprimer", () => change((project) => { project.feedback = project.feedback.filter((other) => other.id !== note.id); }), "delete-clip mtg-small")))),
    !notes.length && !draft && help("Mets la vidéo en pause, clique sur un élément et écris ton retour. « Copier » prépare la liste pour le chat."));
}

/* Alerts */

function drawNotes() {
    if (editor.checked !== editor.plan && !player.playing && !pointer.dragging) {
        editor.warnings = overflowNotes();
        editor.checked = editor.plan;
    }
    const notes = [...editor.plan.notes, ...editor.warnings];
    fill($("notes"), node("h2", {}, "Alertes"), ...notes.map((note) => button([note.shot, note.text].filter(Boolean).join(" : "), () => {
        const shot = note.shot && plannedShot(note.shot);
        if (!shot) return;
        pause();
        seek(shot.start + .01);
        selectShot(shot.id);
    }, `mtg-link mtg-warning ${note.level}`)), !notes.length && help("Rien à signaler."));
}
