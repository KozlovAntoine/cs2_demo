"use strict";
// The timeline: the shots, the words of the voice and the effects, all moved with the mouse.
const timeline = { scale: 48 };
const EFFECT_COLORS = { radar: "#8dd3f3", path: "#ffffff", badge: "#8dd3f3", tag: "#ffffff", keys: "#f4f6f8", steps: "#7fe08a",
    aim: "#8dd3f3", box: "#f29423", zone: "#8dd3f3", number: "#8dd3f3", banner: "#f7df88" };
const LANE = 20;

function timeBlock(className, start, length, ...content) {
    return node("div", { class: className, style: `left:${start * timeline.scale}px;width:${Math.max(3, length * timeline.scale)}px` }, ...content);
}

// The last shot stays a moment after the voice, unless its pause is set.
const pauseAfter = (shot, project) => shot.after ?? (shot === project.shots.at(-1) ? .7 : 0);

function shotBlock(shot, index) {
    const alert = editor.plan.notes.find((note) => note.shot === shot.id && note.level !== "info");
    const text = shot.words.map((word) => word.text).join(" ");
    const edge = node("i", { title: "Allonger ou raccourcir" });
    const opening = node("i", { class: "start", title: "Commencer la prise plus tôt ou plus tard" });
    const element = timeBlock("mtg-shot", shot.start, shot.duration, node("b", {}, shot.id), node("span", {}, text || "sans texte"), edge);
    if (shot.clips.length) {
        const frozen = Math.min(...shot.clips.map((clip) => clip.frozen - clip.wait));
        if (frozen > .1) element.append(node("em", { style: `width:${frozen * timeline.scale}px`, title: "Image figée" }, "❄"));
        element.append(opening);
    }
    element.title = [shot.id, text, alert?.text].filter(Boolean).join(" · ");
    element.classList.toggle("selected", shot.id === editor.shotId);
    element.classList.toggle("alert", Boolean(alert));
    element.addEventListener("pointerdown", (event) => moveShot(event, element, index));
    opening.addEventListener("pointerdown", (event) => {
        event.stopPropagation();
        dragPointer(event, (dx) => {
            if (shot.words.length) return;
            const moved = startRoom(shot, dx / timeline.scale) * timeline.scale;
            element.style.left = `${shot.start * timeline.scale + moved}px`;
            element.style.width = `${shot.duration * timeline.scale - moved}px`;
        }, (dx, dy, moved) => moved && trimStart(shot, dx / timeline.scale));
    });
    edge.addEventListener("pointerdown", (event) => {
        event.stopPropagation();
        dragPointer(event, (dx) => { element.style.width = `${Math.max(6, shot.duration * timeline.scale + dx)}px`; }, (dx, dy, moved) => moved && change((project) => {
            const target = project.shots[index], seconds = dx / timeline.scale;
            if (shot.words.length) target.after = Math.max(0, round(pauseAfter(target, project) + seconds, 2));
            else target.seconds = Math.max(.1, round(shot.duration + seconds, 2));
        }));
    });
    return element;
}

// How far the pictures of a shot can start later (or earlier, below zero).
function startRoom({ clips, duration }, seconds) {
    const earliest = -Math.min(...clips.map((clip) => clip.in / clip.speed));
    const latest = Math.min(duration - .1, ...clips.map((clip) => (clip.out - clip.in) / clip.speed - .05));
    return Math.max(earliest, Math.min(latest, seconds));
}

