// Rift Tessera Draft Room (F3, F12 UI). Renders the server's draft view; holds no draft rules itself.

import { $, api, type Child, type DataSource, fill, formatName, h, linkPages, plural, post, RULE_MEANS, ruleName, showSource, sourceLine, toast } from "./common.js";
import { type GuideStep, initHelp, refreshGuide, setGuide, startGuide, term } from "./help.js";
import { champCard } from "./macro.js";

// ---------- types (mirror rifttessera/series/view.py) ----------

type Side = "blue" | "red";
type PhaseName = "ban" | "pick";
type Status = "available" | "locked_for_us" | "locked_for_them" | "locked_for_both" | "banned_this_game" | "picked_this_game";

interface RuleSetView {
  name: string; description: string; fearless_mode: string; bans_carry_over: boolean | string;
  source: string; effective_date: string; steps: number | string; missing_fields: string[];
}
interface StepLabel { index: number; phase: PhaseName; side: Side; block: string; slot: number; }
interface CurrentStep extends StepLabel { team: string; open_roles: string[]; }
interface GameSummary { number: number; blue: string; red: string; locked: boolean; winner: string | null; state: string; steps_done: number; }
interface Action { index: number; phase: PhaseName; side: Side; team: string; champion: string; role: string | null; player: string | null; }
interface GameView extends GameSummary { actions: Action[]; can_redo: boolean; }
interface Tile { champion: string; roles: string[]; status: Status; since_game: number | null; side: Side | null; notes: string[]; can_place: boolean; blocked: string | null; }
interface PoolChamp { champion: string; state: "available" | "locked" | "banned" | "picked" | "taken"; why: string | null; source: string; }
interface PoolPlayer { player: string; role: string; has_pool: boolean; tiers: Record<string, PoolChamp[]>; left: Record<string, number>; }
interface PoolTeam { team: string; has_pool: boolean; sources: string[]; players: PoolPlayer[]; }
interface Conflict { game: number; team: string; champion: string; text: string; }
interface View {
  series: { id: string; format: string; max_games: number; mode: "live" | "plan"; teams: [string, string]; us: string; them: string;
            wins: Record<string, number>; decided: string | null; label: string };
  ruleset: RuleSetView; steps: StepLabel[]; games: GameSummary[]; game: GameView | null; viewing: number;
  current_step: CurrentStep | null; can_start_game: boolean; next_game: number | null; suggested_blue: string;
  grid: Tile[]; locked_count: Record<string, number>; pools: PoolTeam[]; conflicts: Conflict[];
  champions: { version: number; patch: string; count: number };
  data_source: DataSource;
  win: WinView;
}
interface WinFactor { key: string; label: string; blue: number; red: number; weight: number; points: number; favours: Side | null; }
interface Candidate { p_blue: number; role: string | null; points_for_acting: number; }
type WinView =
  | { available: false; reason: string }
  | { available: true; p_blue: number; version: string; label: string; base: number; factors: WinFactor[];
      blue_team: string; red_team: string; winner: string | null; steps_done: number; uses_draft: boolean; candidates: Record<string, Candidate> };
interface ModelCard {
  version: string; label: string; method: string; sources: string[]; ridge: number; intercept: number;
  training: { series: number; games: number; states: number; patches: string[]; first_date: string; last_date: string };
  holdout: { series: number; games: number; first_date: string | null; last_date: string | null; accuracy_full_draft: number | null;
             brier_full_draft: number | null; brier_before_draft: number | null; brier_baseline: number | null; baseline_text: string };
  calibration: { lo: number; hi: number; games: number; mean_predicted: number | null; observed: number | null }[];
  features: { key: string; label: string; description: string; weight: number }[];
  note?: string;
  draft_test?: { brier_without: number; brier_with: number; gain: number; gain_low: number; gain_high: number; used: boolean };
  generator?: { text: string; comfort_edge_points: number; blue_edge_points: number };
}
interface DenyRec { kind: "pick" | "ban"; champion: string; score: number; headline: string; evidence: string[]; low_sample: boolean; }
interface DenyView {
  label: string; game: number; us: string; them: string; fearless_mode: string; seed: number; runs: number;
  notes: string[]; our_turn: { phase: string } | null; scouting_games: number; picks: DenyRec[]; bans: DenyRec[];
}
interface Meta { teams: { name: string; has_pool: boolean }[]; rulesets: RuleSetView[]; formats: string[]; roles: string[]; }
interface SeriesItem { id: string; format: string; mode: string; teams: string[]; ruleset: string; games: number; label: string; name: string; }
interface LogEntry { seq: number; series_id: string; action: string; detail: string; actor: string; at: string; reason: string | null; }

// ---------- state ----------

const ROLES = ["top", "jungle", "mid", "bot", "support"];
const STATUS_TEXT: Record<Status, string> = {
  available: "Open",
  locked_for_us: "Locked: us",
  locked_for_them: "Locked: them",
  locked_for_both: "Gone",
  banned_this_game: "Banned",
  picked_this_game: "Picked",
};

const st = {
  seriesId: new URLSearchParams(location.search).get("series") ?? "demo",
  viewing: null as number | null,
  view: null as View | null,
  meta: null as Meta | null,
  query: "",
  roleFilter: null as string | null,
  onlyOpen: false,
  role: null as string | null, // chosen role for the current pick; null = automatic
  hl: 0,
  hover: null as string | null,
  busy: false,
  deny: null as DenyView | null,
  denyFor: "",     // the view state the latest request is for
  denyGot: "",     // the view state the result or error is for
  denyError: "",
  denyOpen: new Set<string>(),
};
let denyTimer = 0;
let denySeq = 0;


async function load(seriesId = st.seriesId, game: number | null = st.viewing, us?: string): Promise<void> {
  const q = new URLSearchParams();
  if (game !== null) q.set("game", String(game));
  if (us) q.set("us", us);
  const v = await api<View>(`/api/series/${encodeURIComponent(seriesId)}?${q}`);
  setView(v);
}

function setView(v: View): void {
  const changedGame = !st.view || st.view.viewing !== v.viewing || st.view.series.id !== v.series.id;
  st.view = v;
  st.seriesId = v.series.id;
  st.viewing = v.viewing;
  if (changedGame || !v.current_step || v.current_step.phase !== "pick") st.role = null;
  if (st.role && v.current_step && !v.current_step.open_roles.includes(st.role)) st.role = null;
  resetHl();
  render();
  scheduleDeny(v);
  if (!$("log-drawer").hidden) void loadLog();
}

// ---------- F6: deny recommendations ----------

function denyKey(v: View): string {
  return JSON.stringify([v.series.id, v.series.us, v.games.map(g => [g.number, g.locked, g.winner, g.steps_done]),
    v.game?.actions.map(a => a.champion)]);
}

function dismissed(): Set<string> {
  try { return new Set(JSON.parse(localStorage.getItem(`rt-deny-hidden:${st.seriesId}`) || "[]") as string[]); }
  catch { return new Set(); }
}
function pinned(): Set<string> {
  try { return new Set(JSON.parse(localStorage.getItem(`rt-deny-pinned:${st.seriesId}`) || "[]") as string[]); }
  catch { return new Set(); }
}
function toggleStored(kind: "hidden" | "pinned", id: string): void {
  const set = kind === "hidden" ? dismissed() : pinned();
  if (set.has(id)) set.delete(id); else set.add(id);
  localStorage.setItem(`rt-deny-${kind}:${st.seriesId}`, JSON.stringify([...set]));
  renderDeny();
}

