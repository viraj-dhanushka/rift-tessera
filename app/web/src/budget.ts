// Series Budget (F7): compare two champion plans for a Fearless series. All planning happens on the server.

import { $, api, type DataSource, fill, formatName, h, linkPages, plural, post, sourceBanner, sourceLine, toast } from "./common.js";
import { initHelp, term } from "./help.js";

type Tier = "comfort" | "playable" | "emergency" | "outside pool";
interface Cell {
  game: number; state: "played" | "picked" | "planned" | "conflict" | "open"; champion: string | null; tier: Tier | null;
  open_share: number | null; denies: string[]; comfort: { median: number; p10: number; p90: number; short_share: number } | null;
}
interface Option { champion: string; tier: Tier; games: number | null; win_rate: number | null; blocked: Record<string, string>; }
interface PlayerRow { player: string; role: string; has_pool: boolean; cells: Cell[]; options: Option[]; first_short_game: number | null; }
interface Short { game: number; player: string; }
interface Plan {
  id: string; mode: "live" | "plan"; root: string; format: string; ruleset: string; wins: Record<string, number>;
  team: string; them: string; name: string; note: string; start: number; last: number;
  objective: { reserve: number; deny: number; text: string; constraints: string[] };
  players: PlayerRow[]; conflicts: string[]; notes: string[];
  summary: { slots: number; planned: number; strength: number; strength_max: number; short_us: Short[]; short_them: Short[];
             denies: { champion: string; game: number; from: string[] }[] };
  label: string; seed: number; runs: number; threshold: number; no_pool: string[]; data_source: DataSource;
}
interface SeriesItem { id: string; mode: string; teams: string[]; format: string; games: number; root: string; name: string; }

const params = new URLSearchParams(location.search);
const st = {
  root: params.get("series") ?? "demo",
  sides: [params.get("a"), params.get("b")] as (string | null)[],
  series: [] as SeriesItem[],
  plans: new Map<string, Plan>(),
  busy: false,
};

const branches = () => st.series.filter(s => s.root === st.root && s.mode === "plan");
const pct = (x: number) => `${Math.round(x * 100)}%`;

function syncUrl(): void {
  const q = new URLSearchParams({ series: st.root });
  if (st.sides[0]) q.set("a", st.sides[0]);
  if (st.sides[1]) q.set("b", st.sides[1]);
  history.replaceState(null, "", `/budget?${q}`);
  linkPages(st.root);
}

async function refresh(): Promise<void> {
  st.series = await api<SeriesItem[]>("/api/series");
  const roots = st.series.filter(s => s.mode !== "plan");
  const asked = st.series.find(s => s.id === st.root);
  if (asked?.mode === "plan" && !st.sides.includes(asked.id)) st.sides[1] = asked.id; // a link to a plan shows that plan
  if (!roots.some(r => r.id === st.root)) st.root = st.series.find(s => s.id === st.root)?.root ?? roots[0].id;
  const ids = branches().map(b => b.id);
  const valid = (id: string | null) => id !== null && (id === st.root || ids.includes(id));
  // By default compare the two newest plans, or the newest with no plan at all.
  if (!valid(st.sides[0])) st.sides[0] = ids.length > 1 ? ids[ids.length - 2] : st.root;
  if (!valid(st.sides[1]) || st.sides[1] === st.sides[0]) st.sides[1] = ids.filter(i => i !== st.sides[0]).pop() ?? null;
  fill($("root-select"), ...roots.map(r => h("option", { value: r.id, selected: r.id === st.root }, `${r.id} · ${r.teams.join(" vs ")} · ${formatName(r.format)}`)));
  syncUrl();
  await loadPlans();
}

async function loadPlans(): Promise<void> {
  const el = $("plans");
  el.classList.add("busy");
  try {
    for (const id of new Set(st.sides.filter((x): x is string => x !== null))) st.plans.set(id, await api<Plan>(`/api/series/${encodeURIComponent(id)}/budget`));
    render();
  } catch (e) {
    fill(el, h("p", { class: "note" }, (e as Error).message));
  } finally {
    el.classList.remove("busy");
  }
}

/** Run one change to a plan and show the result. */
async function change(fn: () => Promise<Plan>, ok?: string): Promise<void> {
  if (st.busy) return;
  st.busy = true;
  $("plans").classList.add("busy");
  try {
    const p = await fn();
    st.plans.set(p.id, p);
    if (ok) toast(ok, true);
  } catch (e) {
    toast((e as Error).message);
  } finally {
    st.busy = false;
    $("plans").classList.remove("busy");
    render(); // also puts a refused choice back
  }
}

