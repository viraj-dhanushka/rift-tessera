// Pools (F10): import, edit and export champion pools. The server reads files and checks every value.

import { $, api, type Child, type DataSource, fill, h, linkPages, plural, post, sourceBanner, sourceLine, toast } from "./common.js";
import { initHelp } from "./help.js";

type Tier = "comfort" | "playable" | "emergency";
type Field = "player" | "role" | "champion" | "tier" | "note" | "games" | "win_rate";
type FixField = "champion" | "player" | "tier";
interface Entry { champion: string; tier: Tier; games: number | null; win_rate: number | null; note: string; source: string; }
interface PoolView {
  team: string; players: { player: string; role: string; entries: Entry[] }[]; sources: string[]; entries: number;
  can_undo: boolean; can_reset: boolean; in_data: boolean;
}
interface Page extends PoolView {
  teams: { name: string; has_pool: boolean }[]; champions: string[]; limits: { bytes: number; rows: number };
  derive: { window: number; comfort_min: number; playable_min: number }; data_source: DataSource;
}
interface FileRows { rows: string[][]; sheets: string[]; sheet: string; notes: string[]; header: number; mapping: Partial<Record<Field, number>>; mappings: Partial<Record<Field, number>>[]; }
interface Changes { added: number; removed: number; updated: number; }
interface Issue { field: FixField; value: string; rows: number[]; options: string[]; text: string; fix: string | null; }
interface Preview {
  issues: Issue[]; open_issues: number; ready: number; changes: Changes; applied: boolean; pool?: PoolView;
  rows: { row: number; player: string; champion: string; status: "ok" | "unresolved" | "skipped"; messages: string[]; entry: (Entry & { player: string }) | null }[];
}

const SKIP = "__skip__";
const TIERS: Tier[] = ["comfort", "playable", "emergency"];
const FIELDS: [Field, string][] = [["player", "Player"], ["role", "Role"], ["champion", "Champion"], ["tier", "Tier"], ["note", "Note"], ["games", "Games"], ["win_rate", "Win rate"]];

interface Import {
  team: string; file: File; data: FileRows; header: number; mapping: Partial<Record<Field, number>>;
  fixes: Record<FixField, Record<string, string>>; mode: "merge" | "replace"; preview: Preview | null; error: string;
}
// Each kind of request has its own counter, so only a newer one of the same kind overrides it.
const st = { page: null as Page | null, imp: null as Import | null, reading: false, applying: false, loads: 0, reads: 0, checks: 0 };
const params = new URLSearchParams(location.search);

const winRate = (e: Entry) => (e.win_rate === null || !e.games ? "" : `${Math.round(e.win_rate * 100)}% over `);
const record = (e: Entry) => (e.games === null ? "not set" : `${winRate(e)}${plural(e.games, "game")}`);
const changeText = (c: Changes) => [c.added && `${c.added} added`, c.updated && `${c.updated} updated`, c.removed && `${c.removed} removed`].filter(Boolean).join(", ") || "no changes";

async function load(team?: string): Promise<void> {
  const seq = ++st.loads;
  let p: Page;
  try {
    p = await api<Page>(`/api/pools${team ? `?team=${encodeURIComponent(team)}` : ""}`);
  } catch (e) {
    if (seq !== st.loads) return;
    render(); // the menu goes back to the team on screen
    throw e;
  }
  if (seq !== st.loads) return;
  if (st.imp && st.imp.team !== p.team) closeImport(); // its fixes belong to the other team's roster
  if (st.page?.team !== p.team) $("pl-players").replaceChildren(); // so do half-typed edits
  st.page = p;
  const q = new URLSearchParams({ team: p.team });
  const series = params.get("series");
  if (series) q.set("series", series);
  history.replaceState(null, "", `/pools?${q}`);
  fill($("source-banner"), sourceBanner(p.data_source));
  $("source-banner").title = sourceLine(p.data_source);
  fill($("pl-champions"), ...p.champions.map(c => h("option", { value: c })));
  render();
}

function show(view: PoolView): void {
  if (!st.page || st.page.team !== view.team) return;
  Object.assign(st.page, view);
  const t = st.page.teams.find(x => x.name === view.team);
  if (t) t.has_pool = view.entries > 0;
  render();
}

/** Changes run one after another, so an edit made while another is saving is not lost. */
let queue: Promise<unknown> = Promise.resolve();
function enqueue<T>(job: () => Promise<T>): Promise<T> {
  const next = queue.then(job);
  queue = next.catch(() => undefined);
  return next;
}