// Starts the pictures of a shot later or earlier. Without a voice to time it, the shot ends on the same picture.
function trimStart(shot, seconds) {
    const moved = startRoom(shot, seconds);
    change((project) => {
        const target = project.shots.find((item) => item.id === shot.id);
        target.clips.forEach((clip, index) => {
            const planned = shot.clips[index];
            clip.in = round(Math.max(0, (clip.follow ? planned.in : clip.in ?? 0) + moved * planned.speed), 3);
            delete clip.follow;
        });
        if (shot.words.length) return;
        target.seconds = round(shot.duration - moved, 2);
        const ends = project.shots.flatMap((item) => item.effects.map((effect) => effect.to)
            .filter((to) => to && (to.shot ?? item.id) === target.id));
        for (const anchor of [...target.effects.map((effect) => effect.from), ...ends]) {
            if (anchor?.t) anchor.t = Math.max(0, round(anchor.t - moved, 2));
        }
        for (const effect of target.effects) {
            if (isFollowing(effect)) effect.keys = effect.keys.map(([at, ...place]) => [round(at - moved, 2), ...place]);
        }
    });
    Object.assign(editor, { shotId: shot.id, seekTo: shot.id });
}

function wordBlock(shot, shotIndex, word, index) {
    const element = timeBlock("mtg-word", word.start, word.end - word.start, word.text);
    element.title = `${word.text} · ${shot.exact ? "glisse pour corriger la synchro" : "moment estimé, sans enregistrement"}`;
    element.classList.toggle("accent", word.accent);
    element.classList.toggle("estimated", !shot.exact);
    element.addEventListener("pointerdown", (event) => dragPointer(event, (dx) => {
        if (shot.exact) element.style.translate = `${dx}px`;
    }, (dx, dy, moved) => {
        if (!moved) {
            pause();
            seek(word.start);
            selectShot(shot.id);
        } else if (shot.exact) change((project) => moveWord(project.shots[shotIndex].voice.words, index, dx / timeline.scale));
    }));
    return element;
}

function effectBlock(effect, lane) {
    const element = timeBlock("mtg-effect", effect.start, effect.end - effect.start, effect.name);
    element.title = effect.tag;
    element.style.top = `${lane * LANE}px`;
    element.style.setProperty("--tint", effect.color || EFFECT_COLORS[effect.type]);
    element.classList.toggle("selected", effect.id === editor.effectId);
    element.addEventListener("pointerdown", (event) => resizeEffect(event, element, effect));
    return element;
}

function drawTimeline() {
    const { plan } = editor, { scale } = timeline, left = $("tracks").scrollLeft;
    const step = scale > 130 ? .5 : scale > 55 ? 1 : scale > 30 ? 2 : 5;
    const ruler = node("div", { class: "mtg-ruler" }, ...Array.from({ length: Math.floor(plan.total / step) + 1 }, (_, index) =>
        timeBlock("mtg-tick", index * step, step, `${index * step} s`)));
    const shots = node("div", { class: "mtg-track mtg-shots" }, ...plan.shots.map(shotBlock));
    const words = node("div", { class: "mtg-track mtg-words" }, ...plan.shots.flatMap((shot, shotIndex) =>
        shot.words.map((word, index) => wordBlock(shot, shotIndex, word, index))));
    const effects = node("div", { class: "mtg-track mtg-effects" }), lanes = [];
    for (const effect of [...plan.effects].sort((a, b) => a.start - b.start)) {
        let lane = lanes.findIndex((end) => end <= effect.start + .001);
        if (lane < 0) lane = lanes.length;
        lanes[lane] = effect.end;
        effects.append(effectBlock(effect, lane));
    }
    effects.style.height = `${Math.max(1, lanes.length) * LANE + 4}px`;
    const content = node("div", { class: "mtg-content", style: `width:${plan.total * scale + 60}px` }, ruler, shots, words, effects,
        node("div", { id: "playhead", class: "mtg-playhead" }));
    ruler.addEventListener("pointerdown", (event) => {
        pause();
        const origin = content.getBoundingClientRect().left;
        seek((event.clientX - origin) / scale, false);
        dragPointer(event, (dx) => seek((event.clientX + dx - origin) / scale, false), () => selectShot(shotAt(player.time)?.id));
    });
    $("tracks").replaceChildren(content);
    $("tracks").scrollLeft = left;
    movePlayhead(false);
}