// ---------- render ----------

function render(): void {
  const plans = st.sides.map(id => (id ? st.plans.get(id) : undefined));
  const first = plans[0] ?? plans[1];
  if (first) {
    $("source-banner").textContent = sourceBanner(first.data_source);
    $("source-banner").title = sourceLine(first.data_source);
    $("foot").textContent = `Estimates from ${first.runs.toLocaleString()} simulated series (seed ${first.seed}). A player is short with fewer than ${first.threshold} comfort picks left.`;
  }
  fill($("plans"), ...plans.map((p, i) => (p ? planCard(p, i, plans[1 - i]) : emptyCard(first))));
}

function emptyCard(other: Plan | undefined): HTMLElement {
  return h("section", { class: "bp-card empty" },
    h("h2", {}, "No plan yet"),
    h("p", { class: "muted" }, other ? `Plan ${other.team}'s picks for Games ${other.start} to ${other.last}, then compare it with going in without a plan.` : "Create a plan to compare."),
    h("button", { class: "btn primary", type: "button", onclick: newPlan }, "New plan"));
}

function planCard(p: Plan, side: number, other: Plan | undefined): HTMLElement {
  const isPlan = p.mode === "plan";
  const pick = h("select", { "aria-label": `Plan on side ${side ? "B" : "A"}`, onchange: (ev: Event) => {
    const id = (ev.target as HTMLSelectElement).value;
    if (id === st.sides[1 - side]) st.sides[1 - side] = st.sides[side];
    st.sides[side] = id;
    syncUrl();
    void loadPlans();
  } },
    h("option", { value: st.root, selected: p.id === st.root }, "No plan (live series)"),
    ...branches().map(b => h("option", { value: b.id, selected: b.id === p.id }, b.name || b.id)));
  const games = Array.from({ length: p.last - p.start + 1 }, (_, i) => p.start + i);
  return h("section", { class: `bp-card ${isPlan ? "plan" : "live"}`, "aria-label": p.name },
    h("div", { class: "bp-head" }, h("span", { class: "bp-side" }, side ? "B" : "A"), pick,
      h("span", { class: "bp-actions" },
        isPlan ? h("button", { class: "linkish", type: "button", onclick: () => replan(p) }, "Suggest again") : null,
        isPlan ? h("button", { class: "linkish", type: "button", onclick: () => editText(p) }, "Name and note") : null,
        h("a", { class: "linkish", href: `/?series=${encodeURIComponent(p.id)}` }, "Draft Room"),
        h("a", { class: "linkish", href: `/prep?series=${encodeURIComponent(p.root)}&plan=${isPlan ? encodeURIComponent(p.id) : "none"}` }, "Prep sheet"),
        isPlan ? h("button", { class: "linkish danger", type: "button", onclick: () => void remove(p) }, "Delete") : null)),
    p.note ? h("p", { class: "bp-note" }, p.note) : null,
    ...p.conflicts.map(c => h("p", { class: "note small" }, `Plan no longer works. ${c}`)),
    ...p.notes.map(n => h("p", { class: "note small" }, n)),
    summary(p, other),
    h("p", { class: "muted small bp-key" }, "Each box: ", term("comfort", "comfort picks"), " the player still has when that game starts, then the usual range. Red: ", term("short", "running short"), "."),
    h("div", { class: "bp-scroll" }, h("table", { class: "data bp-table" },
      h("thead", {}, h("tr", {}, h("th", {}, "Player"), p.start > 1 ? h("th", {}, "Played") : null, ...games.map(g => h("th", {}, `Game ${g}`)))),
      h("tbody", {}, ...p.players.map(r => h("tr", {},
        h("th", { scope: "row" }, r.player, h("div", { class: "fc-role" }, r.role)),
        p.start > 1 ? h("td", { class: "bp-past" }, ...r.cells.filter(c => c.state === "played").map(c => h("div", {}, `G${c.game} ${c.champion ?? "—"}`))) : null,
        ...r.cells.filter(c => c.game >= p.start).map(c => planCell(p, r, c))))))),
    isPlan ? h("div", { class: "bp-objective small" },
      h("p", {}, h("strong", {}, "What the planner looks for: "), "champions each player is good at that will probably still be available when it is their turn."),
      h("ul", {}, ...p.objective.constraints.map(c => h("li", {}, c))),
      h("details", { class: "bp-how" }, h("summary", {}, "Exact formula"), h("p", {}, p.objective.text))) : h("p", { class: "muted small" }, "This is what to expect with no plan: players choose from what is left, usually their best champions first."));
}

