// Rift Tessera Scouting (F1 Draft DNA, F2 Fearless Shift Map, F5 forecast). Renders the server's
// scouting view; every number on screen arrives with its count and sample size.

import { $, api, type Child, type DataSource, fill, formatName, h, plural, ruleName, showSource, sourceLine, toast } from "./common.js";
import { initHelp, term } from "./help.js";
import { champCard, type MacroCard, macroTable, notRecorded } from "./macro.js";

// ---------- types (mirror rifttessera/scouting/view.py) ----------

interface Rate { count: number; total: number; unit: string; value: number | null; low: boolean; text: string; }
interface RoleCount { role: string; count: number; }
interface ChampStats { champion: string; overall: Rate; blue: Rate; red: Rate; rotation1: Rate; roles: RoleCount[]; }
interface DNA {
  team: string; games: number; series: number; min_sample: number; sources: string[];
  top: { kind: string; text: string; rate: Rate }[];
  bans_by: ChampStats[]; bans_against: ChampStats[]; first_rotation_picks: ChampStats[];
  flex: { champion: string; roles: RoleCount[] }[];
  blind_counter: { role: string; blind: Rate; counter: Rate }[];
  ban_pairs: { champions: [string, string]; side: string; rate: Rate }[];
}
interface Column { number: number; games: number; low_sample: boolean; picks: { champion: string; rate: Rate; saved: boolean }[]; bans: { champion: string; rate: Rate }[]; }
interface Shift {
  team: string; series: number; excluded_series: number; min_sample: number; columns: Column[];
  saved_rule: { text: string }; saved_for_later: { champion: string; role: string | null; early: Rate; late: Rate }[];
  fallbacks: { role: string; primary: string; primary_rate: Rate; unavailable: number; replacements: { champion: string; count: number }[] }[];
  summary: string[]; styles: Styles;
}
interface Styles {
  version: number; source: string; summary: string; unlisted: string[];
  rows: { style: string; name: string; meaning: string; games: Rate[]; early: Rate; late: Rate; all_early: Rate; all_late: Rate; clear: boolean }[];
}
interface Predict {
  team: string; rule: string; summary: string; overall: Rate; others: Rate;
  roles: { role: string; rate: Rate; others: Rate; clear: boolean; expect: { champion: string; rate: Rate }[] }[];
}
interface ScoutView {
  team: string; data_source: DataSource;
  filter: { patches: string[] | null; since: string | null; until: string | null; min_sample: number };
  options: { patches: string[]; first_date: string | null; last_date: string | null };
  dna: DNA; shift: Shift; macro: MacroCard; predict: Predict;
}
interface Outlook { game: number; comfort_median: number; comfort_p10: number; comfort_p90: number; total_median: number; out_of_pool: number; }
interface FcPlayer { player: string; role: string; pool_size: number; has_pool: boolean; first_short_game: number | null; games: Outlook[]; }
interface Forecast {
  label: string; seed: number; runs: number; threshold: number; ruleset: string; format: string; start_game: number;
  model: { comfort_weight: number; playable_weight: number; emergency_weight: number; bans_per_team: number };
  no_pool: string[]; teams: { team: string; players: FcPlayer[]; risks: string[] }[];
  series: string | null; played: number;
}
interface Meta { teams: { name: string; has_pool: boolean }[]; demo_teams: { us: string; them: string }; }
interface SeriesItem { id: string; format: string; mode: string; teams: string[]; ruleset: string; games: number; }

// ---------- state (mirrored in the URL so a view can be shared) ----------

const params = new URLSearchParams(location.search);
const st = {
  team: params.get("team") ?? "Ember Tide",
  us: params.get("us") ?? "Granite Owls",
  patches: params.getAll("patch"),
  since: params.get("since") ?? "",
  until: params.get("until") ?? "",
  minSample: Number(params.get("min_sample") ?? 5),
  series: params.get("series") ?? "",
  self: params.get("self") === "1", // look at our own games, as an opponent would (F9)
  showBans: false,
  view: null as ScoutView | null,
  allPatches: [] as string[],
};

/** The team whose past games the page shows. The forecast always covers both teams. */
const viewed = () => (st.self ? st.us : st.team);

function syncUrl(): void {
  const q = new URLSearchParams();
  q.set("team", st.team);
  q.set("us", st.us);
  for (const p of st.patches) q.append("patch", p);
  if (st.since) q.set("since", st.since);
  if (st.until) q.set("until", st.until);
  if (st.minSample !== 5) q.set("min_sample", String(st.minSample));
  if (st.series) q.set("series", st.series);
  if (st.self) q.set("self", "1");
  history.replaceState(null, "", `/scout?${q}${location.hash}`);
}

