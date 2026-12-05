"use strict";
// The preview: the light copies of the takes under the stage, the voice as the clock, and what is moved by hand on it.
const FRAME = { width: 1080, height: 1920 };
// What each application draws over the video, in the 1080 × 1920 frame (approximate): left, top, right, bottom.
const HIDDEN_AREAS = {
    tiktok: [[0, 0, 1080, 150], [0, 1560, 1080, 1920], [930, 800, 1080, 1560]],
    instagram: [[0, 0, 1080, 140], [0, 1590, 1080, 1920], [940, 1030, 1080, 1590]],
    youtube: [[0, 0, 1080, 140], [0, 1600, 1080, 1920], [920, 880, 1080, 1600]],
};
// Where an effect without a place is drawn: the same as in stage.js.
const DEFAULT_PLACES = { badge: [540, 1510], keys: [540, 1510], steps: [540, 192], banner: [540, 1420] };
const BANNER_PREVIEW = "follow-banner.webm";
const player = { time: 0, playing: false, loop: false, context: null, buffers: new Map(), sources: [], videos: new Map(), stage: null, drawing: null, scale: 1 };

const fileUrl = (kind, file) => `/montages/files/${editor.project.id}/${kind}/${encodeURIComponent(file)}`;
const shotAt = (time) => editor.plan.shots.findLast((shot) => shot.start <= time + .001) ?? editor.plan.shots[0];
const sourceTime = (clip, local) => Math.min(clip.out, clip.in + Math.max(0, local - clip.wait) * clip.speed);
const isFollowing = (effect) => Array.isArray(effect.keys?.[0]);

// The place along keys [time, x, y].
function keyedPlace(keys, time) {
    const next = keys.findIndex((key) => key[0] >= time);
    if (next <= 0) return keys.at(next).slice(1);
    const [before, after] = [keys[next - 1], keys[next]], share = (time - before[0]) / Math.max(.001, after[0] - before[0]);
    return [1, 2].map((axis) => before[axis] + (after[axis] - before[axis]) * share);
}

function pictureOf(shot, number) {
    const key = `${shot.id}/${number}/${shot.clips[number].file}`;
    if (!player.videos.has(key)) {
        const video = node("video", { src: fileUrl("proxy", shot.clips[number].file), preload: "auto", playsInline: true, muted: number > 0 });
        const panel = node("div", { class: "mtg-picture" }, video);
        for (const name of ["seeked", "loadeddata"]) video.addEventListener(name, () => { if (!player.playing && editor.plan) showPictures(); });
        $("pictures").append(panel);
        player.videos.set(key, { panel, video });
    }
    return [key, player.videos.get(key)];
}

function placePicture({ panel, video }, shot, number, [left, top]) {
    const clip = shot.clips[number], height = FRAME.height / shot.clips.length, scale = FRAME.width / clip.width;
    Object.assign(panel.style, { top: `${height * number}px`, height: `${height}px` });
    Object.assign(video.style, { width: `${clip.source[0] * scale}px`, height: `${clip.source[1] * scale}px`,
        transform: `translate(${-left * scale}px, ${-top * scale}px)`,
        filter: `contrast(1.06) saturate(1.15)${clip.bright === 1 ? "" : ` brightness(${clip.bright})`}` });
}

function forgetPictures(kept = new Set()) {
    for (const [key, { panel, video }] of player.videos) {
        if (kept.has(key)) continue;
        player.videos.delete(key);
        video.pause();
        video.removeAttribute("src");
        video.load();
        panel.remove();
    }
}

function showPictures() {
    const { time, playing } = player, { shots } = editor.plan, used = new Set();
    const shot = shotAt(time), following = shots[shots.indexOf(shot) + 1] ?? (player.loop && shots.length > 1 ? shots[0] : null);
    shot?.clips.forEach((clip, number) => {
        const [key, picture] = pictureOf(shot, number), { video } = picture;
        const local = time - shot.start, wanted = sourceTime(clip, local);
        used.add(key);
        picture.panel.hidden = false;
        placePicture(picture, shot, number, keyedPlace(clip.keys, wanted));
        if (playing && local >= clip.wait && wanted < clip.out - .01) {
            video.playbackRate = clip.speed;
            video.volume = clip.speed > .95 ? shot.volume : 0;
            if (video.paused) {
                video.currentTime = wanted;
                video.play().catch(() => {});
            } else if (Math.abs(video.currentTime - wanted) > .12 && !video.seeking) video.currentTime = wanted;
        } else {
            if (!video.paused) video.pause();
            if (Math.abs(video.currentTime - wanted) > .012 && !video.seeking) video.currentTime = wanted;
        }
    });
    // The next shot is ready on its first picture.
    following?.clips.forEach((clip, number) => {
        const [key, { panel, video }] = pictureOf(following, number);
        used.add(key);
        panel.hidden = true;
        if (Math.abs(video.currentTime - clip.in) > .02 && !video.seeking) video.currentTime = clip.in;
    });
    forgetPictures(used);
    playBanners();
}