function summary(p: Plan, other: Plan | undefined): HTMLElement {
  const s = p.summary;
  const list = (xs: Short[]) => (xs.length ? xs.map(x => `${x.player} from Game ${x.game}`).join(", ") : "Nobody");
  const better = (mine: number, theirs: number | undefined, high: boolean) =>
    other && theirs !== undefined && mine !== theirs && (high ? mine > theirs : mine < theirs) ? " better" : "";
  const planned = p.mode === "plan" && s.planned > 0;
  const otherPlanned = other && other.mode === "plan" && other.summary.planned > 0;
  const row = (label: string, value: string, detail: string, cls = "") =>
    h("div", { class: `bp-stat${cls}` }, h("span", { class: "bp-k" }, label), h("span", { class: "bp-v" }, value), h("span", { class: "muted small" }, detail));
  return h("div", { class: "bp-stats" },
    row("We run short", s.short_us.length ? `Game ${s.short_us[0].game}` : "Never", list(s.short_us),
      better(s.short_us.length, other?.summary.short_us.length, false)),
    row(`${p.them} run short`, s.short_them.length ? `Game ${s.short_them[0].game}` : "Never", list(s.short_them)),
    row("Plan strength", planned ? s.strength.toFixed(1) : "—", planned ? `of ${s.strength_max.toFixed(0)}, ${s.planned}/${s.slots} picks planned` : "nothing planned",
      planned && otherPlanned ? better(s.strength, other?.summary.strength, true) : ""),
    row("Comfort picks denied", planned ? String(s.denies.length) : "—",
      s.denies.length ? s.denies.map(d => `${d.champion} (G${d.game})`).join(", ") : planned ? "none before the last game" : "nothing planned"));
}

function planCell(p: Plan, r: PlayerRow, c: Cell): HTMLElement {
  const k = c.comfort;
  const heat = k ? (k.median < p.threshold ? "h-short" : k.median === p.threshold ? "h-thin" : "h-ok") : "";
  const left = k ? h("div", { class: `bp-left ${heat}`, title: `${r.player} at the start of Game ${c.game}: usually ${k.median} comfort picks left, range ${k.p10} to ${k.p90}. Short in ${pct(k.short_share)} of simulations.` },
    `${k.median} left`, h("span", { class: "hc-range" }, `${k.p10}–${k.p90}`)) : null;
  if (c.state === "picked") return h("td", { class: "bp-cell" }, h("strong", {}, c.champion), h("div", { class: "muted small" }, "picked"), left);
  if (p.mode !== "plan") return h("td", { class: "bp-cell" }, r.has_pool ? left : h("span", { class: "muted small" }, "no pool"));
  const used = new Map<string, string>();
  for (const q of p.players) for (const x of q.cells) if (x.champion && x.state === "planned" && !(q === r && x.game === c.game)) used.set(x.champion, `${q.player}, Game ${x.game}`);
  const group = (tier: Tier) => {
    const xs = r.options.filter(o => o.tier === tier);
    return xs.length ? h("optgroup", { label: tier }, ...xs.map(o => {
      const why = o.blocked[String(c.game)] ? "gone" : used.get(o.champion);
      return h("option", { value: o.champion, selected: o.champion === c.champion, disabled: !!why && o.champion !== c.champion },
        `${o.champion}${o.games !== null ? ` (${plural(o.games, "game")})` : ""}${why ? ` · ${why}` : ""}`);
    })) : null;
  };
  const sel = h("select", { class: `bp-pick t-${(c.tier ?? "none").replace(" ", "-")}`, "aria-label": `${r.player}, Game ${c.game}`,
    onchange: (ev: Event) => void change(() => post<Plan>(`/api/series/${encodeURIComponent(p.id)}/budget/pick`,
      { player: r.player, game: c.game, champion: (ev.target as HTMLSelectElement).value || null })) },
    h("option", { value: "", selected: !c.champion }, "No plan"),
    c.champion && !r.options.some(o => o.champion === c.champion) ? h("option", { value: c.champion, selected: true }, c.champion) : null,
    group("comfort"), group("playable"), group("emergency"));
  const meta = c.state === "conflict" ? h("div", { class: "note small" }, "gone")
    : c.champion ? h("div", { class: "muted small" }, `${c.tier} · ${c.open_share === null ? "" : `${pct(c.open_share)} likely to be available`}`,
        c.denies.length ? h("div", { class: "bp-deny", title: `A comfort pick of ${c.denies.join(", ")}` }, `denies ${c.denies.join(", ")}`) : null)
    : null;
  return h("td", { class: "bp-cell" }, sel, meta, left);
}

// ---------- dialogs ----------

