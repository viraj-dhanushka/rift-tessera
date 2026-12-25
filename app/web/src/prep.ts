// Prep Sheet (F11): one printable page per opponent. The server decides what is on it.

import { $, api, type Child, type DataSource, fill, formatName, h, linkPages, plural, RULE_MEANS, ruleName, sourceLine, toast } from "./common.js";
import { initHelp } from "./help.js";

interface Rate { count: number; total: number; unit: string; value: number | null; low: boolean; text: string; }
interface Watch { game: number; player: string; role: string; median: number; p10: number; p90: number; short_share: number; comfort: { champion: string; games: number | null }[]; }
interface Cell { game: number; state: string; champion: string | null; tier: string | null; open_share: number | null; comfort: { median: number; p10: number; p90: number } | null; }
interface PlayerPlan { player: string; role: string; has_pool: boolean; cells: Cell[]; backups: { champion: string; tier: string; games: number | null }[]; more: number; }
interface Sheet {
  us: string; them: string; format: string; score: Record<string, number>;
  next_game: { number: number; last: number; our_side: "blue" | "red" | null; we_draft_first: boolean | null } | null;
  tendencies: { items: { text: string; rate: Rate }[]; games: number; series: number; note: string };
  shifts: { summary: string[]; series: number; note: string; columns: { number: number; games: number; low_sample: boolean; picks: { champion: string; rate: Rate }[] }[] };
  watch: { targets: Watch[]; risks: Watch[]; note: string };
  moves: { game: number; pinned: boolean; notes: string[]; dropped: string[]; clashes: string[];
           items: { kind: "pick" | "ban"; champion: string; headline: string; low_sample: boolean; cost: string | null }[] };
  plan: { has_plan: boolean; name: string; note: string; games: number[]; players: PlayerPlan[]; warnings: string[] };
  built: { on: string; ruleset: string; win_model: string | null; data_source: DataSource; since: string | null; patches: [string, string] | null;
           dates: [string, string] | null; min_sample: number | null; label: string; pools: string[];
           forecast: { seed: number; runs: number; threshold: number } | null; deny: { seed: number; runs: number } };
}
interface SeriesItem { id: string; mode: string; teams: string[]; format: string; root: string; name: string; }

const params = new URLSearchParams(location.search);
const st = { series: params.get("series") ?? "demo", plan: params.get("plan"), since: params.get("since") ?? "", items: [] as SeriesItem[], seq: 0 };
const pct = (x: number) => `${Math.round(x * 100)}%`;
const plans = () => st.items.filter(s => s.mode === "plan" && s.root === st.series);

/** Moves pinned in the Draft Room, for this series and the chosen plan. They are kept in this browser. */
function pins(): string[] {
  const out = new Set<string>();
  for (const id of [st.series, st.plan]) {
    if (!id) continue;
    try { for (const p of JSON.parse(localStorage.getItem(`rt-deny-pinned:${id}`) || "[]") as string[]) out.add(p); } catch { /* ignore a broken entry */ }
  }
  return [...out];
}

function clearPins(): void {
  for (const id of [st.series, st.plan]) localStorage.removeItem(`rt-deny-pinned:${id}`);
  void load();
}

async function start(): Promise<void> {
  st.items = await api<SeriesItem[]>("/api/series");
  const asked = st.items.find(s => s.id === st.series);
  if (asked?.mode === "plan") { st.plan ??= asked.id; st.series = asked.root; }
  const roots = st.items.filter(s => s.mode !== "plan");
  if (!roots.some(r => r.id === st.series)) st.series = roots[0].id;
  fill($("ps-series"), ...roots.map(r => h("option", { value: r.id, selected: r.id === st.series }, `${r.id} · ${r.teams.join(" vs ")} · ${formatName(r.format)}`)));
  $<HTMLInputElement>("ps-since").value = st.since;
  await load();
}