function scheduleDeny(v: View): void {
  const key = denyKey(v);
  if (key === st.denyFor) return;
  st.denyFor = key;
  window.clearTimeout(denyTimer);
  renderDeny(true);
  // Placing several champions quickly should not start a forecast for each one.
  denyTimer = window.setTimeout(async () => {
    const seq = ++denySeq;
    try {
      const d = await api<DenyView>(`/api/series/${encodeURIComponent(v.series.id)}/deny?us=${encodeURIComponent(v.series.us)}`);
      if (seq !== denySeq) return;
      st.deny = d;
      st.denyGot = key;
      st.denyError = "";
    } catch (e) {
      if (seq !== denySeq) return;
      st.deny = null;
      st.denyGot = key;
      st.denyError = `Suggestions are not available: ${(e as Error).message}`;
      fill($("deny"), h("p", { class: "muted" }, st.denyError));
      refreshGuide();
      return;
    }
    renderDeny();
  }, 350);
}

/** The cards in the order shown: pinned first, dismissed left out. */
function shownRecs(recs: DenyRec[]): DenyRec[] {
  const hidden = dismissed();
  const pins = pinned();
  const id = (r: DenyRec) => `${r.kind}:${r.champion}`;
  return recs.filter(r => !hidden.has(id(r))).sort((a, b) => Number(pins.has(id(b))) - Number(pins.has(id(a))));
}

function renderDeny(loading = false): void {
  const el = $("deny");
  const d = st.deny;
  const v = st.view;
  if (!v) return;
  const head = h("div", { class: "deny-head" },
    h("h2", {}, "What to pick or ban next"),
    d ? h("span", { class: "muted small", title: `Simulation seed ${d.seed}` }, h("span", { class: "est" }, d.label),
      ` For Game ${d.game}. Based on ${plural(d.scouting_games, "past game")} of ${d.them} and ${d.runs} `, term("simulation", "simulated series")) : null,
    loading ? h("span", { class: "muted small" }, "updating…") : null,
    h("a", { class: "linkish small", href: `/prep?series=${encodeURIComponent(st.seriesId)}`, title: "Pinned moves go on the prep sheet" }, "Prep sheet"));
  if (!d) { fill(el, head, h("p", { class: "muted" }, "Working out what to deny…")); return; }
  const pins = pinned();
  const turn = d.our_turn ? `It is your turn to ${d.our_turn.phase}.${d.our_turn.phase === "ban" && d.picks.length ? " Start with the bans; the picks are for your next pick turn." : ""}`
    : d.picks.length || d.bans.length ? "It is not your turn. Use this to plan ahead." : "";
  const card = (r: DenyRec) => {
    const id = `${r.kind}:${r.champion}`;
    const open = st.denyOpen.has(id);
    return h("li", { class: `deny-card${pins.has(id) ? " pinned" : ""}` },
      h("div", { class: "deny-line" },
        h("button", { class: "deny-champ", type: "button", title: "Find in the grid", onclick: () => findChampion(r.champion) }, r.champion),
        r.low_sample ? h("span", { class: "chip warn" }, "low sample") : null,
        h("span", { class: "deny-actions" },
          h("button", { class: "linkish", type: "button", "aria-pressed": String(pins.has(id)), onclick: () => toggleStored("pinned", id) }, pins.has(id) ? "Pinned" : "Pin"),
          h("button", { class: "linkish", type: "button", onclick: () => toggleStored("hidden", id) }, "Dismiss"))),
      h("p", { class: "deny-headline" }, r.headline + "."),
      h("button", { class: "linkish small", type: "button", "aria-expanded": String(open),
        onclick: () => { if (open) st.denyOpen.delete(id); else st.denyOpen.add(id); renderDeny(); } }, open ? "Hide evidence" : "Evidence"),
      open ? h("ul", { class: "evidence" }, ...r.evidence.map(e => h("li", {}, e))) : null);
  };
  const column = (title: Child[], sub: Child[], recs: DenyRec[], empty: string) => {
    const sorted = shownRecs(recs);
    const nHidden = recs.length - sorted.length;
    return h("div", { class: "deny-col" }, h("h3", {}, ...title), h("p", { class: "muted small" }, ...sub),
      sorted.length ? h("ol", { class: "deny-list" }, ...sorted.map(card)) : h("p", { class: "muted small" }, empty),
      nHidden ? h("button", { class: "linkish small", type: "button", onclick: () => {
        localStorage.removeItem(`rt-deny-hidden:${st.seriesId}`); renderDeny(); } }, `Show ${nHidden} dismissed`) : null);
  };
  setTimeout(refreshGuide);
  fill(el, head,
    h("p", { class: "small" }, turn, ...(d.fearless_mode === "hard_fearless"
      ? [" If you pick a champion, ", d.them, " can't use it for the rest of the series. A ban lasts for this game only."] : [])),
    ...d.notes.map(n => h("p", { class: "note small" }, n)),
    h("div", { class: "deny-cols" },
      column([term("deny", "Deny"), " picks"], ["Take these yourself to leave an opponent short of ", term("comfort", "comfort picks"), " later. Ones your players can play come first. They are ranked by how likely the opponent is to pick it and how much losing it hurts them later."], d.picks, "No deny picks."),
      column([term("ban", "Bans"), " for this game"], ["What they are most likely to pick if nobody bans it. Based on their recent games and, where those are few, on what all teams pick."], d.bans, "No ban candidates.")));
}

function findChampion(name: string): void {
  const input = $<HTMLInputElement>("search");
  input.value = name;
  st.query = name;
  resetHl();
  renderGrid();
  input.focus();
}

async function act(fn: () => Promise<View>, ok?: string): Promise<void> {
  if (st.busy) return;
  st.busy = true;
  try {
    setView(await fn());
    if (ok) toast(ok, true); else $("toast").hidden = true; // an old error no longer applies
  } catch (e) {
    toast((e as Error).message);
    // The server no longer has this draft, for example after it restarted: show what it has now.
    if ((e as { status?: number }).status === 404) await load(st.seriesId, null).catch(() => load("demo", null)).then(
      () => toast("The server no longer has that draft, so this is the demo series as it is now."), () => undefined);
  } finally {
    st.busy = false;
  }
}


// ---------- derived ----------

function visibleTiles(v: View): Tile[] {
  const q = st.query.trim().toLowerCase().replace(/[^a-z0-9]/g, "");
  let tiles = v.grid;
  if (q) tiles = tiles.filter(t => t.champion.toLowerCase().replace(/[^a-z0-9]/g, "").includes(q));
  if (st.roleFilter) tiles = tiles.filter(t => t.roles.includes(st.roleFilter as string));
  if (st.onlyOpen && v.current_step) tiles = tiles.filter(t => t.can_place);
  if (q) {
    // Best match first: prefix matches, then placeable ones.
    const score = (t: Tile) => (t.champion.toLowerCase().replace(/[^a-z0-9]/g, "").startsWith(q) ? 0 : 2) + (t.can_place ? 0 : 1);
    tiles = [...tiles].sort((a, b) => score(a) - score(b) || a.champion.localeCompare(b.champion));
  }
  return tiles;
}