function movePlayhead(follow) {
    const head = $("playhead"), tracks = $("tracks");
    if (!head) return;
    const x = player.time * timeline.scale;
    head.style.transform = `translateX(${x}px)`;
    if (follow && (x < tracks.scrollLeft || x > tracks.scrollLeft + tracks.clientWidth - 40)) tracks.scrollLeft = x - 80;
}

function moveShot(event, element, index) {
    const { shots } = editor.plan, middle = (shot) => shot.start + shot.duration / 2;
    dragPointer(event, (dx) => {
        element.style.translate = `${dx}px`;
        element.classList.add("moving");
    }, (dx, dy, moved) => {
        element.classList.remove("moving");
        element.style.translate = "";
        if (!moved) {
            pause();
            seek(shots[index].start + .01);
            editor.effectId = null;
            selectShot(shots[index].id);
            return;
        }
        const target = shots.filter((shot, other) => other !== index && middle(shot) < middle(shots[index]) + dx / timeline.scale).length;
        if (target !== index) change((project) => {
            project.shots.splice(target, 0, ...project.shots.splice(index, 1));
            keepStarts(project);
        });
    });
}

// A word moves between its neighbours, which make room for it.
function moveWord(words, index, seconds) {
    const [start, end] = words[index], before = words[index - 1], after = words[index + 1];
    const from = Math.max(before ? before[0] + .05 : 0, Math.min(after ? after[1] - .1 : Infinity, start + seconds));
    const to = Math.max(from + .05, Math.min(after ? after[1] - .05 : Infinity, end + seconds));
    words[index] = [round(from, 3), round(to, 3)];
    if (before) before[1] = Math.min(before[1], words[index][0]);
    if (after) after[0] = Math.max(after[0], words[index][1]);
}

// A moment of a shot, hung on its words so that a new recording moves it too.
function anchorAt(shot, time) {
    const near = shot.words.findIndex((word) => Math.abs(word.start - time) < .09);
    if (near >= 0) return { word: near };
    const before = shot.words.findLastIndex((word) => word.start < time);
    if (before < 0) return { t: Math.max(0, round(time - shot.start, 2)) };
    return { word: before, offset: round(time - shot.words[before].start, 2) };
}

// The end of an effect of the shot home, for its "to": nothing when it lasts as long as its shot.
function endAt(home, time, type) {
    const { shots } = editor.plan, first = shots.indexOf(home);
    const shot = type === "aim" ? home : shots.find((item, index) => index >= first && time <= item.start + item.duration + .06) ?? shots.at(-1);
    const whole = time > shot.start + shot.duration - .06;
    if (shot === home) return whole ? undefined : anchorAt(shot, time);
    return { shot: shot.id, ...(whole ? {} : anchorAt(shot, time)) };
}

function setEnd(effect, to) {
    if (to) effect.to = to;
    else delete effect.to;
}

// The effects that lasted past a cut go on in the second part of their shot. Call it before adding that part.
function continueEffects(project, first, second, cut, moved) {
    for (const effect of project.shots.flatMap((shot) => shot.effects)) {
        const planned = editor.plan.effects.find((item) => item.id === effect.id);
        if (!planned || planned.end <= cut || (effect.to?.shot ?? planned.shot) !== first.id) continue;
        const whole = effect.to?.word === undefined && effect.to?.t === undefined;
        setEnd(effect, planned.type === "aim" ? undefined : { shot: second.id, ...(whole ? {} : moved(effect.to, planned.end)) });
    }
}