async function load(): Promise<void> {
  const mine = plans();
  // With nothing asked for, use the newest plan. "none" means no plan on purpose.
  const plan = st.plan === "none" || mine.some(p => p.id === st.plan) ? st.plan as string : mine[mine.length - 1]?.id ?? "none";
  st.plan = plan;
  fill($("ps-plan"), h("option", { value: "none", selected: plan === "none" }, "No plan"), ...mine.map(p => h("option", { value: p.id, selected: p.id === plan }, p.name || p.id)));
  const url = new URLSearchParams({ series: st.series, plan });
  if (st.since) url.set("since", st.since);
  history.replaceState(null, "", `/prep?${url}`);
  linkPages(st.series);
  const q = new URLSearchParams();
  if (plan !== "none") q.set("plan", plan);
  if (st.since) q.set("since", st.since);
  const pinned = pins();
  for (const p of pinned) q.append("pin", p);
  fill($("ps-pins"), ...pinned.length ? [`${plural(pinned.length, "pinned move")} from the Draft Room. `, h("button", { class: "linkish", type: "button", onclick: clearPins }, "Clear pins")]
    : ["Nothing is pinned, so the sheet shows the top moves. Pin moves under the grid in the Draft Room to choose your own."]);
  const seq = ++st.seq;
  if (!$("sheet").childElementCount) fill($("sheet"), h("p", { class: "ps-none" }, "Building the sheet…"));
  $("sheet").classList.add("busy");
  try {
    const s = await api<Sheet>(`/api/series/${encodeURIComponent(st.series)}/prep?${q}`);
    if (seq === st.seq) render(s);
  } catch (e) {
    if (seq === st.seq) fill($("sheet"), h("p", {}, `The prep sheet is not available: ${(e as Error).message}`));
  } finally {
    if (seq === st.seq) $("sheet").classList.remove("busy");
  }
}

// ---------- render ----------

const low = (on: boolean) => (on ? h("span", { class: "ps-low" }, "low sample") : null);
const section = (title: string, basis: string, cls: string, ...kids: Child[]) =>
  h("section", { class: `ps-sec ${cls}` }, h("h2", {}, title, basis ? h("span", { class: "ps-basis" }, basis) : null), ...kids);
const games = (n: number | null) => (n === null ? "" : ` (${n})`);