function autoRole(v: View, tile: Tile | undefined): string | null {
  const cs = v.current_step;
  if (!cs || cs.phase !== "pick") return null;
  if (st.role) return st.role;
  if (tile) {
    // The champion's listed roles are in order of how it is usually played: prefer its main open role.
    const match = tile.roles.find(r => cs.open_roles.includes(r));
    if (match) return match;
  }
  return cs.open_roles[0] ?? null;
}

function poolOwners(v: View): Map<string, string[]> {
  // champion -> ["GO Mid (comfort)", ...] across both teams, for the detail line and the pool dot
  const out = new Map<string, string[]>();
  for (const team of v.pools) for (const p of team.players) for (const [tier, cs] of Object.entries(p.tiers)) {
    for (const c of cs) {
      const list = out.get(c.champion) ?? [];
      list.push(`${p.player} (${tier})`);
      out.set(c.champion, list);
    }
  }
  return out;
}

function resetHl(): void {
  const v = st.view;
  st.hl = 0;
  if (!v) return;
  const i = visibleTiles(v).findIndex(t => t.can_place);
  if (i > 0) st.hl = i;
}

// ---------- render ----------

function render(): void {
  const v = st.view;
  if (!v) return;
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
  refreshGuide();
}

function renderTop(v: View): void {
  const sel = $<HTMLSelectElement>("series-select");
  void api<SeriesItem[]>("/api/series").then(items => {
    fill(sel, ...items.map(s => h("option", { value: s.id, selected: s.id === v.series.id },
      `${s.mode === "plan" ? `PLAN · ${s.name || s.id}` : s.id} · ${s.teams.join(" vs ")} · ${formatName(s.format)}`)));
  });
  const badge = $("mode-badge");
  badge.className = `badge ${v.series.mode}`;
  badge.textContent = v.series.mode === "plan" ? "Plan mode" : "Live";
  badge.title = v.series.mode === "plan" ? "A what-if branch. Changes here never touch the live series." : "The real series record.";
  const us = $<HTMLSelectElement>("us-select");
  fill(us, ...v.series.teams.map(t => h("option", { value: t, selected: t === v.series.us }, t)));
  showSource(v.data_source, v.series.label && v.data_source.seed === null ? ` ${v.series.label}.` : "");
  $("source-banner").title = `${sourceLine(v.data_source)}${v.series.label ? ` ${v.series.label}.` : ""}`;
}

function renderStrip(v: View): void {
  const [a, b] = v.series.teams;
  const tagFor = (t: string) => (t === v.series.us ? h("span", { class: "tag" }, "US") : null);
  fill($("scoreline"),
    h("span", { class: "team" }, a, tagFor(a)),
    h("span", { class: "score", "aria-label": `Score ${v.series.wins[a]} to ${v.series.wins[b]}` }, `${v.series.wins[a]} – ${v.series.wins[b]}`),
    h("span", { class: "team" }, b, tagFor(b)),
    h("span", { class: "meta" }, `${formatName(v.series.format)} · `,
      h("button", { class: "rules-link", type: "button", title: "What this rule means", onclick: () => showRules(v.ruleset) }, ruleName(v.ruleset.name)),
      v.series.decided ? ` · ${v.series.decided} won the series` : ""),
  );

  const tabs: HTMLElement[] = [];
  for (let n = 1; n <= v.series.max_games; n++) {
    const g = v.games.find(x => x.number === n);
    if (!g) {
      tabs.push(h("div", { class: "game-tab future", "aria-disabled": "true" },
        h("span", { class: "gt-n" }, `Game ${n}`), h("span", { class: "gt-s" }, "not started")));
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

  const scoutQ = new URLSearchParams({ team: v.series.them, us: v.series.us, series: v.series.id });
  linkPages(v.series.id);
  ($("nav-scout") as HTMLAnchorElement).href = `/scout?${new URLSearchParams({ team: v.series.them, us: v.series.us })}`;
  const actions: HTMLElement[] = [
    h("a", { class: "btn ghost", href: `/scout?${scoutQ}#forecast`, title: "Pool forecast for both teams, starting after this series' locked games" }, "Pool forecast"),
  ];
  if (v.can_start_game) {
    actions.push(h("button", { class: "btn primary", type: "button", onclick: () => startGameDialog(v) }, `Start Game ${v.next_game}`));
  }
  actions.push(h("button", {
    class: "btn ghost", type: "button", title: "Copy the series up to this game into a what-if branch",
    onclick: () => void act(() => post<View>(`/api/series/${v.series.id}/branch`, { upto_game: v.viewing }), "Plan branch created. The live series is unchanged."),
  }, "Plan from here"));
  if (v.series.mode === "plan") {
    actions.push(h("button", {
      class: "btn danger", type: "button",
      onclick: async () => {
        if (!confirm(`Delete plan branch ${v.series.id}? The live series is not affected.`)) return;
        try {
          await api(`/api/series/${v.series.id}`, { method: "DELETE" });
          st.viewing = null;
          await load("demo", null);
          toast("Plan branch deleted.", true);
        } catch (e) { toast((e as Error).message); }
      },
    }, "Delete branch"));
  }
  fill($("series-actions"), ...actions);
}

function renderConflicts(v: View): void {
  const el = $("conflicts");
  el.hidden = v.conflicts.length === 0;
  if (!v.conflicts.length) return;
  fill(el, h("h3", {}, `${plural(v.conflicts.length, "pick")} now break the Fearless locks`),
    h("ul", {}, ...v.conflicts.map(c => h("li", {}, `Game ${c.game}: ${c.text}`))));
}

const pts = (x: number) => `${x > 0 ? "+" : x < 0 ? "−" : "±"}${Math.abs(x).toFixed(1)}`;
const pctText = (p: number) => `${(p * 100).toFixed(1)}%`;

function previewChampion(v: View): string | null {
  if (v.win.available !== true || !v.current_step) return null;
  // Preview only what the user is pointing at: a hovered tile, or the highlighted one while searching.
  const t = (st.hover && v.grid.find(x => x.champion === st.hover)) || (st.query.trim() ? visibleTiles(v)[st.hl] : undefined);
  return t && v.win.candidates[t.champion] ? t.champion : null;
}

const FACTORS: Record<string, string> = { form: "recent results", rating: "team strength", score: "games already won" };

function renderWinbar(): void {
  const v = st.view;
  if (!v) return;
  const w = v.win;
  const el = $("winbar");
  if (w.available !== true) {
    // F4: with no trained model, hide the bar and say why instead of showing a placeholder number.
    el.className = "winbar off";
    fill(el, h("strong", {}, "Win estimate hidden."), ` ${w.reason}.`);
    return;
  }
  const champ = previewChampion(v);
  const cand = champ ? w.candidates[champ] : null;
  const shown = cand ? cand.p_blue : w.p_blue;
  const cs = v.current_step;
  const top = w.factors.filter(f => f.favours).slice(0, 4);
  el.className = `winbar on${cand ? " previewing" : ""}`;
  fill(el,
    h("div", { class: "wb-title" }, "Estimated chance of winning this game"),
    h("div", { class: "wb-row" },
      h("span", { class: "wb-team blue" }, h("span", { class: "wb-name" }, w.blue_team), h("span", { class: "wb-pct" }, pctText(shown))),
      h("div", { class: "wb-track", role: "img", "aria-label": `Estimated blue-side win chance ${pctText(shown)}${cand ? ` if ${champ} is placed` : ""}` },
        h("span", { class: "wb-blue", style: `width:${shown * 100}%` }),
        h("span", { class: "wb-mid", "aria-hidden": "true" }),
        cand ? h("span", { class: "wb-ghost", style: `left:${w.p_blue * 100}%`, title: `now ${pctText(w.p_blue)}` }) : null),
      h("span", { class: "wb-team red" }, h("span", { class: "wb-pct" }, pctText(1 - shown)), h("span", { class: "wb-name" }, w.red_team))),
    h("div", { class: "wb-meta" },
      h("span", { class: "est" }, w.label),
      cand && cs
        ? h("span", { class: "wb-preview" }, `If ${cs.team} ${cs.phase}s ${champ}${cand.role ? ` as ${cand.role}` : ""}: `,
            h("strong", { class: cand.points_for_acting >= 0 ? "up" : "down" }, `${pts(cand.points_for_acting)} percentage points for ${cs.team}`),
            cs.phase === "pick" && st.role && cand.role !== st.role ? h("span", { class: "muted" }, ` (estimate assumes ${cand.role}, not ${st.role})`) : null)
        : h("span", { class: "wb-why" }, "Why: ",
            ...(top.length ? top.map((f, i) => h("span", { class: `wb-f ${f.favours}`, title: `${f.label}: blue ${f.blue}, red ${f.red}` },
                `${i ? " · " : ""}${FACTORS[f.key] ?? f.label} ${pts(Math.abs(f.points))} percentage points for ${f.favours === "blue" ? w.blue_team : w.red_team}`)) : ["even so far"])),
      w.uses_draft ? null : h("span", { class: "muted", title: "Adding picks and bans did not measurably improve predictions on real matches. See the model card." },
        "Team strength only: picks don't move this"),
      w.uses_draft && cs?.phase === "ban" ? h("span", { class: "muted", title: "We found no measurable effect of bans, so only picks count." }, "Bans don't move this") : null,
      w.winner ? h("span", { class: "wb-result" }, `Result: ${w.winner} won`) : null,
      h("button", { class: "rules-link", type: "button", title: `Model ${w.version}`, onclick: () => void showModelCard() }, "How accurate is this?")));
}

function renderTeam(el: HTMLElement, v: View, side: Side): void {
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
    return h("div", { class: `pick${a ? " filled" : ""}${i === nowPick ? " slot-now" : ""}` },
      h("span", { class: "role" }, a?.role ?? (i === nowPick ? "now" : `pick ${i + 1}`)),
      h("span", {}, h("div", { class: "champ" }, a ? champCard(team, a.champion) : "—"), a?.player ? h("div", { class: "player" }, a.player) : null));
  });
  fill(el,
    h("div", { class: "tp-head" },
      h("span", {}, h("span", { class: "tp-name" }, team), team === v.series.us ? h("span", { class: "tp-us" }, "US") : null),
      h("span", { class: "tp-side" }, `${side} side`)),
    h("div", { class: "tp-label" }, term("ban", "Bans")), h("div", { class: "bans" }, ...banEls),
    h("div", { class: "tp-label" }, term("pick", "Picks")), h("div", { class: "picks" }, ...pickEls),
    h("div", { class: "tp-locks" }, `${plural(v.locked_count[team] ?? 0, "champion")} can't be used by ${team}: picked in earlier games.`));
}