function resizeEffect(event, element, effect) {
    const box = element.getBoundingClientRect(), { scale } = timeline, edge = Math.min(8, box.width / 4);
    // The banner keeps the length of its video: it only moves.
    const side = effect.type === "banner" ? "both" : event.clientX < box.left + edge ? "from" : event.clientX > box.right - edge ? "to" : "both";
    const shot = plannedShot(effect.shot);
    dragPointer(event, (dx) => {
        if (side !== "to") element.style.left = `${effect.start * scale + dx}px`;
        if (side !== "both") element.style.width = `${Math.max(4, (effect.end - effect.start) * scale + (side === "to" ? dx : -dx))}px`;
    }, (dx, dy, moved) => {
        if (!moved) {
            pause();
            if (!isShown(effect)) seek(Math.min(effect.end - .05, effect.start + .4));
            selectEffect(effect.id);
            return;
        }
        const seconds = dx / scale, start = Math.max(0, effect.start + (side === "to" ? 0 : seconds));
        // An effect belongs to the shot it starts in.
        const home = side === "to" ? shot : shotAt(start + .06);
        change((project) => {
            const [from, to] = [shot, home].map(({ id }) => project.shots.find((item) => item.id === id));
            const target = from.effects.find((item) => item.id === effect.id);
            if (side !== "to") target.from = anchorAt(home, Math.max(home.start, start));
            if (effect.type !== "banner" && (side !== "from" || home !== shot)) setEnd(target, endAt(home, effect.end + (side === "from" ? 0 : seconds), effect.type));
            if (home === shot) return;
            from.effects.splice(from.effects.indexOf(target), 1);
            target.name = freeName(to, target.name);
            if (isFollowing(target)) target.keys = target.keys.map(([at, ...place]) => [round(at + shot.start - home.start, 2), ...place]);
            to.effects.push(target);
        });
        if (editor.effectId === effect.id) editor.shotId = home.id;
    });
}

// The text of a shot in two: the words before a number, and the others.
function splitText(text, word) {
    const tokens = text.match(/\||\n|[^\s|]+/g) ?? [];
    let count = 0;
    const cut = tokens.findIndex((token) => token !== "|" && token !== "\n" && (count += 1) > word);
    const join = (part) => part.join(" ").replace(/^[\s|]+|[\s|]+$/g, "");
    return [join(tokens.slice(0, cut)), join(tokens.slice(cut))];
}

// Cuts the shot under the playhead: its words, its voice, its pictures and its effects are shared out.
function splitShot() {
    const shot = shotAt(player.time);
    if (!shot) return;
    const index = editor.plan.shots.indexOf(shot), time = player.time, local = time - shot.start;
    const word = shot.words.findIndex((item) => item.start >= time - .05);
    if (local < .1 || shot.duration - local < .1 || (shot.words.length && word < 1)) {
        toast(shot.words.length ? "Place d’abord la barre de lecture entre deux mots du plan." : "Place d’abord la barre de lecture au milieu d’un plan.");
        return;
    }
    const starts = new Map(editor.plan.effects.map((effect) => [effect.id, effect.start]));
    const isAfter = (effect) => starts.get(effect.id) >= time - .03;
    change((project) => {
        const first = project.shots[index], second = structuredClone(first);
        second.id = newShotId(project);
        if (shot.words.length) {
            [first.text, second.text] = splitText(first.text, word);
            for (const [part, keep] of [[first, [0, word]], [second, [word]]]) {
                if (part.voice) Object.assign(part.voice, { said: part.voice.said.slice(...keep), words: part.voice.words.slice(...keep) });
            }
            delete first.after;
        } else {
            first.seconds = round(local, 2);
            second.seconds = round(shot.duration - local, 2);
        }
        shot.clips.forEach((planned, number) => {
            const moment = sourceTime(planned, local), [before, after] = [first.clips[number], second.clips[number]];
            after.in = round(Math.min(moment, planned.out - .05), 3);
            // The second part goes on from the last picture of the first, which lasts as long as its voice.
            if (before.speed === "fit") before.out = round(Math.max(moment, planned.in + .05), 3);
            else after.follow = true;
            if (before.word >= word) delete before.word;
            if (after.word >= word) after.word -= word;
            else delete after.word;
        });
        first.effects = first.effects.filter((effect) => !isAfter(effect));
        second.effects = second.effects.filter(isAfter);
        continueEffects(project, first, second, time + .03, (to, end) => to.word >= word
            ? { ...to, word: to.word - word } : { t: Math.max(0, round(end - time, 2)) });
        for (const effect of second.effects) {
            for (const anchor of [effect.from, effect.to]) {
                if (anchor?.shot) continue;
                if (anchor?.word !== undefined) anchor.word = Math.max(0, anchor.word - word);
                else if (anchor) anchor.t = Math.max(0, round(anchor.t - local, 2));
            }
            if (isFollowing(effect)) effect.keys = effect.keys.map(([at, ...place]) => [round(at - local, 2), ...place]);
        }
        project.shots.splice(index + 1, 0, second);
    });
}

