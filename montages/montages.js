"use strict";
// The Montage page: the list of montages, then the editor. Each change is saved at once, and the server answers with
// the timeline that the preview, the panels and the export all share (montage_project.plan).
const $ = (id) => document.getElementById(id);
const round = (value, digits) => Number(value.toFixed(digits));
const editor = { project: null, plan: null, shotId: null, effectId: null, clip: 0, step: "throws", undo: [], redo: [], job: null, busy: false, warnings: [] };
const pointer = { down: false, dragging: false, waiting: false };
const saving = { running: false, wanted: false, failed: false, lastKey: null, lastTime: 0 };
const STATUS_DELAY = 1500, UNDO_STEPS = 100;

function node(tag, properties = {}, ...children) {
    const element = document.createElement(tag);
    for (const [name, value] of Object.entries(properties)) {
        if (value === undefined || value === null) continue;
        if (name === "class") element.className = value;
        else if (name === "style") element.style.cssText = value;
        else if (name === "data") Object.assign(element.dataset, value);
        else if (name in element) element[name] = value;
        else element.setAttribute(name, value);
    }
    return fill(element, ...children);
}

// What an element contains, without the parts that do not apply.
function fill(element, ...children) {
    element.replaceChildren(...children.flat(2).filter((child) => child !== null && child !== undefined && child !== false));
    return element;
}

function shape(tag, attributes, parent) {
    const element = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (const [name, value] of Object.entries(attributes)) element.setAttribute(name, value);
    parent.append(element);
    return element;
}

const button = (text, onclick, className = "zone-button mtg-small", properties = {}) => node("button", { type: "button", class: className, onclick, ...properties }, text);

// Follows the pointer until it is released: move(dx, dy), then end(dx, dy, moved).
function dragPointer(event, move, end) {
    if (event.button) return;
    event.preventDefault();
    document.activeElement?.blur?.();
    const { clientX, clientY } = event;
    let moved = false, dx = 0, dy = 0;
    pointer.dragging = true;
    const onMove = (next) => {
        [dx, dy] = [next.clientX - clientX, next.clientY - clientY];
        moved ||= Math.hypot(dx, dy) > 4;
        if (moved) move(dx, dy);
    };
    const onEnd = () => {
        for (const name of ["pointermove", "pointerup", "pointercancel"]) removeEventListener(name, name === "pointermove" ? onMove : onEnd);
        pointer.dragging = false;
        end(dx, dy, moved);
    };
    addEventListener("pointermove", onMove);
    addEventListener("pointerup", onEnd);
    addEventListener("pointercancel", onEnd);
}

let toastTimer;
function toast(text) {
    $("toast").textContent = text;
    $("toast").hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { $("toast").hidden = true; }, 6000);
}