/** What finishing a game changes for the next one; nothing when there is no next one. */
const carries = (v: View, game: number) => (v.series.decided || game >= v.series.max_games || !RULE_MEANS[v.ruleset.fearless_mode] ? "" : `${RULE_MEANS[v.ruleset.fearless_mode]} `);

function renderStep(v: View): void {
  const el = $("step-banner");
  const g = v.game;
  const cs = v.current_step;
  const buttons: HTMLElement[] = [];
  if (g && !g.locked) {
    buttons.push(h("button", { class: "btn small", type: "button", disabled: g.actions.length === 0, title: "Undo (Ctrl/⌘+Z)", onclick: () => void undo() }, "Undo"));
    buttons.push(h("button", { class: "btn small", type: "button", disabled: !g.can_redo, title: "Redo (Ctrl/⌘+Shift+Z)", onclick: () => void redo() }, "Redo"));
    buttons.push(h("button", { class: "btn small primary", type: "button", disabled: g.state !== "complete", onclick: () => lockDialog(v) }, `Lock Game ${g.number}`));
  } else if (g && g.locked) {
    buttons.push(h("button", { class: "btn small", type: "button", onclick: () => reopenDialog(v) }, `Reopen Game ${g.number}`));
  }
  el.className = `step-banner ${cs ? cs.side : ""}`;
  let main: string;
  let sub: string;
  if (!g) {
    main = "No game started";
    sub = "Start Game 1 to begin the draft.";
  } else if (g.locked) {
    main = `Game ${g.number} is locked${g.winner ? `: ${g.winner} won` : ""}`;
    sub = `${carries(v, g.number)}Reopening needs a reason, which goes in the log.`;
  } else if (!cs) {
    main = `Game ${g.number} draft complete`;
    sub = `Lock the game and record the winner. ${carries(v, g.number)}`;
  } else {
    const n = v.steps.filter(s => s.side === cs.side && s.phase === cs.phase).length;
    main = `${cs.team} to ${cs.phase}: ${cs.phase} ${cs.slot} of ${n}`;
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

function renderRoleControls(v: View): void {
  fill($("role-filter"),
    h("button", { class: "chip", type: "button", "aria-pressed": st.roleFilter === null ? "true" : "false", onclick: () => { st.roleFilter = null; resetHl(); renderRoleControls(v); renderGrid(); } }, "All"),
    ...ROLES.map(r => h("button", {
      class: "chip", type: "button", "aria-pressed": st.roleFilter === r ? "true" : "false",
      onclick: () => { st.roleFilter = st.roleFilter === r ? null : r; resetHl(); renderRoleControls(v); renderGrid(); },
    }, r)));

  const cs = v.current_step;
  const el = $("role-pick");
  if (!cs || cs.phase !== "pick") { fill(el); return; }
  const tiles = visibleTiles(v);
  const role = autoRole(v, tiles[st.hl]);
  fill(el, h("span", {}, `Role for this pick${st.role ? "" : " (automatic)"}:`),
    ...ROLES.map((r, i) => h("button", {
      class: "chip", type: "button", disabled: !cs.open_roles.includes(r),
      "aria-pressed": role === r ? "true" : "false", title: `Alt+${i + 1}`,
      onclick: () => { st.role = st.role === r ? null : r; renderRoleControls(v); renderDetail(); },
    }, r)));
}

function renderGrid(): void {
  const v = st.view;
  if (!v) return;
  const tiles = visibleTiles(v);
  if (st.hl >= tiles.length) st.hl = Math.max(0, tiles.length - 1);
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
    const cand = v.win.available === true ? v.win.candidates[t.champion] : undefined;
    const delta = cand && v.current_step?.phase === "pick" && Math.abs(cand.points_for_acting) >= 0.5 ? cand.points_for_acting : null;
    const cls = ["tile", `s-${t.status}`, t.side ? `side-${t.side}` : "", blocked ? "blocked" : "", i === st.hl ? "hl" : "", owners.has(t.champion) ? "in-pool" : ""].join(" ");
    return h("button", {
      class: cls, type: "button", role: "option", "aria-selected": i === st.hl ? "true" : "false",
      "aria-disabled": blocked ? "true" : "false", "data-i": i,
      "aria-label": `${t.champion}, ${status}${t.blocked ? `. ${t.blocked}` : ""}`,
      onmouseenter: () => { st.hover = t.champion; renderDetail(); renderWinbar(); },
      onmouseleave: () => { st.hover = null; renderDetail(); renderWinbar(); },
      onclick: () => { st.hl = i; void place(t); },
    }, h("span", { class: "t-name" }, t.champion), h("span", { class: "t-sub" }, h("span", {}, t.roles.slice(0, 2).join("/")), delta !== null
      ? h("span", { class: `t-status t-delta ${delta >= 0 ? "up" : "down"}`, title: `Estimated change for ${v.current_step?.team}` }, `${pts(delta)}`)
      : h("span", { class: "t-status" }, status)));
  }));
  const hl = grid.querySelector<HTMLElement>(".tile.hl");
  if (hl && st.query) hl.scrollIntoView({ block: "nearest" });
  renderDetail();
  renderWinbar();
}