// The follow banners play their video in their place on the stage, at the time of the montage.
function playBanners() {
    for (const banner of $("stage").querySelectorAll(".banner")) {
        const video = banner.querySelector("video") ?? banner.appendChild(node("video", { src: fileUrl("media", BANNER_PREVIEW),
            preload: "auto", playsInline: true, muted: true }));
        // A shorter banner jumps to the closing of its video (montage_project.py).
        const length = Number(banner.dataset.length), close = Number(banner.dataset.close), elapsed = player.time - Number(banner.dataset.start);
        const local = elapsed > length - close ? (video.duration || 5) - length + elapsed : elapsed;
        if (elapsed < 0 || elapsed >= length) {
            if (!video.paused) video.pause();
        } else if (player.playing) {
            if (video.paused) {
                video.currentTime = local;
                video.play().catch(() => {});
            } else if (Math.abs(video.currentTime - local) > .12 && !video.seeking) video.currentTime = local;
        } else {
            if (!video.paused) video.pause();
            if (Math.abs(video.currentTime - local) > .012 && !video.seeking) video.currentTime = local;
        }
    }
}

function seek(time, follow = true) {
    player.time = Math.max(0, Math.min(editor.plan.total - 1 / 60, time));
    const clock = (value) => `${Math.floor(value / 60)}:${(value % 60).toFixed(1).padStart(4, "0")}`;
    $("clock").textContent = `${clock(player.time)} / ${clock(editor.plan.total)}`;
    player.stage?.seek(player.time, false);
    showPictures();
    $("empty-shot").hidden = shotAt(player.time)?.clips.length !== 0;
    movePlayhead(follow);
    if (!player.playing) drawHandles();
}

// Starts the voice at the playhead and returns when the montage would have started, on the sound's clock.
async function playVoice() {
    player.context ??= new AudioContext();
    await player.context.resume();
    const files = [...new Set(editor.plan.voices.map((voice) => voice.file))];
    await Promise.all(files.filter((file) => !player.buffers.has(file)).map(async (file) => {
        const response = await fetch(fileUrl("voice", file));
        if (response.ok) player.buffers.set(file, await player.context.decodeAudioData(await response.arrayBuffer()));
    }));
    const now = player.context.currentTime + .06;
    for (const voice of player.playing ? editor.plan.voices : []) {
        const late = Math.max(0, player.time - voice.at);
        if (late >= voice.length || !player.buffers.has(voice.file)) continue;
        const source = player.context.createBufferSource();
        source.buffer = player.buffers.get(voice.file);
        source.connect(player.context.destination);
        source.start(now + Math.max(0, voice.at - player.time), voice.from + late, voice.length - late);
        player.sources.push(source);
    }
    return now - player.time;
}

async function play() {
    if (player.playing || !editor.plan.shots.length) return;
    stopDrawing();
    if (player.time > editor.plan.total - .1) seek(0);
    player.playing = true;
    $("play").textContent = "⏸ Pause";
    $("handles").replaceChildren();
    let origin = await playVoice();
    const step = async () => {
        if (!player.playing) return;
        const time = player.context.currentTime - origin;
        if (time >= editor.plan.total && player.loop) {
            stopVoice();
            if (player.outdated) {
                player.outdated = false;
                drawStage();
            }
            seek(0);
            origin = await playVoice();
        } else if (time >= editor.plan.total) {
            pause();
            seek(0);
            return;
        // The voice starts a moment after the click.
        } else if (time > player.time) seek(time);
        requestAnimationFrame(step);
    };
    step();
}

function stopVoice() {
    for (const source of player.sources.splice(0)) source.stop();
}

function pause() {
    if (!player.playing) return;
    player.playing = false;
    stopVoice();
    $("play").textContent = "▶ Lire";
    if (player.outdated) {
        player.outdated = false;
        drawStage();
    }
    showPictures();
    selectShot(shotAt(player.time)?.id);
}

// The stage is drawn again after each change, then its moment is found back.
function drawStage() {
    player.stage?.kill();
    player.stage = montageStage($("stage"), editor.plan, fileUrl);
    seek(player.time, false);
}

function fitFrame() {
    const { clientWidth, clientHeight } = $("screen");
    player.scale = Math.min(clientWidth / FRAME.width, clientHeight / FRAME.height);
    $("frame").style.transform = `translate(-50%, -50%) scale(${player.scale})`;
}