async function request(path, payload) {
    const response = await fetch(`/api/montages${path}`, payload === undefined ? {} : payload instanceof Blob ? { method: "POST", body: payload }
        : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
    const data = await response.json().catch(() => ({ error: "Le site ne répond pas. Relance-le, puis recharge la page." }));
    if (!response.ok || data.error) throw new Error(data.error || "Une erreur est survenue.");
    return data;
}

// An action of a button: its error is shown, and the job it starts is followed.
async function attempt(action) {
    try {
        const result = await action();
        if (result?.job) await readStatus();
        return result;
    } catch (error) {
        toast(error.message);
        return null;
    }
}

/* Changes */

function adopt(data, whole) {
    if (whole) {
        // What was changed elsewhere can be undone here too.
        if (editor.project !== data.project) editor.undo.push(JSON.stringify(editor.project));
        editor.project = data.project;
    }
    else Object.assign(editor.project, { rev: data.project.rev, updated: data.project.updated });
    for (const key of ["plan", "script", "feedback", "posts", "keys"]) editor[key] = data[key];
    if (!editor.plan.shots.some((shot) => shot.id === editor.shotId)) editor.shotId = shotAt(player.time)?.id ?? null;
    refresh();
}

function change(edit, key = null) {
    // One step to undo for a whole sentence typed in a field.
    const now = Date.now();
    if (!key || key !== saving.lastKey || now - saving.lastTime > 1500) {
        editor.undo.push(JSON.stringify(editor.project));
        editor.undo.splice(0, editor.undo.length - UNDO_STEPS);
    }
    Object.assign(saving, { lastKey: key, lastTime: now });
    editor.redo = [];
    edit(editor.project);
    save();
}

function changeEffect(id, edit, key) {
    change((project) => {
        const effect = project.shots.flatMap((shot) => shot.effects).find((item) => item.id === id);
        if (effect) edit(effect);
    }, key);
}

function changeShot(id, edit, key) {
    change((project) => {
        const shot = project.shots.find((item) => item.id === id);
        if (shot) edit(shot);
    }, key);
}

// The takes, the exports and the comments are not part of what is undone.
function restore(from, to) {
    if (!from.length) return;
    const current = editor.project;
    to.push(JSON.stringify(current));
    editor.project = { ...JSON.parse(from.pop()), rev: current.rev, version: current.version, takes: current.takes, exports: current.exports,
        feedback: current.feedback, nextId: current.nextId };
    saving.lastKey = null;
    save();
}

async function save() {
    saving.wanted = true;
    if (saving.running) return;
    saving.running = true;
    $("saved").textContent = "Enregistrement…";
    try {
        while (saving.wanted) {
            saving.wanted = false;
            const data = await request("/save", { project: editor.project });
            if (data.stale) {
                saving.wanted = false;
                adopt(data, true);
                toast("Ce montage vient d’être modifié ailleurs : la page l’a rechargé.");
            } else if (saving.wanted) editor.project.rev = data.project.rev;
            else adopt(data);
        }
        $("saved").textContent = "Enregistré";
    } catch (error) {
        $("saved").textContent = "Pas enregistré";
        toast(error.message);
    } finally {
        saving.running = false;
    }
}

/* Display */

// Nothing is rebuilt under the pointer: a click would be lost.
function refresh() {
    if (pointer.dragging) {
        pointer.waiting = true;
        return;
    }
    if (editor.seekTo) {
        const shot = editor.plan.shots.find((item) => item.id === editor.seekTo);
        if (shot) player.time = shot.start + .01;
        editor.seekTo = null;
    }
    // A change made during the playback is drawn once it stops (pause): until then the stage would show the old one.
    if (!player.playing) drawStage();
    else player.outdated = true;
    if (pointer.down) {
        pointer.waiting = true;
        return;
    }
    pointer.waiting = false;
    if (document.activeElement !== $("name")) $("name").value = editor.project.name;
    $("undo").disabled = !editor.undo.length;
    $("redo").disabled = !editor.redo.length;
    drawTimeline();
    drawSide();
}

// The panels are redrawn around the field being typed in.
function drawSide() {
    const active = document.activeElement, key = active?.dataset?.key, scroll = [$("panel").scrollTop, $("feedback").parentElement.scrollTop];
    const selection = key && "selectionStart" in active ? [active.selectionStart, active.selectionEnd] : null;
    drawSteps();
    drawPanel();
    drawFeedback();
    drawNotes();
    $("panel").scrollTop = scroll[0];
    $("feedback").parentElement.scrollTop = scroll[1];
    const field = key && document.querySelector(`[data-key="${key}"]`);
    if (!field) return;
    field.focus({ preventScroll: true });
    if (selection && selection[0] !== null) field.setSelectionRange(...selection);
}

function selectShot(id) {
    if (!id) return;
    if (editor.shotId !== id) editor.clip = 0;
    editor.shotId = id;
    if (editor.effectId && editor.plan.effects.find((effect) => effect.id === editor.effectId)?.shot !== id) editor.effectId = null;
    drawHandles();
    drawTimeline();
    drawSide();
}

function selectEffect(id) {
    editor.effectId = id;
    const effect = editor.plan.effects.find((item) => item.id === id);
    if (effect) {
        editor.shotId = effect.shot;
        editor.step = "effects";
    }
    drawHandles();
    if (!pointer.down) drawTimeline();
    drawSide();
}

function showStep(step) {
    editor.step = step;
    $("panel").scrollTop = 0;
    drawSide();
    document.querySelector(`#panel [data-shot="${editor.shotId}"]`)?.scrollIntoView({ block: "nearest" });
}

/* Jobs of the server: filming, voice, export */

let statusTimer;
async function readStatus() {
    clearTimeout(statusTimer);
    const id = editor.project?.id;
    if (!id) return;
    try {
        const status = await request(`/status?id=${id}`);
        if (id !== editor.project?.id) return;
        const before = editor.job, { job } = status, mine = job.montage === id;
        const changed = before?.state !== job.state || before?.message !== job.message || before?.id !== job.id || editor.busy !== status.busy;
        editor.job = job;
        editor.busy = status.busy;
        if (status.rev !== editor.project.rev && !saving.running) {
            adopt(await request(`/project?id=${id}`), true);
        } else if (changed && !pointer.down && !pointer.dragging) drawSide();
        if (changed) drawJob();
        if (mine && before?.id === job.id && before.state === "running" && job.state === "complete") finishJob(job);
        if (mine && before?.id === job.id && before.state === "running" && job.state === "error") toast(job.error);
    } catch {
        // The next reading will tell.
    }
    statusTimer = setTimeout(readStatus, STATUS_DELAY);
}

function finishJob(job) {
    if (job.task === "voice") {
        const missing = job.result?.missing ?? [];
        toast(missing.length ? `Voix calée, sauf ${missing.join(", ")} : ce texte n’est pas dans l’enregistrement.` : "La voix est calée mot par mot.");
    } else if (job.task === "film") toast(`${job.result.takes.length} ${job.result.takes.length > 1 ? "prises filmées" : "prise filmée"}.`);
    else if (job.task === "export") toast("La vidéo est prête, dans l’étape Export.");
}

function drawJob() {
    const { job } = editor, running = job?.state === "running";
    $("job").hidden = !running;
    if (!running) return;
    const stop = job.controllable && button("Arrêter", async () => {
        const response = await fetch("/api/job-control", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ jobId: job.id, action: "cancel" }) });
        toast(response.ok ? "Arrêt demandé." : "Ce traitement n’est plus actif.");
    });
    fill($("job"), node("span", { class: "mtg-spinner" }), node("b", {}, job.montage === editor.project.id ? job.phase : "Autre traitement en cours"),
        node("span", {}, job.message), stop);
}