function renderDetail(): void {
  const v = st.view;
  if (!v) return;
  const tiles = visibleTiles(v);
  const t = (st.hover && v.grid.find(x => x.champion === st.hover)) || tiles[st.hl];
  const el = $("detail");
  if (!t) { fill(el, "Type to search. Enter places the highlighted champion."); return; }
  const owners = poolOwners(v).get(t.champion);
  const cs = v.current_step;
  const parts: Child[] = [h("strong", {}, t.champion), ` · ${t.roles.join(", ")}`];
  if (cs) {
    if (t.can_place) {
      const r = cs.phase === "pick" ? autoRole(v, t) : null;
      parts.push(` · Enter: ${cs.team} ${cs.phase}s ${t.champion}${r ? ` as ${r}` : ""}`);
      const cand = v.win.available === true ? v.win.candidates[t.champion] : undefined;
      if (cand) parts.push(" · win chance ", h("strong", { class: cand.points_for_acting >= 0 ? "up" : "down" }, `${pts(cand.points_for_acting)} points`), ` for ${cs.team}`);
    } else if (t.blocked) {
      parts.push(" · ", h("span", { class: "blocked-msg" }, t.blocked));
    }
  }
  const notes = t.notes.filter(n => n !== t.blocked);
  if (notes.length) parts.push(h("div", {}, notes.join(" · ")));
  parts.push(h("div", {}, owners ? `In pool: ${owners.join(", ")}` : "In no player's pool."));
  fill(el, ...parts);
}

function renderPools(v: View): void {
  fill($("pools"), ...v.pools.map(team => {
    const head = h("h3", {}, h("span", {}, team.team, team.team === v.series.us ? " (us)" : ""),
      h("span", { class: "muted" }, team.has_pool ? `pool source: ${team.sources.join(", ")}` : "no pool"));
    if (!team.has_pool) {
      return h("div", { class: "pool-team" }, head, h("p", { class: "no-pool" }, "No pool entered for this team, so there is nothing to show. Add one on the Pools page."));
    }
    return h("div", { class: "pool-team" }, head, ...team.players.map(p => {
      const comfortLeft = p.left["comfort"] ?? 0;
      return h("div", { class: "pool-row" },
        h("div", { class: "pool-who" }, h("div", { class: "role" }, p.role), h("div", {}, p.player),
          p.has_pool ? h("div", { class: `left${comfortLeft <= 1 ? " low" : ""}` }, plural(comfortLeft, "comfort pick") + " left") : h("div", { class: "no-pool" }, "no pool")),
        h("div", { class: "pool-tiers" }, ...Object.entries(p.tiers).filter(([, cs]) => cs.length).map(([tier, cs]) =>
          h("div", { class: "tier" }, h("span", { class: "tier-name" }, tier),
            ...cs.map(c => h("span", { class: `pc ${tier} s-${c.state}`, title: c.why ?? "available" }, c.champion))))));
    }));
  }));
}

function renderFoot(v: View): void {
  fill($("foot-rules"), `Rules: ${ruleName(v.ruleset.name)} (source: ${v.ruleset.source}; effective date: ${v.ruleset.effective_date}). Champion list v${v.champions.version}, patch ${v.champions.patch}, ${v.champions.count} champions.`);
  fill($("legend"),
    h("span", {}, h("i", { class: "l-avail" }), "Open"),
    h("span", {}, h("i", { class: "l-us" }), "Used up by us (Soft Fearless)"),
    h("span", {}, h("i", { class: "l-them" }), "Used up by them"),
    h("span", {}, h("i", { class: "l-both" }), "Gone for both teams (Hard Fearless). G1 = picked in Game 1"),
    h("span", {}, h("i", { class: "l-pool" }), "In a player's pool"));
}

// ---------- actions ----------

async function place(t: Tile | undefined): Promise<void> {
  const v = st.view;
  if (!v || !t) return;
  if (!v.current_step) { toast(v.game?.locked ? `Game ${v.game.number} is locked. Reopen it to change it.` : "No step to fill."); return; }
  if (!t.can_place) { toast(t.blocked ?? `${t.champion} cannot be placed now.`); return; }
  const role = v.current_step.phase === "pick" ? autoRole(v, t) : null;
  await act(() => post<View>(`/api/series/${v.series.id}/place`, { champion: t.champion, role, game: v.viewing }));
  st.query = "";
  $<HTMLInputElement>("search").value = "";
  resetHl();
  renderGrid();
}

const undo = () => st.view && act(() => post<View>(`/api/series/${st.seriesId}/undo`, { game: st.viewing }));
const redo = () => st.view && act(() => post<View>(`/api/series/${st.seriesId}/redo`, { game: st.viewing }));

// ---------- dialogs ----------

function openDialog(title: string, body: HTMLElement[], onSubmit: (fd: FormData) => Promise<void>, submitText = "Save"): void {
  const dlg = $<HTMLDialogElement>("dlg");
  const form = h("form", { method: "dialog" }, h("h2", {}, title), ...body,
    h("div", { class: "actions" },
      h("button", { class: "btn ghost", type: "button", onclick: () => dlg.close() }, "Cancel"),
      h("button", { class: "btn primary", type: "submit" }, submitText)));
  form.addEventListener("submit", async ev => {
    ev.preventDefault();
    try { await onSubmit(new FormData(form)); dlg.close(); } catch (e) { toast((e as Error).message); }
  });
  fill(dlg, form);
  dlg.showModal();
  form.querySelector<HTMLElement>("input, select, textarea")?.focus();
}

function field(label: string, control: HTMLElement): HTMLElement {
  return h("label", { class: "field" }, h("span", {}, label), control);
}