// ---------- small renderers ----------

const pct = (r: Rate) => (r.value === null ? "n/a" : `${Math.round(r.value * 100)}%`);

/** "7/10 · 70%" with a bar; a low-sample rate is greyed and tagged, never hidden. */
function rateEl(r: Rate, opts: { bar?: boolean; side?: string; compact?: boolean } = {}): HTMLElement {
  const tip = r.total === 0 ? `no ${r.unit}` : `${r.text} (${pct(r)})${r.low ? ", low sample" : ""}`;
  return h("span", { class: `rate${r.low ? " low" : ""}${opts.side ? ` ${opts.side}` : ""}${opts.compact ? " compact" : ""}`, title: tip },
    opts.bar !== false && r.value !== null ? h("span", { class: "rate-bar", "aria-hidden": "true" }, h("span", { style: `width:${Math.round((r.value ?? 0) * 100)}%` })) : null,
    h("span", { class: "rate-num" }, r.total === 0 ? "–" : `${r.count}/${r.total}`),
    r.total > 0 ? h("span", { class: "rate-pct" }, pct(r)) : null,
    r.low && r.total > 0 ? h("span", { class: "low-tag" }, "low sample") : null);
}

function table(headers: string[], rows: Child[][], empty: string): HTMLElement {
  if (!rows.length) return h("p", { class: "muted small" }, empty);
  return h("table", { class: "data" },
    h("thead", {}, h("tr", {}, ...headers.map(x => h("th", { scope: "col" }, x)))),
    h("tbody", {}, ...rows.map(r => h("tr", {}, ...r.map((c, i) => (i === 0 ? h("th", { scope: "row" }, c) : h("td", {}, c)))))));
}

const roles = (rs: RoleCount[]) => rs.map(r => `${r.role}${rs.length > 1 ? ` ${r.count}` : ""}`).join(" · ");

/** The filters on screen, so a card uses the same games as the page. */
function filterQuery(): URLSearchParams {
  const q = new URLSearchParams({ min_sample: String(st.minSample) });
  for (const p of st.patches) q.append("patch", p);
  if (st.since) q.set("since", st.since);
  if (st.until) q.set("until", st.until);
  return q;
}
const played = (champion: string) => champCard(st.view?.team ?? viewed(), champion, filterQuery);

// ---------- Q1: Draft DNA ----------

function renderDNA(d: DNA): void {
  fill($("top5"), ...(d.top.length ? d.top.map((t, i) => h("li", { class: `top-item k-${t.kind}` },
    h("span", { class: "top-n" }, i + 1),
    h("span", { class: "top-text" }, t.text, h("span", { class: "kind" }, t.kind.replace("_", " "))),
    rateEl(t.rate))) : [h("li", { class: "muted" }, `Fewer than ${d.min_sample} games match these filters, so nothing is ranked.`)]));

  const champRows = (xs: ChampStats[], withRoles = false) => xs.map(s => [
    withRoles ? played(s.champion) : s.champion, ...(withRoles ? [h("span", { class: "muted" }, roles(s.roles))] : []),
    rateEl(s.overall), rateEl(s.blue, { side: "blue", compact: true }), rateEl(s.red, { side: "red", compact: true }),
  ]);
  fill($("bans-by"), table(["Champion", "All games", "Blue side", "Red side"], champRows(d.bans_by), "No bans in these games."));
  fill($("bans-against"), table(["Champion", "All games", "Blue side", "Red side"], champRows(d.bans_against), "No bans in these games."));
  fill($("first-picks"), table(["Champion", "Role", "All games", "Blue side", "Red side"], champRows(d.first_rotation_picks, true), "No picks in these games."));

  fill($("blind-counter"), h("p", { class: "muted small" }, "Blind = they pick the role before the opponent does. Counter = they wait and answer."),
    ...d.blind_counter.map(b => {
      const w = b.blind.value === null ? 50 : Math.round(b.blind.value * 100);
      return h("div", { class: "bc-row" },
        h("span", { class: "bc-role" }, b.role),
        h("div", { class: `bc-bar${b.blind.low ? " low" : ""}`, role: "img", "aria-label": `${b.role}: blind ${b.blind.text}, counter ${b.counter.text}` },
          h("span", { class: "bc-blind", style: `width:${w}%` }, b.blind.total && w >= 25 ? "blind" : ""),
          h("span", { class: "bc-counter", style: `width:${100 - w}%` }, b.counter.total && w <= 75 ? "counter" : "")),
        h("span", { class: "small" }, b.blind.total ? `${b.blind.count} blind · ${b.counter.count} counter of ${b.blind.total}` : "no games",
          b.blind.low && b.blind.total ? h("span", { class: "low-tag" }, "low sample") : null));
    }));

  fill($("ban-pairs"), table(["Pair", "Side", "Games"],
    d.ban_pairs.map(p => [p.champions.join(" + "), h("span", { class: `side-tag ${p.side}` }, p.side), rateEl(p.rate)]),
    "No pair of bans repeats in these games."));

  fill($("flex"), d.flex.length
    ? h("div", { class: "flex-list" }, ...d.flex.map(f => h("span", { class: "flex-chip" }, h("strong", {}, played(f.champion)), " ", h("span", { class: "muted" }, roles(f.roles)))))
    : h("p", { class: "muted small" }, "No champion was played in more than one role in these games."));
}