/** Run one change on the server. On failure the page goes back to what the server has. */
function change<T extends PoolView>(path: string, body: Record<string, unknown>, done?: (r: T) => string): Promise<boolean> {
  const team = st.page?.team;
  return enqueue(async () => {
    try {
      const r = await post<T>(`/api/pools/${path}`, { team, ...body });
      show(r);
      if (st.imp) void check(); // an open import is compared with the pool as it is now
      if (done) toast(done(r), true);
      return true;
    } catch (e) {
      toast((e as Error).message);
      render();
      return false;
    }
  });
}

// ---------- the pool ----------

// Redrawing between pressing and releasing the mouse would swallow the click, so it waits.
let pressed = false;
let waiting = false;
let importWaiting = false;
let redrawing = false; // removing a field that has focus can fire its blur event
addEventListener("pointerdown", () => { pressed = true; }, true);
for (const type of ["pointerup", "pointercancel"]) addEventListener(type, () => {
  pressed = false;
  if (waiting) setTimeout(render);
  if (importWaiting) setTimeout(renderImport);
}, true);

const savingNotes = new Map<string, string>(); // notes on their way to the server; the reply has the saved text

function render(): void {
  waiting = pressed;
  if (pressed || !st.page) return;
  const p = st.page;
  // Keep half-typed additions and the reader's place.
  const list = $("pl-players");
  const active = document.activeElement as HTMLElement | null;
  const focused = active && (list.contains(active) || $("pl-actions").contains(active)) ? active : null;
  const caret = focused instanceof HTMLInputElement && focused.type === "text" ? focused.selectionStart : null;
  const typed = [...list.querySelectorAll<HTMLInputElement>("[data-k^=note-]")].filter(x => x.value !== x.defaultValue && savingNotes.get(x.dataset.k ?? "") !== x.value);
  const drafts = new Map([...list.querySelectorAll<HTMLFormElement>("form")].map(f => [f.dataset.player, new FormData(f)]));
  fill($("pl-team"), ...p.teams.map(t => h("option", { value: t.name, selected: t.name === p.team }, t.has_pool ? t.name : `${t.name} (no pool)`)));
  const file = h("input", { id: "pl-file", type: "file", accept: ".csv,.tsv,.txt,.xlsx", hidden: true,
    onchange: (ev: Event) => { const f = (ev.target as HTMLInputElement).files?.[0]; if (f) void open(f); } });
  fill($("pl-actions"),
    file,
    h("button", { class: "btn primary", type: "button", "data-k": "import", onclick: () => file.click() }, "Import CSV or Excel"),
    p.entries ? h("a", { class: "btn", href: `/api/pools/export.csv?team=${encodeURIComponent(p.team)}`, download: "" }, "Export CSV") : null,
    p.in_data ? h("button", { class: "btn", type: "button", "data-k": "derive", onclick: deriveDialog }, "Build from match data") : null,
    h("button", { class: "btn ghost", type: "button", "data-k": "undo", disabled: !p.can_undo, onclick: () => void change("undo", {}, () => "Undone") }, "Undo"),
    p.can_reset ? h("button", { class: "btn ghost", type: "button", "data-k": "reset", onclick: () => void change("reset", {}, () => "Back to the original pool. Undo brings your changes back") }, "Reset to original") : null,
    h("span", { class: "muted small" }, p.entries ? `${plural(p.entries, "champion")}, source: ${p.sources.join(", ")}` : "No pool yet"));
  redrawing = true;
  fill(list, ...p.players.map(player));
  redrawing = false;
  for (const f of list.querySelectorAll<HTMLFormElement>("form")) {
    for (const [k, v] of drafts.get(f.dataset.player) ?? []) (f.elements.namedItem(k) as HTMLInputElement).value = String(v);
  }
  const find = (k?: string) => k ? document.querySelector<HTMLInputElement>(`main [data-k="${CSS.escape(k)}"]:not(:disabled)`) : null;
  for (const x of typed) { const now = find(x.dataset.k); if (now) now.value = x.value; }
  if (focused) {
    // What had focus may be gone now, such as a removed row. Stay near it.
    const to = find(focused.dataset.k) ?? find(focused.dataset.near) ?? find("import");
    to?.focus();
    if (caret !== null && to?.type === "text") to.setSelectionRange(caret, caret);
  }
}