// Stops the picture under the playhead while the voice goes on, and puts the rest of the take in a new shot.
function freezeShot() {
    const shot = shotAt(player.time);
    if (!shot?.clips.length) return toast("Ce plan n’a pas d’image à figer.");
    const time = player.time, local = time - shot.start, moments = shot.clips.map((clip) => sourceTime(clip, local));
    const rest = Math.max(...shot.clips.map((clip, index) => (clip.out - moments[index]) / clip.speed));
    if (rest < .1) return toast("L’image est déjà figée ici. Place la barre de lecture plus tôt dans le plan.");
    const spoken = shot.words.length ? shot.words.at(-1).end - shot.start : 0;
    // Without a voice left to wait for, the picture stays one second.
    const length = spoken - local > .5 ? spoken : local + 1;
    let id;
    pause();
    change((project) => {
        const index = project.shots.findIndex((item) => item.id === shot.id), first = project.shots[index];
        const seconds = round(Math.min(rest, Math.max(shot.duration - local, 4)), 2);
        const second = { ...structuredClone(first), id: newShotId(project), text: "", seconds, effects: [] };
        delete second.voice;
        delete second.after;
        first.clips.forEach((clip, number) => {
            const { speed } = shot.clips[number];
            if (clip.speed === "fit") clip.speed = speed;
            clip.out = round(moments[number] + .02, 3);
            const { word, at, ...after } = second.clips[number];
            second.clips[number] = { ...after, ...(after.speed === "fit" ? { speed } : {}), in: round(moments[number], 3), follow: true };
        });
        if (shot.words.length) first.after = round(length - spoken, 2);
        else first.seconds = round(length, 2);
        // The effects that came later follow their picture.
        const end = shot.start + length - .05, moved = (moment) => ({ t: Math.max(0, round(moment - time, 2)) });
        for (const planned of editor.plan.effects.filter((effect) => effect.shot === shot.id)) {
            const place = first.effects.findIndex((item) => item.id === planned.id), effect = first.effects[place];
            if (planned.start < end) continue;
            first.effects.splice(place, 1);
            second.effects.push({ ...effect, from: moved(planned.start), ...(effect.to && !effect.to.shot ? { to: moved(planned.end) } : {}),
                ...(isFollowing(effect) ? { keys: effect.keys.map(([at, ...point]) => [round(at - local, 2), ...point]) } : {}) });
        }
        continueEffects(project, first, second, end, (to, until) => moved(until));
        project.shots.splice(index + 1, 0, second);
        id = second.id;
    });
    toast(`Image figée. La suite est dans ${id}.`);
}

function newShotId(project) {
    project.nextId += 1;
    return `plan-${project.nextId - 1}`;
}

function addShot(text = "") {
    let id;
    change((project) => {
        id = newShotId(project);
        const index = project.shots.findIndex((shot) => shot.id === editor.shotId);
        project.shots.splice(index < 0 ? project.shots.length : index + 1, 0, { id, text, seconds: 2, clips: [], effects: [] });
    });
    editor.shotId = id;
    editor.seekTo = id;
}

// A shot that went on from the one before keeps its pictures when another one takes that place.
function keepStarts(project) {
    const { shots } = editor.plan, before = new Map(shots.map((shot, index) => [shot.id, shots[index - 1]?.id]));
    project.shots.forEach((shot, index) => {
        if (before.has(shot.id) && before.get(shot.id) !== project.shots[index - 1]?.id) fixStart(shot, plannedShot(shot.id));
    });
}