function showAreas() {
    $("hidden-areas").replaceChildren(...(HIDDEN_AREAS[$("areas").value] ?? []).map(([left, top, right, bottom]) =>
        node("div", { style: `left:${left}px;top:${top}px;width:${right - left}px;height:${bottom - top}px` })));
}

const stagePoint = (event) => {
    const frame = $("frame").getBoundingClientRect();
    return [Math.round((event.clientX - frame.left) / player.scale), Math.round((event.clientY - frame.top) / player.scale)];
};
const stageBox = (element) => {
    const box = element.getBoundingClientRect(), frame = $("frame").getBoundingClientRect();
    return { x: (box.left - frame.left) / player.scale, y: (box.top - frame.top) / player.scale, width: box.width / player.scale, height: box.height / player.scale };
};
const isShown = (effect) => player.time >= effect.start - .001 && player.time < effect.end;
const drawnEffect = (id) => [...$("stage").querySelectorAll(`[data-effect="${id}"]`)];

// The place of an effect has no size of its own: what is drawn in it has.
function effectBox(id) {
    const boxes = drawnEffect(id).flatMap((item) => [...item.querySelectorAll(item instanceof SVGElement ? "rect, polygon" : ".fx")])
        .map(stageBox).filter((box) => box.width > 1);
    if (!boxes.length) return null;
    const [x, y] = ["x", "y"].map((axis) => Math.min(...boxes.map((box) => box[axis])));
    return { x, y, width: Math.max(...boxes.map((box) => box.x + box.width)) - x, height: Math.max(...boxes.map((box) => box.y + box.height)) - y };
}

// What is under the pointer: the selected effect first, then the smallest one, then the caption, then the picture.
function pick(event) {
    const [x, y] = stagePoint(event), count = shotAt(player.time)?.clips.length || 1;
    const inside = (box, margin) => box && x >= box.x - margin && x <= box.x + box.width + margin && y >= box.y - margin && y <= box.y + box.height + margin;
    const under = editor.plan.effects.filter(isShown).map((effect) => ({ effect, box: effectBox(effect.id) })).filter(({ box }) => inside(box, 12));
    const found = under.find(({ effect }) => effect.id === editor.effectId) ?? under.sort((a, b) => a.box.width * a.box.height - b.box.width * b.box.height)[0];
    if (found) return { effect: found.effect };
    const caption = [...$("stage").querySelectorAll("[data-caption]")].find((item) => Number(getComputedStyle(item).opacity) > .5 && inside(stageBox(item), 0));
    return caption ? { caption: caption.dataset.caption } : { panel: Math.max(0, Math.min(count - 1, Math.floor(y / FRAME.height * count))) };
}

function drawHandles() {
    const layer = $("handles");
    layer.replaceChildren();
    layer.style.translate = "";
    const effect = editor.plan.effects.find((item) => item.id === editor.effectId);
    if (!effect || !isShown(effect)) return;
    const handle = (x, y, move) => {
        const circle = shape("circle", { cx: x, cy: y, r: 22 }, layer);
        circle.addEventListener("pointerdown", (event) => {
            event.stopPropagation();
            dragPointer(event, (dx, dy) => {
                circle.setAttribute("cx", x + dx / player.scale);
                circle.setAttribute("cy", y + dy / player.scale);
            }, (dx, dy) => changeEffect(effect.id, (target) => move(target, Math.round(x + dx / player.scale), Math.round(y + dy / player.scale))));
        });
    };
    if (effect.points) {
        effect.points.forEach(([x, y], index) => handle(x, y, (target, left, top) => { target.points[index] = [left, top]; }));
        return;
    }
    const box = effectBox(effect.id);
    if (box) shape("rect", { x: box.x - 14, y: box.y - 14, width: box.width + 28, height: box.height + 28, rx: 18 }, layer);
    if (effect.type === "box") {
        handle(effect.x + effect.w, effect.y + effect.h, (target, x, y) => {
            target.w = Math.max(40, x - target.x);
            target.h = Math.max(40, y - target.y);
        });
    }
}

function moveEffect(event, effect) {
    const moving = [...drawnEffect(effect.id), $("handles")];
    const local = Math.round((player.time - shotAt(player.time).start) * 100) / 100;
    dragPointer(event, (dx, dy) => {
        for (const item of moving) item.style.translate = `${dx / player.scale}px ${dy / player.scale}px`;
    }, (dx, dy, moved) => {
        $("handles").style.translate = "";
        if (!moved) return;
        const [x, y] = [Math.round(dx / player.scale), Math.round(dy / player.scale)];
        changeEffect(effect.id, (target) => {
            if (target.points) {
                target.points = target.points.map((point) => [point[0] + x, point[1] + y]);
            } else if (isFollowing(target)) {
                // It follows the player: only its place at this moment changes.
                const place = keyedPlace(target.keys, local).map(Math.round);
                target.keys = [...target.keys.filter((key) => Math.abs(key[0] - local) > .04), [local, place[0] + x, place[1] + y]].sort((a, b) => a[0] - b[0]);
            } else if (target.type === "banner") {
                target.y = (target.y ?? DEFAULT_PLACES.banner[1]) + y;
            } else {
                const [left, top] = DEFAULT_PLACES[target.type] ?? [540, 960];
                target.x = (target.x ?? left) + x;
                target.y = (target.y ?? top) + y;
            }
        });
    });
}