function player(r: PoolView["players"][number]): HTMLElement {
  const add = async (ev: Event) => {
    ev.preventDefault();
    const f = ev.target as HTMLFormElement;
    const data = new FormData(f);
    const champion = String(data.get("champion")).trim();
    if (!champion) return;
    if (!await change("entry", { player: r.player, champion, tier: data.get("tier"), note: data.get("note"), new: true }, () => `Added to ${r.player}`)) return;
    const now = document.querySelector<HTMLFormElement>(`form[data-player="${CSS.escape(r.player)}"]`);
    // Leave it alone if the next one is already being typed.
    if (!now || [...new FormData(now)].some(([k, v]) => v !== data.get(k))) return;
    now.reset();
    if (now.contains(document.activeElement) || document.activeElement === document.body) now.querySelector("input")?.focus();
  };
  return h("section", { class: "pl-player", "aria-label": r.player },
    h("h2", {}, r.player, h("span", { class: "muted small" }, ` ${r.role} · ${TIERS.map(t => `${r.entries.filter(e => e.tier === t).length} ${t}`).join(", ")}`)),
    r.entries.length ? h("div", { class: "pl-scroll" }, h("table", { class: "data" },
      h("thead", {}, h("tr", {}, ...["Champion", "Tier", "Record", "Note", "Source"].map(x => h("th", { scope: "col" }, x)), h("th", {}, h("span", { class: "visually-hidden" }, "Remove")))),
      h("tbody", {}, ...r.entries.map(e => entry(r.player, e))))) : h("p", { class: "muted small" }, "No champions yet."),
    h("form", { class: "pl-add", "data-player": r.player, autocomplete: "off", onsubmit: (ev: Event) => void add(ev) },
      h("input", { type: "text", name: "champion", list: "pl-champions", placeholder: "Add a champion", "data-k": `add-${r.player}`, "aria-label": `Champion to add for ${r.player}`, autocomplete: "off" }),
      tierSelect("comfort", { name: "tier", "aria-label": "Tier", "data-k": `add-tier-${r.player}` }),
      h("input", { type: "text", name: "note", placeholder: "Note (optional)", "aria-label": "Note", maxlength: 500, "data-k": `add-note-${r.player}` }),
      h("button", { class: "btn small", type: "submit", "data-k": `add-button-${r.player}` }, "Add")));
}

const tierSelect = (value: Tier, attrs: Record<string, unknown>) =>
  h("select", attrs, ...TIERS.map(t => h("option", { value: t, selected: t === value }, t)));

function entry(who: string, e: Entry): HTMLElement {
  const name = `${e.champion}, ${who}`;
  const near = `add-${who}`;
  // Send only what changed, so two quick edits cannot undo each other.
  const save = (field: { tier: string } | { note: string }) => change("entry", { player: who, champion: e.champion, ...field });
  // On leaving the field, not on "change": browsers skip that event for text put back by a redraw.
  const saveNote = async (ev: Event) => {
    const k = `note-${name}`;
    const note = (ev.target as HTMLInputElement).value;
    if (redrawing || note.trim() === e.note || savingNotes.get(k) === note) return;
    savingNotes.set(k, note);
    await save({ note });
    if (savingNotes.get(k) === note) savingNotes.delete(k);
  };
  return h("tr", {},
    h("th", { scope: "row" }, e.champion),
    h("td", {}, tierSelect(e.tier, { "aria-label": `Tier of ${name}`, "data-k": `tier-${name}`, "data-near": near, onchange: (ev: Event) => void save({ tier: (ev.target as HTMLSelectElement).value }) })),
    h("td", { class: "pl-rec" }, record(e)),
    h("td", { class: "pl-note" }, h("input", { type: "text", value: e.note, maxlength: 500, "aria-label": `Note on ${name}`, "data-k": `note-${name}`,
      "data-near": near, onblur: (ev: Event) => void saveNote(ev),
      onkeydown: (ev: KeyboardEvent) => { if (ev.key === "Enter") void saveNote(ev); } })),
    h("td", { class: "muted" }, e.source),
    h("td", {}, h("button", { class: "linkish", type: "button", "aria-label": `Remove ${name}`, "data-k": `remove-${name}`, "data-near": near,
      onclick: () => void change("remove", { player: who, champion: e.champion }, () => `Removed ${e.champion}. Undo brings it back`) }, "Remove")));
}