function fixStart(shot, planned) {
    shot.clips.forEach((clip, index) => {
        if (clip.follow) clip.in = planned.clips[index].in;
        delete clip.follow;
    });
}

let copied = null;

// Copies the selected effect, or else the selected shot.
function copySelection() {
    const planned = editor.plan.effects.find((item) => item.id === editor.effectId);
    if (planned) {
        const shot = projectShot(planned.shot);
        copied = { effect: structuredClone(shot.effects.find((item) => item.id === planned.id)), length: planned.end - planned.start,
            local: planned.start - plannedShot(planned.shot).start };
        toast(`« ${planned.name} » copié. Clique sur un plan, puis Ctrl+V.`);
    } else if (projectShot()) {
        const shot = structuredClone(projectShot());
        fixStart(shot, plannedShot());
        copied = { shot, project: editor.project.id };
        toast(`${shot.id} copié. Ctrl+V le colle après le plan choisi.`);
    }
}

function pasteSelection() {
    if (copied?.effect) pasteEffect();
    else if (copied?.project === editor.project.id) pasteShot();
}

// Pastes at the playhead. A copy of the steps shows the next one, and ends the one it follows.
function pasteEffect() {
    const planned = shotAt(player.time);
    if (!planned) return;
    pause();
    const effect = structuredClone(copied.effect), time = player.time - planned.start > .25 ? player.time : planned.start;
    const local = time - planned.start, end = time + copied.length;
    effect.from = local ? anchorAt(planned, time) : { t: 0 };
    setEnd(effect, effect.to && endAt(planned, end, effect.type));
    if (isFollowing(effect)) effect.keys = effect.keys.map(([at, ...place]) => [round(at + local - copied.local, 2), ...place]);
    if (effect.type === "steps") effect.active = Math.min(effect.labels.length - 1, effect.active + 1);
    change((project) => {
        const shot = project.shots.find((item) => item.id === planned.id);
        effect.id = newEffectId(project.shots.flatMap((item) => item.effects));
        effect.name = freeName(shot, effect.name.replace(/-\d+$/, ""));
        for (const other of effect.type === "steps" ? editor.plan.effects : []) {
            if (other.type === "steps" && other.start < time - .1 && other.end > time) {
                project.shots.flatMap((item) => item.effects).find((item) => item.id === other.id).to =
                    { ...effect.from, ...(other.shot === shot.id ? {} : { shot: shot.id }) };
            }
        }
        shot.effects.push(effect);
    });
    Object.assign(editor, { shotId: planned.id, effectId: effect.id });
    // Pasting the steps again gives the one after.
    if (effect.type === "steps") copied.effect.active = effect.active;
}

function pasteShot() {
    const shot = structuredClone(copied.shot);
    pause();
    change((project) => {
        shot.id = newShotId(project);
        const effects = project.shots.flatMap((item) => item.effects);
        for (const effect of shot.effects) {
            effect.id = newEffectId(effects);
            if (effect.to?.shot) delete effect.to;
            effects.push(effect);
        }
        const index = project.shots.findIndex((item) => item.id === editor.shotId);
        project.shots.splice(index < 0 ? project.shots.length : index + 1, 0, shot);
        keepStarts(project);
    });
    Object.assign(editor, { shotId: shot.id, effectId: null, seekTo: shot.id });
}

function removeShot(id = editor.shotId) {
    const index = editor.project.shots.findIndex((shot) => shot.id === id);
    if (index < 0) return;
    change((project) => {
        project.shots.splice(index, 1);
        // What ended in this shot now ends with the one before.
        const before = project.shots[index - 1];
        for (const shot of project.shots) {
            for (const effect of shot.effects) if (effect.to?.shot === id) setEnd(effect, !before || shot === before ? undefined : { shot: before.id });
        }
        keepStarts(project);
    });
    editor.shotId = (editor.project.shots[index] ?? editor.project.shots.at(-1))?.id;
    toast("Plan supprimé. « Annuler » le remet.");
}
