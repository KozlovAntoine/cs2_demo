// Draws the captions and the effects of a montage over its video, and returns their paused GSAP timeline.
// Used by the page for the preview and by the exported composition: both show exactly the same thing.
window.montageStage = (root, montage, url) => {
    "use strict";
    root.replaceChildren();
    const timeline = gsap.timeline({ paused: true });
    const SVG = "http://www.w3.org/2000/svg";
    const create = (tag, className, parent, text) => {
        const element = document.createElement(tag);
        if (className) element.className = className;
        if (text !== undefined) element.textContent = text;
        parent?.append(element);
        return element;
    };
    const draw = (tag, attributes, parent) => {
        const element = document.createElementNS(SVG, tag);
        for (const [name, value] of Object.entries(attributes)) element.setAttribute(name, value);
        parent?.append(element);
        return element;
    };
    // An animation never lasts more than half of the time its element is shown. A longer one would still run after the
    // element is hidden: played frame by frame, as in the page, it would bring it back over the next one.
    const brief = (wanted, from, to) => Math.max(.01, Math.min(wanted, (to - from) / 2));
    const show = (target, from, to, vars = {}) => {
        const fadeIn = brief(.25, from, to), fadeOut = brief(.15, from, to);
        timeline.fromTo(target, { opacity: 0, scale: .85, ...vars }, { opacity: 1, scale: 1, duration: fadeIn, ease: "power3.out" }, from);
        timeline.to(target, { opacity: 0, duration: fadeOut }, to - fadeOut);
    };
    // What starts at 0 is drawn at once: a set at 0 only shows once the playhead has moved, so the first frame of the
    // export and a page that has only been seeked forward would miss it.
    const blink = (target, from, to) => timeline.set(target, { opacity: 1, immediateRender: from <= 0 }, from).set(target, { opacity: 0 }, to);
    const at = (effect, x = effect.x, y = effect.y) => {
        const place = create("div", "at", root);
        place.style.left = `${x}px`;
        place.style.top = `${y}px`;
        place.dataset.effect = effect.id;
        return place;
    };
    // The point is followed from key to key, in seconds from the start of the shot.
    const follow = (place, effect) => {
        const keys = effect.keys?.length > 1 && !Array.isArray(effect.keys[0]) ? null : effect.keys;
        if (!keys || keys.length < 2) return;
        const start = montage.shots.find((shot) => shot.id === effect.shot).start;
        timeline.set(place, { left: keys[0][1], top: keys[0][2] }, start);
        keys.slice(1).forEach(([time, x, y], index) => timeline.to(place,
            { left: x, top: y, duration: Math.max(.01, time - keys[index][0]), ease: "none" }, start + keys[index][0]));
    };

    create("div", "shade", root);
    for (const shot of montage.shots) {
        for (let panel = 1; panel < shot.panels; panel += 1) {
            const line = create("div", "split", root);
            line.style.top = `${1920 / shot.panels * panel - 5}px`;
            blink(line, shot.start, shot.start + shot.duration);
        }
    }

    const effects = {
        tag(effect) {
            const place = at(effect);
            const tag = create("div", "tag fx", place, effect.text || "…");
            tag.style.background = effect.color || "#ffffff";
            follow(place, effect);
            timeline.fromTo(tag, { opacity: 0, scale: .6 }, { opacity: 1, scale: 1, duration: brief(.22, effect.start, effect.end), ease: "back.out(2.2)" }, effect.start);
            timeline.set(tag, { opacity: 0 }, effect.end);
        },
        badge(effect) {
            show(create("div", "badge fx", at(effect, effect.x ?? 540, effect.y ?? 1510), effect.text || "…"), effect.start, effect.end);
        },
        number(effect) {
            const number = create("div", "number fx", at(effect), effect.text || "1");
            number.style.background = effect.color || "#8dd3f3";
            timeline.fromTo(number, { opacity: 0, scale: .2 }, { opacity: 1, scale: 1, duration: brief(.28, effect.start, effect.end), ease: "back.out(3)" }, effect.start);
            timeline.set(number, { opacity: 0 }, effect.end);
        },
        keys(effect) {
            const keys = create("div", "keys fx", at(effect, effect.x ?? 540, effect.y ?? 1510));
            (effect.keys || []).forEach((name, index) => {
                const no = /^(no|pas de) /i.test(name);
                if (index && !no) create("span", "", keys, "+");
                create("div", no ? "key no" : "key", keys, name);
            });
            // The same keys in the shot before stay still.
            const before = montage.effects.some((other) => other !== effect && other.type === "keys"
                && Math.abs(other.end - effect.start) < .02 && String(other.keys) === String(effect.keys));
            if (before) blink(keys, effect.start, effect.end);
            else show(keys, effect.start, effect.end);
        },
        steps(effect) {
            const steps = create("div", "steps fx", at(effect, effect.x ?? 540, effect.y ?? 192));
            (effect.labels || []).forEach((label, index) => {
                const step = create("b", index <= effect.active ? "on" : "", steps, `${index + 1} ${label}`.trim());
                if (index > effect.active) return;
                const color = effect.colors?.[index] || ["#f29423", "#8dd3f3", "#7fe08a"][index % 3];
                step.style.background = step.style.borderColor = color;
                const before = montage.effects.some((other) => other.type === "steps" && other.active === effect.active
                    && Math.abs(other.end - effect.start) < .02);
                if (index === effect.active && !before) {
                    timeline.fromTo(step, { scale: 1.25 }, { scale: 1, duration: .4, ease: "back.out(2)", immediateRender: false }, effect.start);
                }
            });
            blink(steps, effect.start, effect.end);
        },
        aim(effect) {
            show(create("div", "ring fx", at(effect)), effect.start, effect.end);
            if (effect.loupe && effect.still) {
                const place = at(effect, effect.loupeX ?? effect.x, effect.loupeY ?? effect.y + 290);
                const loupe = create("div", "loupe fx", place);
                const image = create("img", "", loupe);
                image.alt = "";
                image.src = url("stills", effect.still);
                if (effect.film) {
                    // The pictures are in a grid: each one shows in turn, with the video.
                    const { columns, count, start, end } = effect.film, rows = Math.ceil(count / columns), step = (end - start) / (count - 1);
                    Object.assign(image.style, { width: `${columns * 100}%`, height: `${rows * 100}%`, maxWidth: "none" });
                    for (let index = 0; index < count; index += 1) {
                        timeline.set(image, { xPercent: -100 / columns * (index % columns), yPercent: -100 / rows * Math.floor(index / columns) },
                            Math.max(0, start + (index - .5) * step));
                    }
                }
                show(loupe, effect.start + .1, effect.end);
            }
        },
        // The follow banner: in the export, its video is laid in the picture, under everything drawn here; the page plays
        // its preview copy in this place (player.js).
        banner(effect) {
            const place = at(effect, 540, effect.y ?? 1420);
            root.prepend(place);
            const banner = create("div", "banner fx", place);
            Object.assign(banner.dataset, { start: effect.start, length: effect.end - effect.start, close: effect.close });
            blink(banner, effect.start, effect.end);
        },
        box(effect) {
            const svg = draw("svg", { class: "over fx", viewBox: "0 0 1080 1920" }, root);
            svg.dataset.effect = effect.id;
            const color = effect.color || "#f29423";
            draw("rect", { x: effect.x, y: effect.y, width: effect.w, height: effect.h, rx: 40, fill: effect.fill ? `${color}40` : "none",
                stroke: color, "stroke-width": 15, "stroke-dasharray": "34 18" }, svg);
            timeline.to(svg, { opacity: 1, duration: brief(.15, effect.start, effect.end) }, effect.start).set(svg, { opacity: 0 }, effect.end);
        },
        zone(effect) {
            const svg = draw("svg", { class: "over fx", viewBox: "0 0 1080 1920" }, root);
            svg.dataset.effect = effect.id;
            const color = effect.color || "#8dd3f3";
            draw("polygon", { points: (effect.points || []).map((point) => point.join(",")).join(" "), fill: `${color}80`,
                stroke: color, "stroke-width": 7, "stroke-linejoin": "round" }, svg);
            timeline.to(svg, { opacity: 1, duration: brief(.25, effect.start, effect.end) }, effect.start).set(svg, { opacity: 0 }, effect.end);
        },
        path(effect) {
            const points = effect.points || [];
            if (points.length < 2) return;
            const svg = draw("svg", { class: "over", viewBox: "0 0 1080 1920" }, root);
            svg.dataset.effect = effect.id;
            svg.style.filter = "drop-shadow(0 3px 5px #000a)";
            const color = effect.color || "#ffffff";
            // A smooth curve through the clicked points.
            let shape = `M${points[0].join(" ")}`;
            for (let index = 0; index < points.length - 1; index += 1) {
                const [a, b, c, d] = [-1, 0, 1, 2].map((step) => points[Math.max(0, Math.min(points.length - 1, index + step))]);
                shape += ` C${b[0] + (c[0] - a[0]) / 6} ${b[1] + (c[1] - a[1]) / 6} ${c[0] - (d[0] - b[0]) / 6} ${c[1] - (d[1] - b[1]) / 6} ${c.join(" ")}`;
            }
            const path = draw("path", { d: shape, fill: "none" }, svg);
            const length = path.getTotalLength(), count = Math.max(2, Math.round(length / 74));
            const duration = Math.min(1.25, length / 500, Math.max(.2, effect.end - effect.start - .3));
            for (let index = 0; index < count; index += 1) {
                const along = (index + .5) * length / count, point = path.getPointAtLength(along), next = path.getPointAtLength(along + 2);
                const turn = Math.atan2(next.y - point.y, next.x - point.x) * 180 / Math.PI;
                const place = draw("g", { transform: `translate(${point.x} ${point.y}) rotate(${turn})` }, svg);
                const dash = draw("rect", { x: -23, y: -10, width: 46, height: 20, rx: 10, fill: color, opacity: 0 }, place);
                timeline.fromTo(dash, { scale: 0, opacity: 0, svgOrigin: "0 0" },
                    { scale: 1, opacity: 1, svgOrigin: "0 0", duration: .26, ease: "back.out(3.5)" }, effect.start + index * duration / count);
            }
            timeline.set(svg, { opacity: 0 }, effect.end);
            if (!effect.text) return;
            const [x, y] = points[points.length - 1];
            const label = create("div", "tag fx", at(effect, Math.max(190, Math.min(890, x)), y + 62), effect.text);
            label.style.background = color;
            const shown = effect.start + duration + .05;
            timeline.fromTo(label, { opacity: 0, scale: .3 }, { opacity: 1, scale: 1, duration: brief(.34, shown, effect.end), ease: "back.out(2.4)" }, shown);
            timeline.set(label, { opacity: 0 }, effect.end);
        },
        radar(effect) {
            const size = effect.size || 448;
            const radar = create("div", "radar fx", at(effect));
            radar.style.width = radar.style.height = `${size}px`;
            if (!effect.radar) return blink(radar, effect.start, effect.end);
            const { image, throws } = effect.radar;
            const points = throws.flatMap((item) => [item.from, item.to]);
            const [left, right] = [Math.min, Math.max].map((pick) => pick(...points.map((point) => point[0])));
            const [top, bottom] = [Math.min, Math.max].map((pick) => pick(...points.map((point) => point[1])));
            // The part of the map with every throw, and some room around them.
            const span = Math.min(1, Math.max(right - left, bottom - top, .22) * 1.32), scale = (size - 12) / span;
            const origin = [(left + right - span) / 2, (top + bottom - span) / 2];
            const map = create("img", "", radar);
            map.alt = "";
            map.src = url("media", image);
            Object.assign(map.style, { width: `${scale}px`, height: `${scale}px`, left: `${-origin[0] * scale}px`, top: `${-origin[1] * scale}px` });
            const svg = draw("svg", { viewBox: `0 0 ${size - 12} ${size - 12}` }, radar);
            const place = (point) => point.map((value, axis) => (value - origin[axis]) * scale);
            const unit = size / 448;
            throws.forEach((item, index) => {
                const [x1, y1] = place(item.from), [x2, y2] = place(item.to);
                const line = draw("path", { d: `M${x1} ${y1} L${x2} ${y2}`, pathLength: 1, "stroke-dasharray": 1, "stroke-width": 6 * unit,
                    stroke: item.color, fill: "none" }, svg);
                timeline.fromTo(line, { strokeDashoffset: 1 }, { strokeDashoffset: 0, duration: .5, ease: "power1.inOut" }, effect.start + .65 + index * .25);
            });
            const clouds = draw("g", { "font-size": 34 * unit, "text-anchor": "middle", stroke: "#0b1017", "stroke-width": 8 * unit, "paint-order": "stroke" }, svg);
            throws.forEach((item) => {
                const [x, y] = place(item.to);
                draw("circle", { cx: x, cy: y, r: Math.max(12 * unit, 144 / 5120 * scale), fill: item.color, stroke: "none" }, clouds);
            });
            throws.forEach((item, index) => {
                const [x, y] = place(item.to);
                const below = index % 2 === 1;
                draw("text", { x: Math.max(60 * unit, Math.min(size - 70 * unit, x + (below ? 22 : 0) * unit)), y: y + (below ? 56 : -32) * unit, fill: item.color }, clouds)
                    .textContent = item.label;
            });
            timeline.fromTo(clouds, { opacity: 0 }, { opacity: 1, duration: .3 }, effect.start + 1.2);
            const seen = new Set();
            for (const item of throws) {
                const [cx, cy] = place(item.from);
                // Two throws from the same spot share its dot.
                const spot = `${Math.round(cx / 12)},${Math.round(cy / 12)}`;
                if (seen.has(spot)) continue;
                seen.add(spot);
                const pulse = draw("circle", { cx, cy, r: 14 * unit, fill: "none", stroke: "#fff", "stroke-width": 5 * unit }, svg);
                draw("circle", { cx, cy, r: 13 * unit, fill: "#e5484d", stroke: "#fff", "stroke-width": 5 * unit }, svg);
                timeline.fromTo(pulse, { attr: { r: 14 * unit }, opacity: 1 }, { attr: { r: 50 * unit }, opacity: 0, duration: .8, repeat: 1 }, effect.start + .15);
            }
            show(radar, effect.start, effect.end);
        },
    };
    for (const effect of montage.effects) effects[effect.type]?.(effect);

    // A whole group of words shows at once; each word lights up as it is said.
    for (const caption of montage.captions) {
        const element = create("div", "cap", root);
        element.dataset.caption = caption.shot;
        if (caption.from > 0) {
            timeline.fromTo(element, { opacity: 0, y: 18 }, { opacity: 1, y: 0, duration: brief(.18, caption.from, caption.to), ease: "power2.out" }, caption.from);
        }
        else timeline.set(element, { opacity: 1, immediateRender: true }, 0);
        timeline.set(element, { opacity: 0 }, caption.to);
        for (const [word, accent, time] of caption.words) {
            timeline.to(create("span", "", element, word), { color: accent ? "#8dd3f3" : "#ffffff", duration: .1 }, Math.max(0, time));
        }
    }
    timeline.set({}, {}, montage.total);
    return timeline;
};