function render(s: Sheet): void {
  document.title = `Prep sheet · ${s.us} vs ${s.them}`; // also the suggested PDF file name
  const n = s.next_game;
  const f = s.built.forecast;
  const runs = f ? `${f.runs.toLocaleString("en")} simulated series` : "";
  const watched = runs && s.plan.has_plan ? `If we follow the plan: ${runs}` : runs;
  const range = n ? (n.number === n.last ? `Game ${n.last}` : `Games ${n.number} to ${n.last}`) : "";
  fill($("sheet"),
    h("header", { class: "ps-head" },
      h("div", {}, h("h1", {}, `${s.us} vs ${s.them}`),
        h("p", {}, [`${formatName(s.format)}, ${ruleName(s.built.ruleset)}`, `score ${s.score[s.us]}–${s.score[s.them]}`].join(" · "))),
      n ? h("div", { class: "ps-next" }, h("strong", {}, `Next: Game ${n.number}`),
        h("p", {}, n.our_side ? `We are ${n.our_side} side${n.we_draft_first === null ? "" : n.we_draft_first ? ", drafting first" : ", drafting second"}` : "Sides not set")) : h("strong", {}, "Series over")),
    h("div", { class: "ps-cols ps-scouting" },
      section("What they repeat", s.tendencies.games ? `${plural(s.tendencies.games, "game")}, ${s.tendencies.series} series` : "", "",
        s.tendencies.note ? h("p", { class: "ps-none" }, s.tendencies.note) : null,
        h("ol", {}, ...s.tendencies.items.map(t => h("li", {}, `${t.text} `, h("b", {}, t.rate.text), low(t.rate.low)))),
        s.shifts.columns.length ? h("p", { class: "ps-line" }, h("b", {}, "Most picked by game number"), h("span", { class: "ps-dim" }, " (Fearless series)")) : null,
        ...s.shifts.columns.map(c => h("p", {}, `Game ${c.number}: `,
          c.picks.map(p => `${p.champion} ${p.rate.count}/${p.rate.total}`).join(", "), low(c.low_sample)))),
      section("How they shift under Fearless", s.shifts.series ? `${s.shifts.series} Fearless series` : "", "",
        s.shifts.note ? h("p", { class: "ps-none" }, s.shifts.note) : null,
        h("ul", {}, ...s.shifts.summary.map(x => h("li", {}, x))))),
    section(s.moves.pinned ? `Our moves for Game ${s.moves.game}` : `Top moves for Game ${s.moves.game} (none pinned)`,
      `${s.plan.has_plan ? "If nobody follows a plan" : "Estimates"}: ${s.built.deny.runs} simulated series`, "",
      ...[...s.moves.clashes, ...s.moves.notes].map(x => h("p", { class: "ps-warn" }, x)),
      h("ul", { class: "ps-moves" }, ...s.moves.items.map(m => h("li", {}, h("span", { class: `ps-kind ps-${m.kind}` }, m.kind),
        h("span", {}, `${m.headline}.`, low(m.low_sample), m.cost ? h("span", { class: "ps-dim" }, ` ${m.cost}.`) : null)))),
      s.moves.items.length || s.moves.dropped.length ? null : h("p", { class: "ps-none" }, "No moves to recommend."),
      s.moves.dropped.length ? h("p", { class: "ps-warn" }, `Pinned, but no longer possible or no data: ${s.moves.dropped.join(", ")}.`) : null),
    h("div", { class: "ps-cols" },
      section(`Targets: ${s.them} running short`, watched, "", watch(s.watch.targets, s.watch.note)),
      section(`Our risks: ${s.us} running short`, watched, "", watch(s.watch.risks, s.watch.note))),
    section(s.plan.has_plan ? `Our plan: ${s.plan.name}` : "Our pools (no plan chosen)", [range, runs].filter(Boolean).join(" · "), "",
      s.plan.note ? h("p", { class: "ps-note" }, s.plan.note) : null,
      s.plan.warnings.length ? h("p", { class: "ps-warn" }, s.plan.warnings.join(" ")) : null,
      s.plan.players.length ? planTable(s.plan) : null,
      s.plan.players.length ? h("p", { class: "ps-key" }, s.plan.has_plan ? "Percentage: share of simulations in which the planned champion was still open. " : "",
        "Left: comfort picks the player still has when that game starts.") : null),
    built(s));
  fitToPage();
}

/** Shrink a very full sheet a little so it prints on one page. Past the limit it runs on to a second page; nothing is cut. */
function fitToPage(): void {
  const sheet = $("sheet");
  // The smaller of A4 and Letter in each direction, less 8 mm margins and a few mm to spare.
  const paper = h("div", { class: "ps-measure" });
  const copy = sheet.cloneNode(true) as HTMLElement;
  copy.removeAttribute("id");
  paper.append(copy);
  document.body.append(paper);
  const limit = 259 * 96 / 25.4;
  let fit = 1;
  copy.style.setProperty("--fit", "1");
  while (paper.offsetHeight > limit && fit > 0.84) {
    fit = Math.round((fit - 0.02) * 100) / 100;
    copy.style.setProperty("--fit", String(fit));
  }
  paper.remove();
  sheet.style.setProperty("--fit", String(fit));
}

function watch(rows: Watch[], note: string): HTMLElement {
  if (note) return h("p", { class: "ps-none" }, note);
  if (!rows.length) return h("p", { class: "ps-none" }, "Nobody runs short in the forecast.");
  return h("ul", {}, ...rows.map(r => h("li", {}, h("b", {}, `${r.player} (${r.role}) from Game ${r.game}`),
    `: ${plural(r.median, "comfort pick")} left (range ${r.p10}–${r.p90}), short in ${pct(r.short_share)} of simulations. `,
    r.comfort.length ? h("span", { class: "ps-dim" }, `Not used yet: ${r.comfort.map(c => `${c.champion}${games(c.games)}`).join(", ")}`) : h("span", { class: "ps-dim" }, "No unused comfort picks"))));
}