function deriveDialog(): void {
  const p = st.page;
  if (!p) return;
  const dlg = $<HTMLDialogElement>("dlg");
  const n = h("input", { type: "number", min: 5, max: 200, value: p.derive.window, required: true });
  fill(dlg, h("form", { onsubmit: async (ev: Event) => {
    ev.preventDefault();
    dlg.close();
    await change<PoolView & { changes: Changes; no_games: string[] }>("derive", { window: Number(n.value) }, r =>
      `Built from the last ${n.value} games: ${changeText(r.changes)}.${r.no_games.length ? ` No games for ${r.no_games.join(", ")}, so their pool is unchanged.` : ""}`);
  } },
    h("h2", {}, "Build from match data"),
    h("p", {}, `Replaces the pool of every ${p.team} player who has games in the data with the champions they played. You can undo it.`),
    h("label", { class: "field" }, h("span", {}, "Most recent games per player (5 to 200)"), n),
    h("p", { class: "muted small" }, `Comfort is ${p.derive.comfort_min} or more picks in those games, playable ${p.derive.playable_min} to ${p.derive.comfort_min - 1}, emergency fewer. These entries are labelled "derived".`),
    h("div", { class: "actions" }, h("button", { class: "btn", type: "button", onclick: () => dlg.close() }, "Cancel"), h("button", { class: "btn primary", type: "submit" }, "Build"))));
  dlg.showModal();
}

// ---------- import ----------

async function open(file: File, sheet?: string): Promise<void> {
  if (st.applying) { toast("Wait for the import to finish."); render(); return; }
  const limit = st.page?.limits.bytes ?? 0;
  if (limit && file.size > limit) { toast(`${file.name} is larger than the ${limit / 1024 / 1024} MB limit.`); render(); return; }
  const seq = ++st.reads;
  const team = st.page?.team ?? "";
  st.reading = true; // the import on screen cannot be applied while its replacement is being read
  renderImport();
  try {
    const q = new URLSearchParams({ filename: file.name });
    if (sheet !== undefined) q.set("sheet", sheet);
    const data = await api<FileRows>(`/api/pools/read?${q}`, { method: "POST", body: file, headers: { "Content-Type": "application/octet-stream" } });
    if (seq !== st.reads) return;
    st.reading = false;
    if (team !== st.page?.team) return;
    st.imp = { team, file, data, header: data.header, mapping: { ...data.mapping }, fixes: { champion: {}, player: {}, tier: {} }, mode: st.imp?.mode ?? "merge", preview: null, error: "" };
    render(); // clears the file input, so the same file can be chosen again
    await check();
    if (sheet === undefined) $("pl-import").querySelector<HTMLElement>("h2")?.focus();
  } catch (e) {
    if (seq !== st.reads) return;
    st.reading = false;
    toast((e as Error).message);
    render();
    renderImport(); // the sheet menu goes back to the sheet that is shown
  }
}

const importBody = (imp: Import, apply: boolean) =>
  ({ team: imp.team, rows: imp.data.rows, header: imp.header, mapping: imp.mapping, fixes: imp.fixes, mode: imp.mode, apply });

async function check(): Promise<void> {
  const imp = st.imp;
  if (!imp) return;
  const seq = ++st.checks;
  try {
    const p = await post<Preview>("/api/pools/import", importBody(imp, false));
    if (seq !== st.checks) return;
    imp.preview = p;
    imp.error = "";
  } catch (e) {
    if (seq !== st.checks) return;
    imp.preview = null;
    imp.error = (e as Error).message;
  }
  renderImport();
}

async function apply(): Promise<void> {
  const imp = st.imp;
  if (!imp || st.reading || st.applying) return;
  st.applying = true; // from the click on, so what is applied is what was on screen
  renderImport();
  const body = importBody(imp, true);
  return enqueue(async () => {
    try {
      const p = await post<Preview>("/api/pools/import", body);
      st.applying = false;
      if (st.imp === imp) closeImport();
      if (p.pool) show(p.pool);
      toast(`Imported ${imp.file.name}: ${changeText(p.changes)}.`, true);
    } catch (e) {
      st.applying = false;
      toast((e as Error).message);
      void check();
    }
  });
}

function closeImport(): void {
  st.imp = null;
  st.reading = false;
  st.reads++;
  st.checks++;
  renderImport();
}