function dialog(title: string, body: (HTMLElement | null)[], submit: string, onSubmit: (fd: FormData) => Promise<void>): void {
  const dlg = $<HTMLDialogElement>("dlg");
  const form = h("form", { method: "dialog" }, h("h2", {}, title), ...body,
    h("div", { class: "actions" },
      h("button", { class: "btn ghost", type: "button", onclick: () => dlg.close() }, "Cancel"),
      h("button", { class: "btn primary", type: "submit" }, submit)));
  form.addEventListener("submit", async ev => {
    ev.preventDefault();
    try { await onSubmit(new FormData(form)); dlg.close(); } catch (e) { toast((e as Error).message); }
  });
  fill(dlg, form);
  dlg.showModal();
}

const field = (label: string, control: HTMLElement) => h("label", { class: "field" }, h("span", {}, label), control);
const reserveField = (value = 2) => field("Comfort picks to keep for the last game", h("select", { name: "reserve" },
  ...[0, 1, 2, 3, 4].map(n => h("option", { value: n, selected: n === value }, n === 0 ? "0 (use the best now)" : `${n} per player`))));
const denyField = (value = 0) => field("Take the opponent's comfort picks", h("select", { name: "deny" },
  ...([[0, "Ignore"], [0.5, "Prefer them"], [1, "Prefer them strongly"]] as [number, string][]).map(([v, t]) => h("option", { value: v, selected: v === value }, t))));
const goal = (fd: FormData) => ({ reserve: Number(fd.get("reserve")), deny: Number(fd.get("deny")) });

function newPlan(): void {
  const live = st.series.find(s => s.id === st.root);
  if (!live) return;
  const n = live.games;
  const from = Array.from({ length: n + 1 }, (_, i) => n - i);
  dialog("New plan", [
    field("Name", h("input", { type: "text", name: "name", maxlength: 60, placeholder: "e.g. Save for Game 5" })),
    field("Start from", h("select", { name: "upto" }, ...from.map(g => h("option", { value: g }, g === n ? "Where the series is now" : g === 0 ? "The start of the series" : `After Game ${g}`)))),
    h("div", { class: "row" }, reserveField(), denyField()),
    field("Note (optional)", h("textarea", { name: "note", maxlength: 500 })),
  ], "Create plan", async fd => {
    const v = await post<{ series: { id: string } }>(`/api/series/${encodeURIComponent(st.root)}/branch`,
      { upto_game: Number(fd.get("upto")), name: fd.get("name"), note: fd.get("note"), suggest: goal(fd) });
    // Keep an existing plan on side A and show the new one beside it.
    if (st.sides[1] && st.sides[1] !== st.root) st.sides[0] = st.sides[1];
    st.sides[1] = v.series.id;
    await refresh();
    toast("Plan created. The live series is unchanged.", true);
  });
}

function replan(p: Plan): void {
  dialog(`Suggest picks for ${p.name}`, [
    h("p", { class: "muted small" }, "This replaces the picks planned in this plan."),
    h("div", { class: "row" }, reserveField(p.objective.reserve), denyField(p.objective.deny)),
  ], "Suggest", async fd => {
    await change(() => post<Plan>(`/api/series/${encodeURIComponent(p.id)}/budget/suggest`, goal(fd)), "Plan updated.");
  });
}

function editText(p: Plan): void {
  dialog("Name and note", [
    field("Name", h("input", { type: "text", name: "name", required: true, maxlength: 60, value: p.name })),
    field("Note", h("textarea", { name: "note", maxlength: 500 }, p.note)),
  ], "Save", async fd => {
    await api(`/api/series/${encodeURIComponent(p.id)}/budget`, { method: "PUT", body: JSON.stringify({ name: fd.get("name"), note: fd.get("note") }) });
    await refresh();
  });
}

async function remove(p: Plan): Promise<void> {
  if (!confirm(`Delete the plan "${p.name}"? The live series and other plans are not affected.`)) return;
  try {
    await api(`/api/series/${encodeURIComponent(p.id)}`, { method: "DELETE" });
    st.plans.delete(p.id);
    st.sides = st.sides.map(x => (x === p.id ? null : x));
    await refresh();
    toast("Plan deleted.", true);
  } catch (e) { toast((e as Error).message); }
}

$("btn-new-plan").addEventListener("click", newPlan);
$<HTMLSelectElement>("root-select").addEventListener("change", ev => {
  st.root = (ev.target as HTMLSelectElement).value;
  st.sides = [null, null];
  void refresh().catch(e => toast((e as Error).message));
});
initHelp("budget");
refresh().catch(e => toast(`Could not load the plans: ${(e as Error).message}`));