function lockDialog(v: View): void {
  const g = v.game!;
  const sel = h("select", { name: "winner" }, h("option", { value: "" }, "Not recorded"),
    ...v.series.teams.map(t => h("option", { value: t }, t)));
  openDialog(`Lock Game ${g.number}`, [
    h("p", { class: "muted" }, `This marks the game as finished. ${carries(v, g.number)}`),
    field("Winner", sel),
  ], async fd => {
    setView(await post<View>(`/api/series/${v.series.id}/lock`, { game: g.number, winner: fd.get("winner") || null }));
    toast(`Game ${g.number} locked.`, true);
  }, "Lock game");
}

function reopenDialog(v: View): void {
  const g = v.game!;
  openDialog(`Reopen Game ${g.number}`, [
    h("p", { class: "muted" }, "A reason is required and is kept in the series log. Later games may show conflicts if you change picks."),
    field("Reason", h("textarea", { name: "reason", required: true, maxlength: 300, placeholder: "e.g. Pick order was entered wrong: Ahri was red's pick, not blue's." })),
  ], async fd => {
    setView(await post<View>(`/api/series/${v.series.id}/reopen`, { game: g.number, reason: String(fd.get("reason") ?? "") }));
    toast(`Game ${g.number} reopened. Reason logged.`, true);
  }, "Reopen");
}

/** Since 2026 the side that drafts first is chosen separately from the map side. */
function firstSelect(): HTMLElement {
  return h("select", { name: "first" }, h("option", { value: "blue" }, "Blue side"), h("option", { value: "red" }, "Red side"));
}

function startGameDialog(v: View): void {
  const sel = h("select", { name: "blue" }, ...v.series.teams.map(t => h("option", { value: t, selected: t === v.suggested_blue }, t)));
  openDialog(`Start Game ${v.next_game}`, [
    field("Blue side", sel),
    field("Drafts first", firstSelect()),
    h("p", { class: "muted small" }, "Suggested: the loser of the last game, a common side-selection convention. Check your league's rules."),
  ], async fd => {
    setView(await post<View>(`/api/series/${v.series.id}/start`, { blue: fd.get("blue"), first: fd.get("first") }));
    $("search").focus();
  }, "Start");
}

function rulesCard(rs: RuleSetView): HTMLElement {
  const val = (x: unknown) => (x === "not set" ? h("span", { class: "not-set" }, "not set") : String(x));
  return h("div", { class: "rs-card" }, h("dl", {},
    h("dt", {}, "Name"), h("dd", {}, rs.name),
    h("dt", {}, "Fearless mode"), h("dd", {}, val(rs.fearless_mode)),
    h("dt", {}, "Bans carry over"), h("dd", {}, val(rs.bans_carry_over === true ? "yes" : rs.bans_carry_over === false ? "no" : rs.bans_carry_over)),
    h("dt", {}, "Draft steps"), h("dd", {}, val(rs.steps)),
    h("dt", {}, "Source"), h("dd", {}, val(rs.source)),
    h("dt", {}, "Effective date"), h("dd", {}, val(rs.effective_date)),
    h("dt", {}, "Description"), h("dd", {}, val(rs.description))));
}

function calibrationChart(bins: ModelCard["calibration"]): SVGSVGElement {
  const NS = "http://www.w3.org/2000/svg";
  const W = 260, H = 220, L = 38, B = 30, T = 10, R = 10;
  const x = (p: number) => L + p * (W - L - R);
  const y = (p: number) => H - B - p * (H - B - T);
  const el = (tag: string, attrs: Record<string, string | number>, text?: string) => {
    const e = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, String(v));
    if (text !== undefined) e.textContent = text;
    return e;
  };
  const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, width: W, height: H, role: "img", class: "calib",
    "aria-label": "Calibration on holdout games: predicted blue win chance against observed blue win rate, per bin" }) as SVGSVGElement;
  for (const t of [0, 0.5, 1]) {
    svg.append(el("line", { x1: x(t), y1: y(0), x2: x(t), y2: y(1), class: "grid" }));
    svg.append(el("line", { x1: x(0), y1: y(t), x2: x(1), y2: y(t), class: "grid" }));
    svg.append(el("text", { x: x(t), y: H - B + 14, "text-anchor": "middle" }, `${t * 100}%`));
    svg.append(el("text", { x: L - 6, y: y(t) + 4, "text-anchor": "end" }, `${t * 100}%`));
  }
  svg.append(el("line", { x1: x(0), y1: y(0), x2: x(1), y2: y(1), class: "diag" }));
  svg.append(el("text", { x: x(0.5), y: H - 2, "text-anchor": "middle", class: "axis" }, "predicted"));
  svg.append(el("text", { x: 10, y: y(0.5), "text-anchor": "middle", class: "axis", transform: `rotate(-90 10 ${y(0.5)})` }, "observed"));
  const maxN = Math.max(1, ...bins.map(b => b.games));
  for (const b of bins) {
    if (b.mean_predicted === null || b.observed === null) continue;
    const r = 3 + 7 * Math.sqrt(b.games / maxN);
    const c = el("circle", { cx: x(b.mean_predicted), cy: y(b.observed), r, class: "pt" });
    c.append(el("title", {}, `${b.games} games predicted ${Math.round(b.lo * 100)}–${Math.round(b.hi * 100)}%: mean predicted ${(b.mean_predicted * 100).toFixed(0)}%, observed ${(b.observed * 100).toFixed(0)}%`));
    svg.append(c);
    svg.append(el("text", { x: x(b.mean_predicted) + r + 3, y: y(b.observed) + 4, class: "n" }, `${b.games}`));
  }
  return svg;
}