const colName = (i: number) => (i >= 26 ? String.fromCharCode(64 + Math.floor(i / 26)) : "") + String.fromCharCode(65 + (i % 26));
const rowList = (rows: number[]) => `row${rows.length === 1 ? "" : "s"} ${rows.slice(0, 8).join(", ")}${rows.length > 8 ? ` and ${rows.length - 8} more` : ""}`;

function renderImport(): void {
  const el = $("pl-import");
  const imp = st.imp;
  el.hidden = !imp;
  importWaiting = pressed && !!imp;
  if (importWaiting) return;
  if (!imp) { fill(el); return; }
  const busy = st.reading || st.applying;
  // Rebuilding the panel must not lose the reader's place.
  const focused = el.contains(document.activeElement) ? (document.activeElement as HTMLElement).dataset.k : undefined;
  const openDetails = el.querySelector("details")?.open ?? false;
  const d = imp.data;
  const width = d.rows[0]?.length ?? 0;
  const title = (i: number) => {
    const text = (imp.header ? d.rows[imp.header - 1][i] : d.rows.find(r => r[i])?.[i]) || "";
    return `${colName(i)}${text ? `: ${imp.header ? text : `"${text}"`}` : ""}`;
  };
  const p = imp.preview;
  const messages = p ? p.rows.filter(r => r.messages.length) : [];
  fill(el,
    h("div", { class: "pl-imp-head" }, h("h2", { tabindex: -1 }, `Import ${imp.file.name} into ${imp.team}`),
      h("button", { class: "btn small ghost", type: "button", disabled: st.applying, onclick: closeImport }, "Cancel")),
    ...d.notes.map(n => h("p", { class: "note small" }, n)),
    h("h3", {}, "1. Columns"),
    h("div", { class: "pl-map" },
      d.sheets.length > 1 ? h("label", { class: "field" }, h("span", {}, "Sheet"), h("select", { "data-k": "sheet", onchange: (ev: Event) => void open(imp.file, (ev.target as HTMLSelectElement).value) },
        ...d.sheets.map(s => h("option", { value: s, selected: s === d.sheet }, s)))) : null,
      h("label", { class: "field" }, h("span", {}, "Header row"), h("select", { "data-k": "header", onchange: (ev: Event) => { 
        imp.header = Number((ev.target as HTMLSelectElement).value);
        if (imp.header) imp.mapping = { ...d.mappings[imp.header - 1] };
        void check();
      } },
        h("option", { value: 0, selected: imp.header === 0 }, "No header"),
        ...d.rows.slice(0, Math.max(20, imp.header)).map((r, i) => r.some(Boolean) ? h("option", { value: i + 1, selected: imp.header === i + 1 }, `Row ${i + 1}: ${r.filter(Boolean).slice(0, 3).join(", ").slice(0, 40)}`) : null))),
      ...FIELDS.map(([f, label]) => h("label", { class: "field" }, h("span", {}, label), h("select", { "data-k": `map-${f}`, onchange: (ev: Event) => {
        const v = (ev.target as HTMLSelectElement).value;
        if (v === "") delete imp.mapping[f]; else imp.mapping[f] = Number(v);
        void check();
      } }, h("option", { value: "" }, "Not in the file"), ...Array.from({ length: width }, (_, i) => h("option", { value: i, selected: imp.mapping[f] === i }, title(i))))))),
    imp.error ? h("p", { class: "note" }, imp.error) : null,
    ...(p ? [
      h("h3", {}, "2. Values to fix"),
      p.issues.length ? h("p", { class: p.open_issues ? "note small" : "muted small" }, p.open_issues ? `${plural(p.open_issues, "value")} not recognised. Say what each one means, or leave it out.` : "Every value has an answer.")
        : h("p", { class: "muted small" }, "Every champion, player and tier was recognised."),
      p.issues.length ? h("ul", { class: "pl-issues" }, ...p.issues.map(i => issue(imp, i))) : null,
      messages.length ? h("ul", { class: "small pl-msgs" }, ...messages.map(r => h("li", {}, `Row ${r.row}${r.champion ? ` (${r.champion})` : ""}: ${r.messages.join("; ")}.`))) : null,
      h("h3", {}, "3. Import"),
      h("div", { class: "pl-mode", role: "radiogroup", "aria-label": "How to import" },
        mode(imp, "merge", "Add and update", "Champions already in the pool but not in the file stay."),
        mode(imp, "replace", "Replace", "Each player in the file gets exactly the champions listed for them. Other players are not touched.")),
      h("div", { class: "pl-apply" },
        h("button", { class: "btn primary", type: "button", "data-k": "apply", disabled: busy || p.open_issues > 0 || !p.ready, onclick: () => void apply() }, `Import ${plural(p.ready, "champion")}`),
        h("span", { class: "muted small", role: "status" }, st.applying ? "Importing…" : st.reading ? "Reading the file…" : p.open_issues ? "Fix the values above first." : `${changeText(p.changes)}. ${plural(p.rows.filter(r => r.status === "skipped").length, "row")} left out.`)),
      h("details", { open: openDetails }, h("summary", {}, `All ${plural(p.rows.length, "row")}`), h("div", { class: "pl-scroll pl-rows" }, h("table", { class: "data" },
        h("thead", {}, h("tr", {}, ...["Row", "Player", "Champion", "Tier", "Record", "Note", "Result"].map(x => h("th", { scope: "col" }, x)))),
        h("tbody", {}, ...p.rows.map(r => h("tr", { class: `pl-${r.status}` }, h("td", {}, r.row), h("td", {}, r.entry?.player ?? r.player), h("td", {}, r.entry?.champion ?? r.champion),
          h("td", {}, r.entry?.tier ?? ""), h("td", {}, r.entry ? record(r.entry) : ""), h("td", { class: "pl-note" }, r.entry?.note ?? ""),
          h("td", {}, r.status === "ok" ? "import" : r.status === "skipped" ? "left out" : "needs a fix"))))))),
    ] as Child[] : []));
  for (const x of el.querySelectorAll<HTMLSelectElement>(".pl-map select, .pl-issues select, .pl-mode input")) x.disabled = st.applying || (st.reading && x.dataset.k !== "sheet");
  if (focused) el.querySelector<HTMLElement>(`[data-k="${CSS.escape(focused)}"]`)?.focus();
}