// ---------- early game ----------

function renderMacro(m: MacroCard): void {
  fill($("early-game"), m.groups.length ? macroTable(m) : h("p", { class: "muted small" }, "No early-game data for these games."), notRecorded(m));
  fill($("early-picks"), ...(m.picks.length
    ? m.picks.map(p => h("span", { class: "flex-chip" }, played(p.champion), " ", h("span", { class: "muted" }, plural(p.games, "game"))))
    : [h("p", { class: "muted small" }, "No picks in these games.")]));
}

// ---------- Q2: Shift Map ----------

function renderShift(s: Shift): void {
  fill($("shift-summary"), ...(s.summary.length ? s.summary.map(x => h("li", {}, x)) : [h("li", { class: "muted" }, "No clear shift with these filters.")]));
  fill($("shift-basis"), `${s.series} Fearless series` + (s.excluded_series ? ` · ${s.excluded_series} other series left out` : "") + ` · columns with fewer than ${s.min_sample} games are marked low sample`);
  const max = Math.max(1, ...s.columns.flatMap(c => (st.showBans ? c.bans : c.picks).map(x => x.rate.value ?? 0)));
  fill($("shift-columns"), ...s.columns.map(c => {
    const items = st.showBans ? c.bans.map(b => ({ ...b, saved: false })) : c.picks;
    return h("div", { class: `shift-col${c.low_sample ? " low" : ""}${c.number >= 3 ? " late" : ""}` },
      h("div", { class: "sc-head" }, h("span", { class: "sc-n" }, `Game ${c.number}`),
        h("span", { class: "sc-games" }, `${c.games} game${c.games === 1 ? "" : "s"}`),
        c.low_sample ? h("span", { class: "low-tag" }, "low sample") : null),
      items.length
        ? h("ol", { class: "sc-list" }, ...items.map(x => h("li", { class: x.saved ? "saved" : "", title: `${x.champion}: ${x.rate.text}${x.saved ? " (saved for later)" : ""}` },
            h("span", { class: "sc-bar", "aria-hidden": "true", style: `width:${Math.round(((x.rate.value ?? 0) / max) * 100)}%` }),
            h("span", { class: "sc-name" }, st.showBans ? x.champion : played(x.champion), x.saved ? h("span", { class: "saved-tag" }, "saved") : null),
            h("span", { class: "sc-rate" }, `${x.rate.count}/${x.rate.total}`))))
        : h("p", { class: "muted small" }, "no games"));
  }));
  fill($("saved-rule"), `Rule: ${s.saved_rule.text}. Needs at least ${s.min_sample} late games.`);
  fill($("saved"), table(["Champion", "Role", "Games 1–2", "Games 3–5"],
    s.saved_for_later.map(p => [played(p.champion), p.role ?? "not set", rateEl(p.early), rateEl(p.late)]),
    "No champion meets the rule with these filters."));
  fill($("fallbacks"), table(["Role", "Main pick", "Played when open", "Gone", "Instead they pick"],
    s.fallbacks.map(f => [f.role, played(f.primary), rateEl(f.primary_rate), `${f.unavailable} games`,
      f.replacements.length ? h("span", {}, ...f.replacements.slice(0, 3).map((r, i) => h("span", { class: i ? "muted" : "" }, `${i ? ", " : ""}${r.champion} ${r.count}`))) : h("span", { class: "muted" }, "—")]),
    "No picks in these games."));
  renderStyles(s.styles);
}