/* Home */

const dateOf = (value) => new Date(value).toLocaleString("fr-FR", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
let chosenModel = "";

async function showHome() {
    if (editor.project) {
        pause();
        stopDrawing();
        forgetPictures();
        player.buffers.clear();
    }
    clearTimeout(statusTimer);
    editor.project = null;
    $("editor").hidden = true;
    $("home").hidden = false;
    parent.utilityNavigation?.updateMontage("");
    const data = await attempt(() => request(""));
    if (!data) return;
    const picture = (item) => item.picture ? node("video", { src: `/montages/files/${item.id}/proxy/${encodeURIComponent(item.picture)}#t=2`, preload: "metadata", muted: true, tabIndex: -1 }) : node("div", { class: "mtg-blank" });
    const models = [{ id: "", name: "Vide", shots: 0 }, ...data.montages.filter((item) => item.template)];
    const drawModels = () => $("models").replaceChildren(...models.map((item) => node("div", { class: "mtg-card-box" },
        node("button", { type: "button", class: "mtg-card", role: "radio", "aria-checked": String(item.id === chosenModel), onclick: () => { chosenModel = item.id; drawModels(); $("new-name").focus(); } },
            picture(item), node("b", {}, item.name), node("small", {}, item.id ? `${item.shots} plans` : "Je pars de zéro")),
        item.id && node("div", { class: "mtg-row" }, button("Modifier", () => openMontage(item.id)), deleteButton(item)))));
    drawModels();
    const montages = data.montages.filter((item) => !item.template);
    $("montages").replaceChildren(...montages.map((item) => node("div", { class: "mtg-card-box" },
        node("button", { type: "button", class: "mtg-card", onclick: () => openMontage(item.id) }, picture(item), node("b", {}, item.name),
            node("small", {}, `${item.shots} plans · ${dateOf(item.updated)}`),
            item.open > 0 && node("small", { class: "mtg-alert" }, `${item.open} ${item.open > 1 ? "retours" : "retour"} à traiter`)),
        node("div", { class: "mtg-row" }, deleteButton(item)))));
    if (!montages.length) $("montages").append(node("p", { class: "mtg-muted" }, "Aucun montage pour l’instant."));
    drawOnline(montages);
}

// The second click deletes.
function deleteButton(item) {
    return button("Supprimer", async (event) => {
        const target = event.currentTarget;
        if (!target.classList.contains("sure")) {
            target.classList.add("sure");
            target.textContent = "Supprimer pour de bon ?";
            return;
        }
        if (await attempt(() => request("/delete", { id: item.id }))) showHome();
    }, "delete-clip mtg-small");
}

function drawOnline(montages) {
    const rows = montages.flatMap((item) => item.exports.filter((entry) => entry.online).map((entry) => ({ ...entry, item })));
    const total = (entry) => Object.values(entry.views ?? {}).reduce((sum, value) => sum + (value || 0), 0);
    $("online").hidden = !rows.length;
    $("online-table").replaceChildren(node("tr", {}, ...["Vidéo", "Modèle", "En ligne le", "TikTok", "Instagram", "YouTube", "Total"].map((title) => node("th", {}, title))),
        ...rows.sort((a, b) => total(b) - total(a)).map((entry) => node("tr", {}, ...[entry.item.name, entry.item.model || "Sans modèle", entry.online,
            ...["tiktok", "instagram", "youtube"].map((name) => entry.views?.[name]?.toLocaleString("fr-FR") ?? "–"), total(entry).toLocaleString("fr-FR")].map((value) => node("td", {}, value)))));
}

async function openMontage(id) {
    const data = await attempt(() => request(`/project?id=${encodeURIComponent(id)}`));
    if (!data) {
        if (!editor.project) showHome();
        return;
    }
    forgetPictures();
    player.buffers.clear();
    player.time = 0;
    Object.assign(editor, { project: data.project, undo: [], redo: [], shotId: null, effectId: null, clip: 0, job: data.job, busy: data.busy,
        step: data.project.throws.length ? "text" : "throws" });
    Object.assign(feedback, { picking: false, draft: null });
    $("home").hidden = true;
    $("editor").hidden = false;
    $("saved").textContent = "Enregistré";
    fitFrame();
    adopt(data, true);
    selectShot(data.project.shots[0]?.id);
    parent.utilityNavigation?.updateMontage(id);
    drawJob();
    readStatus();
}

// Called by the app when the address changes without reloading the page.
window.restoreMontageAddress = () => {
    const id = new URLSearchParams(parent === window ? location.search : parent.location.search).get("montage");
    if (id && id !== editor.project?.id) openMontage(id);
    else if (!id && (editor.project || $("home").hidden)) showHome();
};

/* Events */

$("new-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const data = await attempt(() => request("/create", { name: $("new-name").value, source: chosenModel || null }));
    if (!data) return;
    $("new-name").value = "";
    openMontage(data.project.id);
});
$("home-button").addEventListener("click", showHome);
$("name").addEventListener("input", () => change((project) => { project.name = $("name").value.trim() || project.name; }, "name"));
$("undo").addEventListener("click", () => restore(editor.undo, editor.redo));
$("redo").addEventListener("click", () => restore(editor.redo, editor.undo));
$("duplicate").addEventListener("click", async () => {
    const data = await attempt(() => request("/create", { name: `${editor.project.name} copie`, source: editor.project.id }));
    if (data) openMontage(data.project.id);
});
$("as-model").addEventListener("click", async () => {
    const data = await attempt(() => request("/create", { name: editor.project.name, source: editor.project.id, template: true }));
    if (data) toast(`Modèle « ${data.project.name} » enregistré. Il est proposé pour chaque nouveau montage.`);
});
$("play").addEventListener("click", () => player.playing ? pause() : play());
for (const [id, step] of [["previous", -1], ["next", 1]]) {
    $(id).addEventListener("click", () => {
        pause();
        const { shots } = editor.plan, shot = shots[Math.max(0, Math.min(shots.length - 1, shots.indexOf(shotAt(player.time)) + step))];
        if (!shot) return;
        seek(shot.start + .01);
        selectShot(shot.id);
    });
}
$("areas").addEventListener("change", showAreas);
const setLoop = (loop) => $("loop").setAttribute("aria-pressed", String(player.loop = loop));
setLoop(localStorage.getItem("montage-loop") === "true");
$("loop").addEventListener("click", () => {
    setLoop(!player.loop);
    localStorage.setItem("montage-loop", player.loop);
});
$("fill-shot").addEventListener("click", () => {
    pause();
    selectShot(shotAt(player.time).id);
    const { throws, takes } = editor.project;
    showStep(Object.keys(takes).length ? "pictures" : throws.length ? "film" : "throws");
});
$("split").addEventListener("click", splitShot);
$("freeze").addEventListener("click", freezeShot);
$("add-shot").addEventListener("click", () => addShot());
$("remove-shot").addEventListener("click", () => removeShot());
$("zoom").addEventListener("input", () => {
    timeline.scale = Number($("zoom").value);
    drawTimeline();
    movePlayhead(true);
});
$("frame").addEventListener("pointerdown", pointerOnFrame);
new ResizeObserver(() => { if (editor.project) { fitFrame(); drawHandles(); } }).observe($("screen"));