// The picture slides under the frame. Once it follows something, it is moved at this moment only.
function moveFrame(event, number) {
    const shot = shotAt(player.time), clip = shot?.clips[number];
    if (!clip) return;
    const time = sourceTime(clip, player.time - shot.start), [left, top] = keyedPlace(clip.keys, time), scale = FRAME.width / clip.width * player.scale;
    const corner = (dx, dy) => [Math.max(0, Math.min(clip.source[0] - clip.width, left - dx / scale)), Math.max(0, Math.min(clip.source[1] - clip.height, top - dy / scale))];
    const [, picture] = pictureOf(shot, number);
    dragPointer(event, (dx, dy) => placePicture(picture, shot, number, corner(dx, dy)), (dx, dy, moved) => {
        if (!moved) return;
        const [x, y] = corner(dx, dy);
        change((project) => setFrameKey(project.shots.find((item) => item.id === shot.id).clips[number], time,
            [round((x + clip.width / 2) / clip.source[0], 4), round((y + clip.height / 2) / clip.source[1], 4)]));
    });
}

// The middle of the frame at a moment of the video. With one key, the frame stays still.
function setFrameKey(clip, time, place, follow = false) {
    const keys = clip.keys?.length ? clip.keys : [[0, .5, .5]];
    clip.keys = keys.length === 1 && !follow ? [[0, ...place]]
        : [...keys.filter((key) => Math.abs(key[0] - time) > .06), [round(time, 3), ...place]].sort((a, b) => a[0] - b[0]);
}

// Points clicked on the picture, for a path or a zone.
function startDrawing(id) {
    pause();
    player.drawing = { id, points: [] };
    showHint("Clique sur l’image pour placer chaque point.", "Terminé", stopDrawing);
}

function stopDrawing() {
    if (!player.drawing) return;
    const { id, points } = player.drawing;
    player.drawing = null;
    showHint();
    if (points.length > 1) changeEffect(id, (effect) => { effect.points = points; });
    else drawHandles();
}

function showHint(text, label, action) {
    $("hint").hidden = !text;
    if (text) $("hint").replaceChildren(text, " ", node("button", { class: "primary-button mtg-small", type: "button", onclick: action }, label));
}

function pointerOnFrame(event) {
    if (event.button || !editor.plan.shots.length) return;
    if (player.playing) {
        pause();
        if (!feedback.picking) return;
    }
    if (player.drawing) {
        const [cx, cy] = stagePoint(event);
        player.drawing.points.push([cx, cy]);
        shape("circle", { cx, cy, r: 16 }, $("handles"));
        return;
    }
    const found = pick(event), shot = shotAt(player.time);
    if (feedback.picking) {
        pickTarget(found.effect?.tag ?? (found.caption ? `${found.caption} / texte` : shot.id));
    } else if (found.effect) {
        selectEffect(found.effect.id);
        moveEffect(event, found.effect);
    } else if (found.caption) {
        selectShot(found.caption);
        showStep("text");
    } else {
        editor.effectId = null;
        editor.clip = found.panel;
        selectShot(shot.id);
        if (editor.step === "pictures") moveFrame(event, found.panel);
    }
}

// The effects and captions that do not fit in the picture: each one is looked at once it is there.
function overflowNotes() {
    const notes = [], outside = (box) => box && (box.x < -6 || box.y < -6 || box.x + box.width > FRAME.width + 6 || box.y + box.height > FRAME.height + 6);
    for (const effect of editor.plan.effects) {
        if (["zone", "path"].includes(effect.type)) continue;
        player.stage.seek(Math.min(effect.end - .05, effect.start + .5), true);
        if (outside(effectBox(effect.id))) notes.push({ shot: effect.shot, text: `« ${effect.name} » sort de l’image`, level: "warning" });
    }
    const captions = [...$("stage").querySelectorAll("[data-caption]")];
    captions.forEach((element) => {
        if (element.offsetHeight > 330) notes.push({ shot: element.dataset.caption, text: "sous-titre trop long : ajoute un « | » pour le couper", level: "warning" });
    });
    player.stage.seek(player.time, true);
    return notes;
}