function renderStyles(s: Styles): void {
  $("style-summary").textContent = s.summary;
  fill($("styles"), table(["Style", "Game 1", "Game 2", "Game 3", "Game 4", "Game 5", "Games 1–2", "Games 3–5", "All teams, 1–2", "All teams, 3–5"],
    s.rows.map(r => [h("span", {}, r.name, h("span", { class: "muted small style-what" }, r.meaning)),
      ...[...r.games, r.early, r.late, r.all_early, r.all_late].map(x => rateEl(x, { bar: false }))]), "No styles listed."));
  $("style-basis").textContent = `Share of picks with each style. A champion can have several styles or none. Champion styles, version ${s.version}: ${s.source}`
    + (s.unlisted.length ? ` Not in the list, so not counted: ${s.unlisted.join(", ")}.` : "");
}

// ---------- F9: predictability ----------

function renderPredict(p: Predict): void {
  fill($("predict-summary"), h("li", {}, p.summary));
  fill($("predict"), table(["Role", "Guessed right", "Other teams", "What a rival would expect next"], [
    ...p.roles.map(r => [r.role, rateEl(r.rate), rateEl(r.others),
      r.expect.length ? h("span", {}, ...r.expect.flatMap((e, i) => [i ? ", " : "", played(e.champion), h("span", { class: "muted" }, ` ${e.rate.count} of last ${e.rate.total}`)])) : h("span", { class: "muted" }, "no picks")] as Child[]),
    [h("strong", {}, "All roles"), rateEl(p.overall), rateEl(p.others), ""],
  ], "No picks in these games."));
  $("predict-rule").textContent = `${p.rule}. A role is called easier or harder to guess only if the gap would rarely happen by chance.`;
}

// ---------- F5: forecast ----------

let fcToken = 0;
let fcTimer = 0;
async function loadForecast(): Promise<void> {
  const token = ++fcToken;
  const q = new URLSearchParams();
  if (st.series) q.set("series", st.series);
  else { q.set("us", st.us); q.set("them", st.team); }
  q.set("format", ($("fc-format") as HTMLSelectElement).value);
  q.set("ruleset", ($("fc-ruleset") as HTMLSelectElement).value);
  q.set("runs", ($("fc-runs") as HTMLSelectElement).value);
  q.set("seed", ($("fc-seed") as HTMLInputElement).value || "1");
  q.set("threshold", ($("fc-threshold") as HTMLInputElement).value || "2");
  for (const id of ["fc-format", "fc-ruleset"]) ($(id) as HTMLSelectElement).disabled = !!st.series;
  $("fc-meta").textContent = "Running the simulation…";
  $("fc-teams").classList.add("busy");
  try {
    const fc = await api<Forecast>(`/api/forecast?${q}`);
    if (token !== fcToken) return;
    renderForecast(fc);
  } catch (e) {
    if (token === fcToken) { $("fc-meta").textContent = ""; toast((e as Error).message); }
  } finally {
    if (token === fcToken) $("fc-teams").classList.remove("busy");
  }
}

function heat(n: number, threshold: number): string {
  if (n < threshold) return "h-short";
  if (n < threshold + 1) return "h-thin";
  return "h-ok";
}