function issue(imp: Import, i: Issue): HTMLElement {
  const set = (v: string) => { if (v) imp.fixes[i.field][i.value] = v; else delete imp.fixes[i.field][i.value]; void check(); };
  const all = i.field === "champion" ? st.page?.champions ?? [] : i.field === "tier" ? TIERS : (st.page?.players ?? []).map(x => x.player);
  const rest = all.filter(x => !i.options.includes(x));
  const opt = (v: string) => h("option", { value: v, selected: i.fix === v }, v);
  return h("li", { class: i.fix ? "done" : "" },
    h("span", {}, `${i.text} `, h("span", { class: "muted small" }, `(${rowList(i.rows)})`)),
    h("select", { "aria-label": `${i.text}: what it means`, "data-k": `fix-${i.field}-${i.value}`, onchange: (ev: Event) => set((ev.target as HTMLSelectElement).value) },
      h("option", { value: "", selected: !i.fix }, "Choose…"),
      i.options.length ? h("optgroup", { label: "Suggestions" }, ...i.options.map(opt)) : null,
      h("optgroup", { label: `All ${i.field}s` }, ...rest.map(opt)),
      h("option", { value: SKIP, selected: i.fix === SKIP }, i.rows.length === 1 ? "Leave this row out" : "Leave these rows out")));
}

function mode(imp: Import, value: "merge" | "replace", label: string, text: string): HTMLElement {
  return h("label", {}, h("input", { type: "radio", name: "pl-mode", value, checked: imp.mode === value, "data-k": `mode-${value}`, onchange: () => { imp.mode = value; void check(); } }),
    h("span", {}, h("strong", {}, label), h("span", { class: "muted small" }, ` ${text}`)));
}

// ---------- start ----------

$<HTMLSelectElement>("pl-team").addEventListener("change", ev => {
  load((ev.target as HTMLSelectElement).value).catch(e => toast((e as Error).message));
});
document.addEventListener("dragover", ev => { if (ev.dataTransfer?.types.includes("Files")) ev.preventDefault(); });
document.addEventListener("drop", ev => {
  const f = ev.dataTransfer?.files[0];
  if (f) { ev.preventDefault(); void open(f); }
});

initHelp("pools");
async function start(): Promise<void> {
  let team = params.get("team") ?? undefined;
  const series = params.get("series");
  if (series) {
    linkPages(series);
    if (!team) team = await api<{ series: { us: string } }>(`/api/series/${encodeURIComponent(series)}`).then(v => v.series.us, () => undefined);
  }
  await load(team);
}
start().catch(e => toast(`Could not load the pools: ${(e as Error).message}`));