async function showModelCard(): Promise<void> {
  let card: ModelCard;
  try { card = await api<ModelCard>("/api/model/win"); } catch (e) { toast((e as Error).message); return; }
  const dlg = $<HTMLDialogElement>("dlg");
  const num = (x: number | null, f = (n: number) => n.toFixed(3)) => (x === null ? h("span", { class: "not-set" }, "not available") : f(x));
  const ho = card.holdout;
  const dt = card.draft_test;
  const comfort = card.features.find(f => f.key === "comfort");
  fill(dlg, h("div", { class: "card-wide" },
    h("h2", {}, "Win model card"),
    h("p", { class: "muted small" }, h("span", { class: "est" }, card.label), ` ${card.version} · ${card.method}.`),
    card.generator || card.note ? h("p", { class: "gen-note" }, card.generator?.text ?? card.note ?? "") : null,
    h("div", { class: "card-grid" },
      h("div", {},
        h("h3", {}, "Holdout (latest series, not used in training)"),
        h("dl", {},
          h("dt", {}, "Games"), h("dd", {}, `${ho.games} in ${ho.series} series (${ho.first_date} to ${ho.last_date})`),
          h("dt", {}, dt ? "Accuracy" : "Accuracy, full draft"), h("dd", {}, num(ho.accuracy_full_draft, n => `${(n * 100).toFixed(1)}%`)),
          h("dt", {}, dt ? "Brier" : "Brier, full draft"), h("dd", {}, num(ho.brier_full_draft), h("span", { class: "muted" }, " (lower is better)")),
          ...(dt ? [
            h("dt", {}, "Brier with the draft added"), h("dd", {}, num(dt.brier_with, n => n.toFixed(4)), h("span", { class: "muted" },
              ` (${dt.brier_without.toFixed(4)} without; gain ${dt.gain.toFixed(4)}, 95% interval ${dt.gain_low.toFixed(4)} to ${dt.gain_high.toFixed(4)})`)),
          ] : [
            h("dt", {}, "Brier, before the draft"), h("dd", {}, num(ho.brier_before_draft), h("span", { class: "muted" }, " (team form only)")),
          ]),
          h("dt", {}, "Brier, baseline"), h("dd", {}, num(ho.brier_baseline), h("span", { class: "muted" }, ` (${ho.baseline_text})`))),
        h("h3", {}, "Training"),
        h("dl", {},
          h("dt", {}, "Data"), h("dd", {}, `${card.training.games} games in ${card.training.series} series, ${card.training.states.toLocaleString()} draft states`),
          h("dt", {}, "Patches"), h("dd", {}, card.training.patches.join(", ")),
          h("dt", {}, "Dates"), h("dd", {}, `${card.training.first_date} to ${card.training.last_date}`),
          h("dt", {}, "Sources"), h("dd", {}, card.sources.join(", ")))),
      h("div", {}, h("h3", {}, "Calibration (holdout, full draft)"), calibrationChart(card.calibration),
        h("p", { class: "muted small" }, "Each dot is a bin of games; size and label show how many. Dots on the diagonal mean the estimates match how often blue actually won."))),
    h("h3", {}, "Features"),
    h("table", { class: "data" }, h("thead", {}, h("tr", {}, h("th", {}, "Feature"), h("th", {}, "Weight (log-odds)"), h("th", {}, "What it measures"))),
      h("tbody", {}, h("tr", {}, h("th", {}, "Blue side"), h("td", {}, card.intercept.toFixed(3)), h("td", {}, "Intercept: the blue-side effect when every feature is even.")),
        ...card.features.map(f => h("tr", {}, h("th", {}, f.label), h("td", {}, f.weight.toFixed(3)), h("td", { class: "muted" }, f.description))))),
    card.generator && comfort ? h("p", { class: "muted small" },
      `Recovery check: the generator adds ${card.generator.comfort_edge_points} points per comfort pick; the learned comfort weight ${comfort.weight.toFixed(3)} is about ${(100 * comfort.weight / 4).toFixed(1)} points near 50%.`) : null,
    h("p", { class: "muted small" }, "Features use only what is known at the current draft step."),
    h("div", { class: "actions" }, h("button", { class: "btn primary", type: "button", onclick: () => dlg.close() }, "Close"))));
  dlg.showModal();
  dlg.scrollTop = 0; // showModal focuses the Close button at the bottom; start reading at the top
}

function showRules(rs: RuleSetView): void {
  const dlg = $<HTMLDialogElement>("dlg");
  fill(dlg, h("h2", {}, ruleName(rs.name)), RULE_MEANS[rs.fearless_mode] ? h("p", {}, RULE_MEANS[rs.fearless_mode]) : null, rulesCard(rs),
    h("p", { class: "muted small" }, "Rule sets are data files. A missing value shows as “not set” and is never filled with a default."),
    h("div", { class: "actions" }, h("button", { class: "btn primary", type: "button", onclick: () => dlg.close() }, "Close")));
  dlg.showModal();
}

async function newSeriesDialog(): Promise<void> {
  const meta = st.meta ?? (st.meta = await api<Meta>("/api/meta"));
  const teamOpts = (sel: string) => meta.teams.map(t => h("option", { value: t.name, selected: t.name === sel }, t.name));
  const listId = "team-list";
  const dl = h("datalist", { id: listId }, ...teamOpts(""));
  const a = h("input", { type: "text", name: "team_a", list: listId, required: true, value: meta.teams[0]?.name ?? "", maxlength: 40 });
  const b = h("input", { type: "text", name: "team_b", list: listId, required: true, value: meta.teams[1]?.name ?? "", maxlength: 40 });
  const rsSel = h("select", { name: "ruleset" }, ...meta.rulesets.map(r => h("option", { value: r.name, selected: r.name === "hard_fearless" }, ruleName(r.name))));
  const card = h("div", {});
  const showCard = () => fill(card, rulesCard(meta.rulesets.find(r => r.name === rsSel.value) ?? meta.rulesets[0]));
  rsSel.addEventListener("change", showCard);
  showCard();
  const id = `series-${Date.now().toString(36).slice(-5)}`;
  openDialog("New series", [
    dl,
    h("div", { class: "row" }, field("Team A (us)", a), field("Team B", b)),
    h("p", { class: "muted small" }, "Pick a listed team to get its player pools, or type a new name (no pool until F10 import)."),
    h("div", { class: "row" },
      field("Format", h("select", { name: "format" }, ...meta.formats.map(f => h("option", { value: f, selected: f === "bo5" }, formatName(f))))),
      field("Rule set", rsSel)),
    card,
    h("div", { class: "row" },
      field("Game 1 blue side", h("select", { name: "blue" }, h("option", { value: "a" }, "Team A"), h("option", { value: "b" }, "Team B"))),
      field("Drafts first", firstSelect()),
      field("Series id", h("input", { type: "text", name: "id", value: id, required: true, pattern: "[A-Za-z0-9_-]+", maxlength: 40 }))),
  ], async fd => {
    const ta = String(fd.get("team_a")).trim();
    const tb = String(fd.get("team_b")).trim();
    st.viewing = null;
    setView(await post<View>("/api/series", {
      id: fd.get("id"), format: fd.get("format"), ruleset: fd.get("ruleset"),
      team_a: ta, team_b: tb, us: ta, blue: fd.get("blue") === "b" ? tb : ta, first: fd.get("first"),
    }));
    toast("Series created. Game 1 is open.", true);
    $("search").focus();
  }, "Create series");
}

// ---------- log drawer ----------

async function loadLog(): Promise<void> {
  const entries = await api<LogEntry[]>(`/api/series/${encodeURIComponent(st.seriesId)}/log`);
  ($("log-export") as HTMLAnchorElement).href = `/api/series/${encodeURIComponent(st.seriesId)}/log.jsonl`;
  fill($("log-list"), ...entries.slice().reverse().map(e => h("li", {},
    h("div", { class: "l-head" }, h("span", {}, `#${e.seq} ${e.action}`), h("span", {}, `${e.actor} · ${e.at.replace("T", " ").replace("+00:00", "Z")}`)),
    h("div", {}, e.detail),
    e.reason ? h("div", { class: "l-reason" }, `Reason: ${e.reason}`) : null)));
}

function toggleLog(open?: boolean): void {
  const d = $("log-drawer");
  const show = open ?? d.hidden;
  d.hidden = !show;
  $("btn-log").setAttribute("aria-expanded", String(show));
  if (show) void loadLog();
}

// ---------- keyboard ----------

function columns(): number {
  const grid = $("grid");
  const first = grid.querySelector<HTMLElement>(".tile");
  if (!first) return 1;
  const top = first.offsetTop;
  let n = 0;
  for (const el of Array.from(grid.querySelectorAll<HTMLElement>(".tile"))) { if (el.offsetTop !== top) break; n++; }
  return Math.max(1, n);
}