function renderForecast(fc: Forecast): void {
  const m = fc.model;
  fill($("fc-meta"), h("span", { class: "est" }, fc.label),
    ` From ${fc.runs.toLocaleString()} `, term("simulation", "simulated series"), `: ${formatName(fc.format)}, ${ruleName(fc.ruleset)}, `,
    fc.series ? `starting after Game ${fc.played} of series ${fc.series}.` : "starting from Game 1.",
    h("br"), "Big number: ", term("comfort", "comfort picks"), " the player still has when that game starts. Small numbers: the usual range (about 8 in 10 simulations fall in it). Red: fewer than ",
    `${fc.threshold} left.`);
  $("fc-tech").textContent = `Players choose by weight: comfort ${m.comfort_weight}, playable ${m.playable_weight}, emergency ${m.emergency_weight}. ` +
    `Each team makes ${m.bans_per_team} bans aimed at the other team's pool. The big number is the median and the range is the 10th to 90th percentile. Seed ${fc.seed}.`;
  const games = fc.teams[0]?.players[0]?.games.map(g => g.game) ?? [];
  fill($("fc-teams"), ...fc.teams.map((t, i) => {
    const isUs = i === 0;
    return h("div", { class: `fc-team${isUs ? " us" : " them"}` },
      h("h3", {}, t.team, h("span", { class: "fc-role" }, isUs ? "us: who to watch" : "opponent: who to target")),
      t.risks.length
        ? h("ul", { class: "risks" }, ...t.risks.map(r => h("li", {}, r)))
        : h("p", { class: "muted small" }, `No player drops below ${fc.threshold} comfort picks.`),
      h("table", { class: "data heat" },
        h("thead", {}, h("tr", {}, h("th", { scope: "col" }, "Player"), ...games.map(g => h("th", { scope: "col" }, `Game ${g}`)))),
        h("tbody", {}, ...t.players.map(p => h("tr", {},
          h("th", { scope: "row" }, h("div", {}, p.player), h("div", { class: "muted small" }, p.has_pool ? `${p.role} · pool ${p.pool_size}` : `${p.role} · no pool`)),
          ...(p.has_pool ? p.games.map(o => h("td", {
            class: `hc ${heat(o.comfort_median, fc.threshold)}${p.first_short_game === o.game ? " first-short" : ""}`,
            title: `${p.player}, start of Game ${o.game}: usually ${o.comfort_median} comfort picks left (range ${o.comfort_p10}–${o.comfort_p90}), ${o.total_median} champions in all; nothing left in ${Math.round(o.out_of_pool * 100)}% of simulations`,
          }, h("span", { class: "hc-n" }, o.comfort_median), h("span", { class: "hc-range" }, `${o.comfort_p10}–${o.comfort_p90}`)))
            : [h("td", { class: "muted small", colspan: games.length }, "no pool: not forecast")]))))));
  }));
}

// ---------- loading ----------

let scoutToken = 0;
let shownSelf = st.self; // what the page shows now, to go back to if a request fails

function markLook(): void {
  $("self-note").hidden = !st.self;
  $("look-them").setAttribute("aria-pressed", String(!st.self));
  $("look-us").setAttribute("aria-pressed", String(st.self));
}

async function loadScout(): Promise<void> {
  const token = ++scoutToken;
  markLook();
  const q = filterQuery();
  q.set("team", viewed());
  syncUrl();
  try {
    const v = await api<ScoutView>(`/api/scout?${q}`);
    if (token !== scoutToken) return; // a newer choice is on its way
    const known = st.patches.filter(p => v.options.patches.includes(p));
    if (known.length !== st.patches.length) { // chosen for another team
      st.patches = known;
      toast(`${v.team} did not play on every patch you chose, so those were taken out of the filter.`);
      return loadScout();
    }
    st.view = v;
    st.allPatches = v.options.patches;
    shownSelf = st.self;
    renderAll(v);
  } catch (e) {
    if (token !== scoutToken) return;
    st.self = shownSelf;
    markLook();
    syncUrl();
    toast((e as Error).message);
  }
}

function renderAll(v: ScoutView): void {
  document.querySelectorAll(".team-name").forEach(el => { el.textContent = v.team; });
  showSource(v.data_source);
  $("source-banner").title = sourceLine(v.data_source);
  fill($("patch-chips"), ...st.allPatches.map(p => h("button", {
    class: "chip plain", type: "button", "aria-pressed": st.patches.length === 0 || st.patches.includes(p) ? "true" : "false",
    onclick: () => togglePatch(p),
  }, p)));
  const since = $("since") as HTMLInputElement;
  const until = $("until") as HTMLInputElement;
  since.min = until.min = v.options.first_date ?? "";
  since.max = until.max = v.options.last_date ?? "";
  since.value = st.since;
  until.value = st.until;
  ($("min-sample") as HTMLInputElement).value = String(st.minSample);
  const d = v.dna;
  const filtered = !!(v.filter.patches || v.filter.since || v.filter.until);
  fill($("basis"), h("strong", {}, `${d.games} games`), ` in ${d.series} series`, filtered ? " (filtered)" : "",
    h("details", { class: "sources" }, h("summary", {}, `${d.sources.length} sources`),
      h("ul", {}, ...d.sources.map(s => h("li", {}, s.replace(/^generated:/, "generated sample "))))));
  renderDNA(d);
  renderMacro(v.macro);
  renderPredict(v.predict);
  renderShift(v.shift);
  $("foot").textContent = `Everything about past games uses only the games that match the filters. Low sample = fewer than ${v.filter.min_sample} games.`;
}