function planTable(p: Sheet["plan"]): HTMLElement {
  return h("table", { class: "ps-plan" },
    h("thead", {}, h("tr", {}, h("th", {}, "Player"), ...p.games.map(g => h("th", {}, `Game ${g}`)), h("th", {}, p.has_plan ? "Also in pool" : "Best in pool"))),
    h("tbody", {}, ...p.players.map(r => h("tr", {},
      h("th", { scope: "row" }, r.player, h("div", { class: "ps-dim" }, r.role)),
      ...r.cells.map(c => h("td", {},
        c.champion ? h("b", { class: c.state === "conflict" ? "gone" : "" }, c.champion) : p.has_plan ? h("span", { class: "ps-dim" }, "open") : null,
        h("div", { class: "ps-dim ps-cell" }, [
          c.state === "conflict" ? "gone" : c.state === "picked" ? "picked" : c.tier && c.open_share !== null ? `${c.tier} ${pct(c.open_share)}` : "",
          c.comfort && r.has_pool ? `${c.comfort.median} left` : ""].filter(Boolean).join(" · ")))),
      h("td", { class: "ps-back" }, r.has_pool ? r.backups.map(b => `${b.champion}${b.tier === "comfort" ? games(b.games) : ` (${[b.games, b.tier].filter(x => x !== null).join(", ")})`}`).join(", ") || "nothing left" : "no pool",
        r.more ? h("span", { class: "ps-dim" }, `, +${r.more} more`) : null)))));
}

function built(s: Sheet): HTMLElement {
  const b = s.built;
  const f = b.forecast;
  return h("footer", { class: "ps-built" },
    h("p", {}, h("b", {}, "Words: "), RULE_MEANS[b.ruleset] ? `${ruleName(b.ruleset)}: ${RULE_MEANS[b.ruleset]} ` : "",
      "Comfort pick: a champion the player knows well and plays often. Top, jungle, mid, bot and support: the five player roles. ",
      "Ban: block a champion for one game. 37/59 games: it happened in 37 of 59."),
    h("p", {}, [
      `Built ${b.on}`, `Rules: ${ruleName(b.ruleset)}`,
      b.patches ? `Patches ${b.patches[0] === b.patches[1] ? b.patches[0] : `${b.patches[0]} to ${b.patches[1]}`}` : "Patches: none",
      b.dates ? `Scouting games ${b.dates[0]} to ${b.dates[1]}` : null,
      f ? `Forecast seed ${f.seed}, ${f.runs.toLocaleString("en")} runs` : null,
      `Moves seed ${b.deny.seed}, ${b.deny.runs} runs`, `Win model ${b.win_model ?? "none"}`,
    ].filter(Boolean).join(" · ") + "."),
    h("p", {}, `${sourceLine(b.data_source)} ${b.label ? `${b.label}. ` : ""}Pools: ${b.pools.join(", ") || "none"}; a number in brackets is games on that champion.`,
      b.min_sample ? ` "Low sample" means fewer than ${b.min_sample} games.` : "",
      f ? ` Short means fewer than ${f.threshold} comfort picks. Forecast figures are estimates, not win chances.` : ""));
}

$<HTMLSelectElement>("ps-series").addEventListener("change", ev => { st.series = (ev.target as HTMLSelectElement).value; st.plan = null; void load(); });
$<HTMLSelectElement>("ps-plan").addEventListener("change", ev => { st.plan = (ev.target as HTMLSelectElement).value; void load(); });
$<HTMLInputElement>("ps-since").addEventListener("change", ev => { st.since = (ev.target as HTMLInputElement).value; void load(); });
$("ps-print").addEventListener("click", () => window.print());
initHelp("prep");
start().catch(e => toast(`Could not load the prep sheet: ${(e as Error).message}`));