function wireKeys(): void {
  const search = $<HTMLInputElement>("search");
  search.addEventListener("input", () => { st.query = search.value; resetHl(); st.hover = null; renderGrid(); if (st.view) renderRoleControls(st.view); });
  search.addEventListener("keydown", ev => {
    const v = st.view;
    if (!v) return;
    const n = visibleTiles(v).length;
    const move = (d: number) => { ev.preventDefault(); st.hl = Math.min(n - 1, Math.max(0, st.hl + d)); st.hover = null; renderGrid(); renderRoleControls(v); };
    if (ev.key === "Enter") { ev.preventDefault(); void place(visibleTiles(v)[st.hl]); }
    else if (ev.key === "Escape") { search.value = ""; st.query = ""; resetHl(); renderGrid(); }
    else if (ev.key === "ArrowRight") move(1);
    else if (ev.key === "ArrowLeft" && (search.value === "" || search.selectionStart === search.value.length)) move(-1);
    else if (ev.key === "ArrowDown") move(columns());
    else if (ev.key === "ArrowUp") move(-columns());
  });
  $<HTMLInputElement>("only-open").addEventListener("change", ev => { st.onlyOpen = (ev.target as HTMLInputElement).checked; resetHl(); renderGrid(); });

  document.addEventListener("keydown", ev => {
    const target = ev.target as HTMLElement;
    const typing = target.tagName === "TEXTAREA" || (target.tagName === "INPUT" && target.id !== "search") || target.tagName === "SELECT";
    if (document.querySelector("dialog[open]") || typing) return;
    const mod = ev.metaKey || ev.ctrlKey;
    if (ev.key === "/" && target.id !== "search") { ev.preventDefault(); search.focus(); search.select(); return; }
    if (mod && ev.key.toLowerCase() === "z" && !(target.id === "search" && search.value)) {
      ev.preventDefault();
      void (ev.shiftKey ? redo() : undo());
      return;
    }
    if (ev.altKey && /^Digit[1-5]$/.test(ev.code) && st.view?.current_step?.phase === "pick") {
      ev.preventDefault();
      const r = ROLES[Number(ev.code.slice(5)) - 1];
      if (st.view.current_step.open_roles.includes(r)) { st.role = r; renderRoleControls(st.view); renderDetail(); }
      else toast(`${st.view.current_step.team} already has a ${r} pick this game.`);
    }
    if (ev.key === "Escape" && !$("log-drawer").hidden) toggleLog(false);
  });
}

// ---------- boot ----------

function wire(): void {
  $<HTMLSelectElement>("series-select").addEventListener("change", ev => { st.viewing = null; void load((ev.target as HTMLSelectElement).value, null).catch(e => toast((e as Error).message)); });
  $<HTMLSelectElement>("us-select").addEventListener("change", ev => { void load(st.seriesId, st.viewing, (ev.target as HTMLSelectElement).value); });
  $("btn-new").addEventListener("click", () => void newSeriesDialog());
  $("btn-log").addEventListener("click", () => toggleLog());
  $("log-close").addEventListener("click", () => toggleLog(false));
  wireKeys();
}

/** The guided example, written from the series on screen. */
function guide(): GuideStep[] {
  const v = st.view;
  if (!v) return [];
  const mode = v.ruleset.fearless_mode;
  const gone = v.grid.filter(t => t.status.startsWith("locked")).length;
  const { us, them } = v.series;
  /** "GO Bot and GO Support have only 1 comfort pick left." */
  const fewest = (team: string): Child[] => {
    const players = (v.pools.find(p => p.team === team)?.players ?? []).filter(p => p.has_pool);
    if (!players.length) return [`No champions are entered for ${team} yet; add them on the Pools page. `];
    const left = (p: PoolPlayer) => p.left["comfort"] ?? 0;
    const least = Math.min(...players.map(left));
    const names = players.filter(p => left(p) === least).map(p => p.player);
    const who = names.length === players.length ? "every player has" : names.length > 2 ? `${names.length} players have` : `${names.join(" and ")} ${names.length > 1 ? "have" : "has"}`;
    return [`${team}: `, h("strong", {}, `${who} ${plural(least, "comfort pick")} left`), names.length === players.length ? ". " : ", the fewest on the team. "];
  };
  const ready = st.denyGot === denyKey(v);
  const d = ready ? st.deny : null;
  const pick = d && shownRecs(d.picks)[0];
  const ban = d && shownRecs(d.bans)[0];
  // Sample players are named by team and role, and "Bot" is easily read as a computer player.
  const bot = v.data_source.seed === null ? undefined : v.pools[0]?.players.find(p => p.role === "bot");
  const finished = v.game?.locked ? (v.series.decided ? `${v.series.decided} has won the series, so running out no longer matters.`
    : `You are looking at Game ${v.game.number}, which is finished. Choose the newest game at the top of the page to see who is running out now.`) : null;
  return [
    { target: "grid", title: "1. What is gone?", text: [
      "Each box is a champion. ",
      ...(mode === "standard" ? ["This series uses standard rules, so nothing carries over from one game to the next."]
        : gone ? [h("strong", {}, `${plural(gone, "champion")} can't be ${mode === "hard_fearless" ? "picked" : "picked by both teams"} in Game ${v.viewing}`),
          mode === "hard_fearless" ? ", because they were picked in earlier games. They are crossed out, and “Gone · G1” means picked in Game 1."
            : ", because one of the teams picked them in earlier games. The box says which team."]
        : ["No earlier game has finished yet, so nothing is gone. Each finished game takes more champions away."])] },
    { target: "pools-wrap", title: "2. Who is running out?", text: [
      "Each row is a player, with the champions they can play. ", term("comfort", "Comfort picks"), " are the ones they know best. ",
      ...(finished ? [finished] : [...fewest(us), ...fewest(them), "A player who runs out has to play something they know less well."]),
      bot ? ` (${bot.player} is the ${v.pools[0].team} player in the bot role, not a computer.)` : null] },
    { target: "deny", title: "3. What should we do?", text: pick || ban
      ? [...(pick ? ["To pick: ", h("strong", {}, pick.champion), `. If you take it yourself, ${them} can't use it again in this series. `] : []),
        ...(ban ? ["To ban: ", h("strong", {}, ban.champion), ". That stops both teams using it in this game only. "] : []),
        "These are the app's first suggestions. Each card says why, and they are ", term("estimate", "estimates"), ", not promises."]
      : [d ? `There is nothing to suggest here right now. ${d.notes.join(" ")}` : ready ? st.denyError : "Working out the suggestions…"] },
  ];
}

initHelp("draft");
setGuide(guide);
wire();
/** Open the series in the address. A restart clears plans and new series, so an old link opens the demo instead. */
async function open(): Promise<void> {
  try { await load(); } catch (e) {
    if ((e as { status?: number }).status !== 404 || st.seriesId === "demo") throw e;
    const gone = st.seriesId;
    await load("demo", null);
    toast(`"${gone}" no longer exists, so this is the demo series.`);
  }
}
open().then(() => {
  const url = new URL(location.href);
  if (url.searchParams.has("guide")) {
    url.searchParams.delete("guide"); // a reload should not start it again
    history.replaceState(null, "", url);
    startGuide();
  }
  else $("search").focus({ preventScroll: true });
}).catch(e => toast(`Could not load the draft: ${(e as Error).message}`));