function togglePatch(p: string): void {
  const all = st.allPatches;
  let cur = st.patches.length ? [...st.patches] : [...all];
  cur = cur.includes(p) ? cur.filter(x => x !== p) : [...cur, p];
  if (cur.length === 0) { toast("Keep at least one patch."); return; }
  st.patches = cur.length === all.length ? [] : all.filter(x => cur.includes(x));
  void loadScout();
}

async function boot(): Promise<void> {
  const [meta, series] = await Promise.all([api<Meta>("/api/meta"), api<SeriesItem[]>("/api/series")]);
  const names = meta.teams.map(t => t.name);
  if (!names.includes(st.team)) st.team = names.find(n => n === meta.demo_teams.them) ?? names[1] ?? names[0];
  if (!names.includes(st.us) || st.us === st.team) st.us = names.find(n => n === meta.demo_teams.us && n !== st.team) ?? names.find(n => n !== st.team) ?? names[0];
  const teamSel = $("team-select") as HTMLSelectElement;
  const usSel = $("us-select") as HTMLSelectElement;
  const fillTeams = () => {
    fill(teamSel, ...names.map(n => h("option", { value: n, selected: n === st.team }, n)));
    fill(usSel, ...names.filter(n => n !== st.team).map(n => h("option", { value: n, selected: n === st.us }, n)));
  };
  fillTeams();
  teamSel.addEventListener("change", () => {
    if (st.us === teamSel.value) st.us = st.team; // choosing our own team swaps the two
    st.team = teamSel.value;
    st.series = "";
    fillTeams(); fillSeries(); void loadScout(); void loadForecast();
  });
  usSel.addEventListener("change", () => { st.us = usSel.value; st.series = ""; fillSeries(); syncUrl();
    if (st.self) void loadScout();
    void loadForecast();
  });
  const look = (self: boolean) => { if (st.self !== self) { st.self = self; void loadScout(); } };
  $("look-them").addEventListener("click", () => look(false));
  $("look-us").addEventListener("click", () => look(true));

  const seriesSel = $("fc-series") as HTMLSelectElement;
  const fillSeries = () => {
    const usable = series.filter(s => s.teams.includes(st.team) && s.teams.includes(st.us));
    if (st.series && !series.some(s => s.id === st.series)) st.series = "";
    fill(seriesSel, h("option", { value: "" }, "Game 1 (no games played)"),
      ...series.filter(s => s.id === st.series || usable.includes(s)).map(s => h("option", { value: s.id, selected: s.id === st.series },
        `${s.mode === "plan" ? "Plan · " : ""}series ${s.id} (${s.teams.join(" vs ")}), locked games so far`)));
  };
  fillSeries();
  seriesSel.addEventListener("change", () => { st.series = seriesSel.value; syncUrl(); void loadForecast(); });

  for (const id of ["fc-format", "fc-ruleset", "fc-runs", "fc-seed", "fc-threshold"]) $(id).addEventListener("change", () => {
    window.clearTimeout(fcTimer); // holding an arrow key in a number box changes it many times a second
    fcTimer = window.setTimeout(() => void loadForecast(), 350);
  });
  ($("since") as HTMLInputElement).addEventListener("change", e => { st.since = (e.target as HTMLInputElement).value; void loadScout(); });
  ($("until") as HTMLInputElement).addEventListener("change", e => { st.until = (e.target as HTMLInputElement).value; void loadScout(); });
  ($("min-sample") as HTMLInputElement).addEventListener("change", e => {
    const n = Number((e.target as HTMLInputElement).value);
    if (Number.isInteger(n) && n >= 1 && n <= 50) { st.minSample = n; void loadScout(); }
    else toast("Minimum sample must be a whole number from 1 to 50.");
  });
  $("reset").addEventListener("click", () => { st.patches = []; st.since = ""; st.until = ""; st.minSample = 5; void loadScout(); });
  $("show-picks").addEventListener("click", () => setShowBans(false));
  $("show-bans").addEventListener("click", () => setShowBans(true));

  await loadScout();
  await loadForecast();
  if (location.hash === "#forecast") $("forecast").scrollIntoView();
}

function setShowBans(b: boolean): void {
  st.showBans = b;
  $("show-picks").setAttribute("aria-pressed", String(!b));
  $("show-bans").setAttribute("aria-pressed", String(b));
  if (st.view) renderShift(st.view.shift);
}

initHelp("scout");
boot().catch(e => toast(`Could not load scouting: ${(e as Error).message}`));