addEventListener("pointerdown", () => { pointer.down = true; }, true);
for (const name of ["pointerup", "pointercancel"]) {
    addEventListener(name, () => {
        pointer.down = false;
        // After the click that this release is about to send.
        setTimeout(() => { if (pointer.waiting && editor.project && !pointer.down) refresh(); }, 30);
    });
}
addEventListener("visibilitychange", () => { if (document.hidden && editor.project) pause(); });
addEventListener("keydown", (event) => {
    if (!editor.project || $("library").open) return;
    const typing = event.target.closest("input:not([type=range], [type=checkbox]), textarea, select");
    const key = event.key.toLowerCase();
    if (event.ctrlKey && (key === "z" || key === "y") && !typing) {
        event.preventDefault();
        $(key === "y" || event.shiftKey ? "redo" : "undo").click();
    } else if (event.ctrlKey && (key === "c" || key === "v") && !typing && !String(getSelection())) {
        event.preventDefault();
        if (key === "c") copySelection();
        else pasteSelection();
    } else if (!typing && !event.ctrlKey && !event.altKey) {
        const action = { " ": () => $("play").click(), c: splitShot, f: freezeShot, arrowleft: () => seek(player.time - 1 / 30), arrowright: () => seek(player.time + 1 / 30),
            delete: () => { if (editor.effectId) removeEffect(editor.effectId); else removeShot(); } }[key];
        if (!action || (key === " " && event.target.closest("button"))) return;
        event.preventDefault();
        action();
    }
});

restoreMontageAddress();
