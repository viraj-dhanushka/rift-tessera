"use strict";
// Rift Tessera Draft Room (F3, F12 UI). Renders the server's draft view; holds no draft rules itself.
// ---------- state ----------
const ROLES = ["top", "jungle", "mid", "bot", "support"];
const STATUS_TEXT = {
    available: "Open",
    locked_for_us: "Locked: us",
    locked_for_them: "Locked: them",
    locked_for_both: "Gone",
    banned_this_game: "Banned",
    picked_this_game: "Picked",
};
const st = {
    seriesId: "demo",
    viewing: null,
    view: null,
    meta: null,
    query: "",
    roleFilter: null,
    onlyOpen: false,
    role: null, // chosen role for the current pick; null = automatic
    hl: 0,
    hover: null,
    busy: false,
};
function h(tag, attrs = {}, ...kids) {
    const el = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) {
        if (v === undefined || v === null || v === false)
            continue;
        if (k === "class")
            el.className = String(v);
        else if (k.startsWith("on") && typeof v === "function")
            el.addEventListener(k.slice(2), v);
        else if (v === true)
            el.setAttribute(k, "");
        else
            el.setAttribute(k, String(v));
    }
    for (const kid of kids) {
        if (kid === null || kid === undefined || kid === false)
            continue;
        el.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
    }
    return el;
}
const $ = (id) => document.getElementById(id);
function fill(el, ...kids) {
    el.replaceChildren();
    for (const k of kids)
        if (k !== null && k !== undefined && k !== false)
            el.append(k instanceof Node ? k : String(k));
}
const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
// ---------- API ----------
async function api(path, init) {
    const res = await fetch(path, { headers: { "Content-Type": "application/json" }, ...init });
    const body = await res.json().catch(() => ({}));
    if (!res.ok) {
        const detail = body.detail;
        throw new Error(typeof detail === "string" ? detail : Array.isArray(detail) ? detail.map((d) => d.msg).join("; ") : `HTTP ${res.status}`);
    }
    return body;
}
const post = (path, data) => api(path, { method: "POST", body: JSON.stringify(data) });
async function load(seriesId = st.seriesId, game = st.viewing, us) {
    const q = new URLSearchParams();
    if (game !== null)
        q.set("game", String(game));
    if (us)
        q.set("us", us);
    const v = await api(`/api/series/${encodeURIComponent(seriesId)}?${q}`);
    setView(v);
}
function setView(v) {
    const changedGame = !st.view || st.view.viewing !== v.viewing || st.view.series.id !== v.series.id;
    st.view = v;
    st.seriesId = v.series.id;
    st.viewing = v.viewing;
    if (changedGame || !v.current_step || v.current_step.phase !== "pick")
        st.role = null;
    if (st.role && v.current_step && !v.current_step.open_roles.includes(st.role))
        st.role = null;
    resetHl();
    render();
    if (!$("log-drawer").hidden)
        void loadLog();
}
async function act(fn, ok) {
    if (st.busy)
        return;
    st.busy = true;
    try {
        setView(await fn());
        if (ok)
            toast(ok, true);
    }
    catch (e) {
        toast(e.message);
    }
    finally {
        st.busy = false;
    }
}
let toastTimer = 0;
function toast(msg, ok = false) {
    const t = $("toast");
    t.textContent = msg;
    t.className = ok ? "toast ok" : "toast";
    t.hidden = false;
    window.clearTimeout(toastTimer);
    toastTimer = window.setTimeout(() => { t.hidden = true; }, ok ? 2200 : 5200);
}
// ---------- derived ----------
function visibleTiles(v) {
    const q = st.query.trim().toLowerCase().replace(/[^a-z0-9]/g, "");
    let tiles = v.grid;
    if (q)
        tiles = tiles.filter(t => t.champion.toLowerCase().replace(/[^a-z0-9]/g, "").includes(q));
    if (st.roleFilter)
        tiles = tiles.filter(t => t.roles.includes(st.roleFilter));
    if (st.onlyOpen && v.current_step)
        tiles = tiles.filter(t => t.can_place);
    if (q) {
        // Best match first: prefix matches, then placeable ones.
        const score = (t) => (t.champion.toLowerCase().replace(/[^a-z0-9]/g, "").startsWith(q) ? 0 : 2) + (t.can_place ? 0 : 1);
        tiles = [...tiles].sort((a, b) => score(a) - score(b) || a.champion.localeCompare(b.champion));
    }
    return tiles;
}
function autoRole(v, tile) {
    const cs = v.current_step;
    if (!cs || cs.phase !== "pick")
        return null;
    if (st.role)
        return st.role;
    if (tile) {
        // The champion's listed roles are in order of how it is usually played: prefer its main open role.
        const match = tile.roles.find(r => cs.open_roles.includes(r));
        if (match)
            return match;
    }
    return cs.open_roles[0] ?? null;
}
function poolOwners(v) {
    // champion -> ["GO Mid (comfort)", ...] across both teams, for the detail line and the pool dot
    const out = new Map();
    for (const team of v.pools)
        for (const p of team.players)
            for (const [tier, cs] of Object.entries(p.tiers)) {
                for (const c of cs) {
                    const list = out.get(c.champion) ?? [];
                    list.push(`${p.player} (${tier})`);
                    out.set(c.champion, list);
                }
            }
    return out;
}
function resetHl() {
    const v = st.view;
    st.hl = 0;
    if (!v)
        return;
    const i = visibleTiles(v).findIndex(t => t.can_place);
    if (i > 0)
        st.hl = i;
}
// ---------- render ----------
function render() {
    const v = st.view;
    if (!v)
        return;
    renderTop(v);
    renderStrip(v);
    renderConflicts(v);
    renderWinbar();
    renderTeam($("panel-blue"), v, "blue");
    renderTeam($("panel-red"), v, "red");
    renderStep(v);
    renderRoleControls(v);
    renderGrid();
    renderPools(v);
    renderFoot(v);
}
function renderTop(v) {
    const sel = $("series-select");
    void api("/api/series").then(items => {
        fill(sel, ...items.map(s => h("option", { value: s.id, selected: s.id === v.series.id }, `${s.mode === "plan" ? "PLAN · " : ""}${s.id} · ${s.teams.join(" vs ")} · ${s.format.toUpperCase()}`)));
    });
    const badge = $("mode-badge");
    badge.className = `badge ${v.series.mode}`;
    badge.textContent = v.series.mode === "plan" ? "Plan mode" : "Live";
    badge.title = v.series.mode === "plan" ? "A what-if branch. Changes here never touch the live series." : "The real series record.";
    const us = $("us-select");
    fill(us, ...v.series.teams.map(t => h("option", { value: t, selected: t === v.series.us }, t)));
    $("source-banner").textContent = `${v.data_source.text} Source: ${v.data_source.label}, seed ${v.data_source.seed}.` +
        (v.series.label ? ` ${v.series.label}.` : "");
}
function renderStrip(v) {
    const [a, b] = v.series.teams;
    const tagFor = (t) => (t === v.series.us ? h("span", { class: "tag" }, "US") : null);
    fill($("scoreline"), h("span", { class: "team" }, a, tagFor(a)), h("span", { class: "score", "aria-label": `Score ${v.series.wins[a]} to ${v.series.wins[b]}` }, `${v.series.wins[a]} – ${v.series.wins[b]}`), h("span", { class: "team" }, b, tagFor(b)), h("span", { class: "meta" }, `${v.series.format.toUpperCase()} · `, h("button", { class: "rules-link", type: "button", onclick: () => showRules(v.ruleset) }, v.ruleset.name), v.series.decided ? ` · ${v.series.decided} won the series` : ""));
    const tabs = [];
    for (let n = 1; n <= v.series.max_games; n++) {
        const g = v.games.find(x => x.number === n);
        if (!g) {
            tabs.push(h("div", { class: "game-tab future", "aria-disabled": "true" }, h("span", { class: "gt-n" }, `Game ${n}`), h("span", { class: "gt-s" }, "not started")));
            continue;
        }
        const status = g.winner ? `${g.winner === v.series.us ? "W" : "L"} · ${g.winner}` : g.locked ? "locked" : g.state === "complete" ? "draft done" : `${g.steps_done}/${v.steps.length}`;
        const cls = ["game-tab", g.winner ? (g.winner === v.series.us ? "won-us" : "won-them") : ""].join(" ");
        tabs.push(h("button", {
            class: cls, type: "button", "aria-current": n === v.viewing ? "true" : "false",
            title: `Game ${n}: ${g.blue} blue, ${g.red} red`,
            onclick: () => { st.viewing = n; void load(); },
        }, h("span", { class: "gt-n" }, `Game ${n}${g.locked ? " 🔒" : ""}`), h("span", { class: "gt-s" }, status)));
    }
    fill($("game-tabs"), ...tabs);
    const actions = [];
    if (v.can_start_game) {
        actions.push(h("button", { class: "btn primary", type: "button", onclick: () => startGameDialog(v) }, `Start Game ${v.next_game}`));
    }
    actions.push(h("button", {
        class: "btn ghost", type: "button", title: "Copy the series up to this game into a what-if branch",
        onclick: () => void act(() => post(`/api/series/${v.series.id}/branch`, { upto_game: v.viewing }), "Plan branch created. The live series is unchanged."),
    }, "Plan from here"));
    if (v.series.mode === "plan") {
        actions.push(h("button", {
            class: "btn danger", type: "button",
            onclick: async () => {
                if (!confirm(`Delete plan branch ${v.series.id}? The live series is not affected.`))
                    return;
                try {
                    await api(`/api/series/${v.series.id}`, { method: "DELETE" });
                    st.viewing = null;
                    await load("demo", null);
                    toast("Plan branch deleted.", true);
                }
                catch (e) {
                    toast(e.message);
                }
            },
        }, "Delete branch"));
    }
    fill($("series-actions"), ...actions);
}
function renderConflicts(v) {
    const el = $("conflicts");
    el.hidden = v.conflicts.length === 0;
    if (!v.conflicts.length)
        return;
    fill(el, h("h3", {}, `${plural(v.conflicts.length, "pick")} now break the Fearless locks`), h("ul", {}, ...v.conflicts.map(c => h("li", {}, `Game ${c.game}: ${c.text}`))));
}
function renderWinbar() {
    // F4 is not built: per the spec, hide the bar and say why instead of showing a placeholder number.
    fill($("winbar"), h("strong", {}, "Win estimate hidden."), "No trained win-probability model yet (F4). The bar appears once a model is trained on match data, with its version and calibration.");
}
function renderTeam(el, v, side) {
    const g = v.game;
    const team = g ? (side === "blue" ? g.blue : g.red) : (side === "blue" ? v.series.teams[0] : v.series.teams[1]);
    const actions = g ? g.actions.filter(a => a.side === side) : [];
    const bans = actions.filter(a => a.phase === "ban");
    const picks = actions.filter(a => a.phase === "pick");
    const cs = v.current_step;
    const nowBan = cs && cs.side === side && cs.phase === "ban" ? bans.length : -1;
    const nowPick = cs && cs.side === side && cs.phase === "pick" ? picks.length : -1;
    const totalBans = v.steps.filter(s => s.side === side && s.phase === "ban").length;
    const totalPicks = v.steps.filter(s => s.side === side && s.phase === "pick").length;
    const banEls = Array.from({ length: totalBans }, (_, i) => {
        const a = bans[i];
        return h("div", { class: `ban${a ? " filled" : ""}${i === nowBan ? " slot-now" : ""}`, title: a ? `Ban: ${a.champion}` : `Ban ${i + 1}` }, a ? a.champion : "");
    });
    const pickEls = Array.from({ length: totalPicks }, (_, i) => {
        const a = picks[i];
        return h("div", { class: `pick${a ? " filled" : ""}${i === nowPick ? " slot-now" : ""}` }, h("span", { class: "role" }, a?.role ?? (i === nowPick ? "now" : `pick ${i + 1}`)), h("span", {}, h("div", { class: "champ" }, a ? a.champion : "—"), a?.player ? h("div", { class: "player" }, a.player) : null));
    });
    fill(el, h("div", { class: "tp-head" }, h("span", {}, h("span", { class: "tp-name" }, team), team === v.series.us ? h("span", { class: "tp-us" }, "US") : null), h("span", { class: "tp-side" }, `${side} side`)), h("div", { class: "tp-label" }, "Bans"), h("div", { class: "bans" }, ...banEls), h("div", { class: "tp-label" }, "Picks"), h("div", { class: "picks" }, ...pickEls), h("div", { class: "tp-locks" }, `${plural(v.locked_count[team] ?? 0, "champion")} locked for ${team} by earlier games.`));
}
function renderStep(v) {
    const el = $("step-banner");
    const g = v.game;
    const cs = v.current_step;
    const buttons = [];
    if (g && !g.locked) {
        buttons.push(h("button", { class: "btn small", type: "button", disabled: g.actions.length === 0, title: "Undo (Ctrl/⌘+Z)", onclick: () => void undo() }, "Undo"));
        buttons.push(h("button", { class: "btn small", type: "button", title: "Redo (Ctrl/⌘+Shift+Z)", onclick: () => void redo() }, "Redo"));
        buttons.push(h("button", { class: "btn small primary", type: "button", disabled: g.state !== "complete", onclick: () => lockDialog(v) }, `Lock Game ${g.number}`));
    }
    else if (g && g.locked) {
        buttons.push(h("button", { class: "btn small", type: "button", onclick: () => reopenDialog(v) }, `Reopen Game ${g.number}`));
    }
    el.className = `step-banner ${cs ? cs.side : ""}`;
    let main;
    let sub;
    if (!g) {
        main = "No game started";
        sub = "Start Game 1 to begin the draft.";
    }
    else if (g.locked) {
        main = `Game ${g.number} is locked${g.winner ? `: ${g.winner} won` : ""}`;
        sub = `Its picks now lock champions in later games under ${v.ruleset.name}. Reopening needs a reason, which goes in the log.`;
    }
    else if (!cs) {
        main = `Game ${g.number} draft complete`;
        sub = "Lock the game (and record the winner) to apply its Fearless locks to the next game.";
    }
    else {
        const n = v.steps.filter(s => s.side === cs.side && s.phase === cs.phase).length;
        main = `${cs.team} ${cs.phase} ${cs.slot} of ${n}`;
        sub = `Game ${g.number} · ${cs.block} · ${cs.side} side · step ${cs.index + 1} of ${v.steps.length}`;
    }
    fill(el, h("div", {}, h("div", { class: "sb-main" }, main), h("div", { class: "sb-sub" }, sub)), h("div", { class: "sb-actions" }, ...buttons));
    const done = g ? g.actions.length : 0;
    fill($("timeline"), ...v.steps.map((s, i) => {
        const gap = i > 0 && v.steps[i - 1].phase !== s.phase;
        const cls = [`tl-${s.phase}`, s.side, i < done ? "done" : "", cs && i === cs.index ? "now" : "", gap ? "gap" : ""].join(" ");
        const a = g?.actions[i];
        return h("li", { class: cls, title: `${i + 1}. ${s.side} ${s.phase}${a ? `: ${a.champion}` : ""}` });
    }));
}
function renderRoleControls(v) {
    fill($("role-filter"), h("button", { class: "chip", type: "button", "aria-pressed": st.roleFilter === null ? "true" : "false", onclick: () => { st.roleFilter = null; resetHl(); renderRoleControls(v); renderGrid(); } }, "All"), ...ROLES.map(r => h("button", {
        class: "chip", type: "button", "aria-pressed": st.roleFilter === r ? "true" : "false",
        onclick: () => { st.roleFilter = st.roleFilter === r ? null : r; resetHl(); renderRoleControls(v); renderGrid(); },
    }, r)));
    const cs = v.current_step;
    const el = $("role-pick");
    if (!cs || cs.phase !== "pick") {
        fill(el);
        return;
    }
    const tiles = visibleTiles(v);
    const role = autoRole(v, tiles[st.hl]);
    fill(el, h("span", {}, `Role for this pick${st.role ? "" : " (automatic)"}:`), ...ROLES.map((r, i) => h("button", {
        class: "chip", type: "button", disabled: !cs.open_roles.includes(r),
        "aria-pressed": role === r ? "true" : "false", title: `Alt+${i + 1}`,
        onclick: () => { st.role = st.role === r ? null : r; renderRoleControls(v); renderDetail(); },
    }, r)));
}
function renderGrid() {
    const v = st.view;
    if (!v)
        return;
    const tiles = visibleTiles(v);
    if (st.hl >= tiles.length)
        st.hl = Math.max(0, tiles.length - 1);
    const owners = poolOwners(v);
    const grid = $("grid");
    if (!tiles.length) {
        fill(grid, h("div", { class: "grid-empty" }, `No champion matches “${st.query}”.`));
        renderDetail();
        return;
    }
    const live = !!v.current_step;
    fill(grid, ...tiles.map((t, i) => {
        const status = t.status === "picked_this_game" ? `${t.side === "blue" ? "Blue" : "Red"} pick`
            : t.since_game && t.status.startsWith("locked") ? `${STATUS_TEXT[t.status]} · G${t.since_game}` : STATUS_TEXT[t.status];
        const blocked = live && !t.can_place;
        const cls = ["tile", `s-${t.status}`, t.side ? `side-${t.side}` : "", blocked ? "blocked" : "", i === st.hl ? "hl" : "", owners.has(t.champion) ? "in-pool" : ""].join(" ");
        return h("button", {
            class: cls, type: "button", role: "option", "aria-selected": i === st.hl ? "true" : "false",
            "aria-disabled": blocked ? "true" : "false", "data-i": i,
            "aria-label": `${t.champion}, ${status}${t.blocked ? `. ${t.blocked}` : ""}`,
            onmouseenter: () => { st.hover = t.champion; renderDetail(); },
            onmouseleave: () => { st.hover = null; renderDetail(); },
            onclick: () => { st.hl = i; void place(t); },
        }, h("span", { class: "t-name" }, t.champion), h("span", { class: "t-sub" }, h("span", {}, t.roles.slice(0, 2).join("/")), h("span", { class: "t-status" }, status)));
    }));
    const hl = grid.querySelector(".tile.hl");
    if (hl && st.query)
        hl.scrollIntoView({ block: "nearest" });
    renderDetail();
}
function renderDetail() {
    const v = st.view;
    if (!v)
        return;
    const tiles = visibleTiles(v);
    const t = (st.hover && v.grid.find(x => x.champion === st.hover)) || tiles[st.hl];
    const el = $("detail");
    if (!t) {
        fill(el, "Type to search. Enter places the highlighted champion.");
        return;
    }
    const owners = poolOwners(v).get(t.champion);
    const cs = v.current_step;
    const parts = [h("strong", {}, t.champion), ` · ${t.roles.join(", ")}`];
    if (cs) {
        if (t.can_place) {
            const r = cs.phase === "pick" ? autoRole(v, t) : null;
            parts.push(` · Enter: ${cs.team} ${cs.phase}s ${t.champion}${r ? ` as ${r}` : ""}`);
        }
        else if (t.blocked) {
            parts.push(" · ", h("span", { class: "blocked-msg" }, t.blocked));
        }
    }
    const notes = t.notes.filter(n => n !== t.blocked);
    if (notes.length)
        parts.push(h("div", {}, notes.join(" · ")));
    parts.push(h("div", {}, owners ? `In pool: ${owners.join(", ")}` : "In no player's pool."));
    fill(el, ...parts);
}
function renderPools(v) {
    fill($("pools"), ...v.pools.map(team => {
        const head = h("h3", {}, h("span", {}, team.team, team.team === v.series.us ? " (us)" : ""), h("span", { class: "muted" }, team.has_pool ? `pool source: ${team.sources.join(", ")}` : "no pool"));
        if (!team.has_pool) {
            return h("div", { class: "pool-team" }, head, h("p", { class: "no-pool" }, "No pool entered for this team, so nothing to show. Pool import is F10."));
        }
        return h("div", { class: "pool-team" }, head, ...team.players.map(p => {
            const comfortLeft = p.left["comfort"] ?? 0;
            return h("div", { class: "pool-row" }, h("div", { class: "pool-who" }, h("div", { class: "role" }, p.role), h("div", {}, p.player), p.has_pool ? h("div", { class: `left${comfortLeft <= 1 ? " low" : ""}` }, `${comfortLeft} comfort left`) : h("div", { class: "no-pool" }, "no pool")), h("div", { class: "pool-tiers" }, ...Object.entries(p.tiers).filter(([, cs]) => cs.length).map(([tier, cs]) => h("div", { class: "tier" }, h("span", { class: "tier-name" }, tier), ...cs.map(c => h("span", { class: `pc ${tier} s-${c.state}`, title: c.why ?? "available" }, c.champion))))));
        }));
    }));
}
function renderFoot(v) {
    fill($("foot-rules"), `Rule set ${v.ruleset.name} (source: ${v.ruleset.source}; effective date: ${v.ruleset.effective_date}). Champion list v${v.champions.version}, patch ${v.champions.patch}, ${v.champions.count} champions.`);
    fill($("legend"), h("span", {}, h("i", { class: "l-avail" }), "Open"), h("span", {}, h("i", { class: "l-us" }), "Locked for us (soft Fearless)"), h("span", {}, h("i", { class: "l-them" }), "Locked for them"), h("span", {}, h("i", { class: "l-both" }), "Gone for both (hard Fearless) · G = game that locked it"), h("span", {}, h("i", { class: "l-pool" }), "In a player's pool"));
}
// ---------- actions ----------
async function place(t) {
    const v = st.view;
    if (!v || !t)
        return;
    if (!v.current_step) {
        toast(v.game?.locked ? `Game ${v.game.number} is locked. Reopen it to change it.` : "No step to fill.");
        return;
    }
    if (!t.can_place) {
        toast(t.blocked ?? `${t.champion} cannot be placed now.`);
        return;
    }
    const role = v.current_step.phase === "pick" ? autoRole(v, t) : null;
    await act(() => post(`/api/series/${v.series.id}/place`, { champion: t.champion, role, game: v.viewing }));
    st.query = "";
    $("search").value = "";
    resetHl();
    renderGrid();
}
const undo = () => st.view && act(() => post(`/api/series/${st.seriesId}/undo`, { game: st.viewing }));
const redo = () => st.view && act(() => post(`/api/series/${st.seriesId}/redo`, { game: st.viewing }));
// ---------- dialogs ----------
function openDialog(title, body, onSubmit, submitText = "Save") {
    const dlg = $("dlg");
    const form = h("form", { method: "dialog" }, h("h2", {}, title), ...body, h("div", { class: "actions" }, h("button", { class: "btn ghost", type: "button", onclick: () => dlg.close() }, "Cancel"), h("button", { class: "btn primary", type: "submit" }, submitText)));
    form.addEventListener("submit", async (ev) => {
        ev.preventDefault();
        try {
            await onSubmit(new FormData(form));
            dlg.close();
        }
        catch (e) {
            toast(e.message);
        }
    });
    fill(dlg, form);
    dlg.showModal();
    form.querySelector("input, select, textarea")?.focus();
}
function field(label, control) {
    return h("label", { class: "field" }, h("span", {}, label), control);
}
function lockDialog(v) {
    const g = v.game;
    const sel = h("select", { name: "winner" }, h("option", { value: "" }, "Not recorded"), ...v.series.teams.map(t => h("option", { value: t }, t)));
    openDialog(`Lock Game ${g.number}`, [
        h("p", { class: "muted" }, `Locking applies this game's picks as ${v.ruleset.name} locks for later games.`),
        field("Winner", sel),
    ], async (fd) => {
        setView(await post(`/api/series/${v.series.id}/lock`, { game: g.number, winner: fd.get("winner") || null }));
        toast(`Game ${g.number} locked.`, true);
    }, "Lock game");
}
function reopenDialog(v) {
    const g = v.game;
    openDialog(`Reopen Game ${g.number}`, [
        h("p", { class: "muted" }, "A reason is required and is kept in the series log. Later games may show conflicts if you change picks."),
        field("Reason", h("textarea", { name: "reason", required: true, maxlength: 300, placeholder: "e.g. Pick order was entered wrong: Ahri was red's pick, not blue's." })),
    ], async (fd) => {
        setView(await post(`/api/series/${v.series.id}/reopen`, { game: g.number, reason: String(fd.get("reason") ?? "") }));
        toast(`Game ${g.number} reopened. Reason logged.`, true);
    }, "Reopen");
}
function startGameDialog(v) {
    const sel = h("select", { name: "blue" }, ...v.series.teams.map(t => h("option", { value: t, selected: t === v.suggested_blue }, t)));
    openDialog(`Start Game ${v.next_game}`, [
        field("Blue side", sel),
        h("p", { class: "muted small" }, "Suggested: the loser of the last game, a common side-selection convention. Check your league's rules."),
    ], async (fd) => {
        setView(await post(`/api/series/${v.series.id}/start`, { blue: fd.get("blue") }));
        $("search").focus();
    }, "Start");
}
function rulesCard(rs) {
    const val = (x) => (x === "not set" ? h("span", { class: "not-set" }, "not set") : String(x));
    return h("div", { class: "rs-card" }, h("dl", {}, h("dt", {}, "Name"), h("dd", {}, rs.name), h("dt", {}, "Fearless mode"), h("dd", {}, val(rs.fearless_mode)), h("dt", {}, "Bans carry over"), h("dd", {}, val(rs.bans_carry_over === true ? "yes" : rs.bans_carry_over === false ? "no" : rs.bans_carry_over)), h("dt", {}, "Draft steps"), h("dd", {}, val(rs.steps)), h("dt", {}, "Source"), h("dd", {}, val(rs.source)), h("dt", {}, "Effective date"), h("dd", {}, val(rs.effective_date)), h("dt", {}, "Description"), h("dd", {}, val(rs.description))));
}
function showRules(rs) {
    const dlg = $("dlg");
    fill(dlg, h("h2", {}, `Rule set: ${rs.name}`), rulesCard(rs), h("p", { class: "muted small" }, "Rule sets are data files. A missing value shows as “not set” and is never filled with a default."), h("div", { class: "actions" }, h("button", { class: "btn primary", type: "button", onclick: () => dlg.close() }, "Close")));
    dlg.showModal();
}
async function newSeriesDialog() {
    const meta = st.meta ?? (st.meta = await api("/api/meta"));
    const teamOpts = (sel) => meta.teams.map(t => h("option", { value: t.name, selected: t.name === sel }, t.name));
    const listId = "team-list";
    const dl = h("datalist", { id: listId }, ...teamOpts(""));
    const a = h("input", { type: "text", name: "team_a", list: listId, required: true, value: meta.teams[0]?.name ?? "", maxlength: 40 });
    const b = h("input", { type: "text", name: "team_b", list: listId, required: true, value: meta.teams[1]?.name ?? "", maxlength: 40 });
    const rsSel = h("select", { name: "ruleset" }, ...meta.rulesets.map(r => h("option", { value: r.name, selected: r.name === "hard_fearless" }, r.name)));
    const card = h("div", {});
    const showCard = () => fill(card, rulesCard(meta.rulesets.find(r => r.name === rsSel.value) ?? meta.rulesets[0]));
    rsSel.addEventListener("change", showCard);
    showCard();
    const id = `series-${Date.now().toString(36).slice(-5)}`;
    openDialog("New series", [
        dl,
        h("div", { class: "row" }, field("Team A (us)", a), field("Team B", b)),
        h("p", { class: "muted small" }, "Pick a sample team to get its generated player pools, or type a new name (no pool until F10 import)."),
        h("div", { class: "row" }, field("Format", h("select", { name: "format" }, ...meta.formats.map(f => h("option", { value: f, selected: f === "bo5" }, f.toUpperCase())))), field("Rule set", rsSel)),
        card,
        h("div", { class: "row" }, field("Game 1 blue side", h("select", { name: "blue" }, h("option", { value: "a" }, "Team A"), h("option", { value: "b" }, "Team B"))), field("Series id", h("input", { type: "text", name: "id", value: id, required: true, pattern: "[A-Za-z0-9_-]+", maxlength: 40 }))),
    ], async (fd) => {
        const ta = String(fd.get("team_a")).trim();
        const tb = String(fd.get("team_b")).trim();
        st.viewing = null;
        setView(await post("/api/series", {
            id: fd.get("id"), format: fd.get("format"), ruleset: fd.get("ruleset"),
            team_a: ta, team_b: tb, us: ta, blue: fd.get("blue") === "b" ? tb : ta,
        }));
        toast("Series created. Game 1 is open.", true);
        $("search").focus();
    }, "Create series");
}
// ---------- log drawer ----------
async function loadLog() {
    const entries = await api(`/api/series/${encodeURIComponent(st.seriesId)}/log`);
    $("log-export").href = `/api/series/${encodeURIComponent(st.seriesId)}/log.jsonl`;
    fill($("log-list"), ...entries.slice().reverse().map(e => h("li", {}, h("div", { class: "l-head" }, h("span", {}, `#${e.seq} ${e.action}`), h("span", {}, `${e.actor} · ${e.at.replace("T", " ").replace("+00:00", "Z")}`)), h("div", {}, e.detail), e.reason ? h("div", { class: "l-reason" }, `Reason: ${e.reason}`) : null)));
}
function toggleLog(open) {
    const d = $("log-drawer");
    const show = open ?? d.hidden;
    d.hidden = !show;
    $("btn-log").setAttribute("aria-expanded", String(show));
    if (show)
        void loadLog();
}
// ---------- keyboard ----------
function columns() {
    const grid = $("grid");
    const first = grid.querySelector(".tile");
    if (!first)
        return 1;
    const top = first.offsetTop;
    let n = 0;
    for (const el of Array.from(grid.querySelectorAll(".tile"))) {
        if (el.offsetTop !== top)
            break;
        n++;
    }
    return Math.max(1, n);
}
function wireKeys() {
    const search = $("search");
    search.addEventListener("input", () => { st.query = search.value; resetHl(); st.hover = null; renderGrid(); if (st.view)
        renderRoleControls(st.view); });
    search.addEventListener("keydown", ev => {
        const v = st.view;
        if (!v)
            return;
        const n = visibleTiles(v).length;
        const move = (d) => { ev.preventDefault(); st.hl = Math.min(n - 1, Math.max(0, st.hl + d)); st.hover = null; renderGrid(); renderRoleControls(v); };
        if (ev.key === "Enter") {
            ev.preventDefault();
            void place(visibleTiles(v)[st.hl]);
        }
        else if (ev.key === "Escape") {
            search.value = "";
            st.query = "";
            resetHl();
            renderGrid();
        }
        else if (ev.key === "ArrowRight")
            move(1);
        else if (ev.key === "ArrowLeft" && (search.value === "" || search.selectionStart === search.value.length))
            move(-1);
        else if (ev.key === "ArrowDown")
            move(columns());
        else if (ev.key === "ArrowUp")
            move(-columns());
    });
    $("only-open").addEventListener("change", ev => { st.onlyOpen = ev.target.checked; resetHl(); renderGrid(); });
    document.addEventListener("keydown", ev => {
        const target = ev.target;
        const typing = target.tagName === "TEXTAREA" || (target.tagName === "INPUT" && target.id !== "search") || target.tagName === "SELECT";
        if ($("dlg").open || typing)
            return;
        const mod = ev.metaKey || ev.ctrlKey;
        if (ev.key === "/" && target.id !== "search") {
            ev.preventDefault();
            search.focus();
            search.select();
            return;
        }
        if (mod && ev.key.toLowerCase() === "z" && !(target.id === "search" && search.value)) {
            ev.preventDefault();
            void (ev.shiftKey ? redo() : undo());
            return;
        }
        if (ev.altKey && /^Digit[1-5]$/.test(ev.code) && st.view?.current_step?.phase === "pick") {
            ev.preventDefault();
            const r = ROLES[Number(ev.code.slice(5)) - 1];
            if (st.view.current_step.open_roles.includes(r)) {
                st.role = r;
                renderRoleControls(st.view);
                renderDetail();
            }
            else
                toast(`${st.view.current_step.team} already has a ${r} pick this game.`);
        }
        if (ev.key === "Escape" && !$("log-drawer").hidden)
            toggleLog(false);
    });
}
// ---------- boot ----------
function wire() {
    $("series-select").addEventListener("change", ev => { st.viewing = null; void load(ev.target.value, null).catch(e => toast(e.message)); });
    $("us-select").addEventListener("change", ev => { void load(st.seriesId, st.viewing, ev.target.value); });
    $("btn-new").addEventListener("click", () => void newSeriesDialog());
    $("btn-log").addEventListener("click", () => toggleLog());
    $("log-close").addEventListener("click", () => toggleLog(false));
    wireKeys();
}
wire();
load().then(() => $("search").focus()).catch(e => toast(`Could not load the draft: ${e.message}`));
