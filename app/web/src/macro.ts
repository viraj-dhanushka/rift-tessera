// F8 Macro Context Cards: how a team's early game goes with a champion. Shared by Scouting and the Draft Room.
// Every number comes from the server with its number of games; nothing is worked out here.
import { api, type Child, type DataSource, fill, h, plural, sourceLine, toast } from "./common.js";
import { term } from "./help.js";

interface Rate { count: number; total: number; value: number | null; low: boolean; text: string; }
interface Median { text: string; value: number; total: number; low: boolean; }
interface Row { key: string; group: string; label: string; kind: "rate" | "median"; here: Rate | Median | null; rest: Rate | Median | null; }
interface PlayedGame { series: string; source: string; event: string; date: string; patch: string; game: number; opponent: string; side: string; won: boolean; objective: string | null; gold_15: string | null; }
export interface MacroCard {
  team: string; champion: string | null; min_sample: number; games: number; other_games: number; wins: Rate | null;
  roles: { role: string; count: number }[]; summary: string[]; low: boolean;
  groups: { title: string; rows: Row[] }[]; not_available: { label: string; reason: string }[];
  from_games: PlayedGame[]; picks: { champion: string; games: number }[]; data_source: DataSource;
}

const lowTag = (low: boolean) => (low ? h("span", { class: "low-tag" }, "low sample") : null);

function cell(row: Row, c: Rate | Median | null): Child {
  if (!c) return h("span", { class: "muted small" }, "no data");
  if (row.kind === "median") {
    const m = c as Median;
    return h("span", { class: `rate${m.low ? " low" : ""}`, title: `Middle value of ${plural(m.total, "game")}` },
      h("span", { class: "rate-num" }, m.text), h("span", { class: "rate-pct" }, plural(m.total, "game")), lowTag(m.low));
  }
  const r = c as Rate;
  const pct = Math.round((r.value ?? 0) * 100);
  return h("span", { class: `rate${r.low ? " low" : ""}`, title: r.text },
    h("span", { class: "rate-bar", "aria-hidden": "true" }, h("span", { style: `width:${pct}%` })),
    h("span", { class: "rate-num" }, `${r.count}/${r.total}`), h("span", { class: "rate-pct" }, `${pct}%`), lowTag(r.low));
}

const GROUP_TERM = { "Jungle start": "jungle", "Their first objective": "objective", "First to get": "firstblood", "Gold": "gold" } as const;
const groupName = (title: string): Child => (title in GROUP_TERM ? term(GROUP_TERM[title as keyof typeof GROUP_TERM], title) : title);

/** The figures. With a champion there are two columns: the games with it, and the team's other games. */
export function macroTable(c: MacroCard): HTMLElement {
  const both = c.champion !== null && c.other_games > 0;
  return h("table", { class: "data macro" },
    h("thead", {}, h("tr", {}, h("th", { scope: "col" }, "Early game"),
      h("th", { scope: "col" }, c.champion ? `With ${c.champion}` : "How often"), both ? h("th", { scope: "col" }, `Without ${c.champion}`) : null)),
    ...c.groups.map(g => h("tbody", {},
      h("tr", { class: "macro-group" }, h("th", { scope: "rowgroup", colspan: both ? 3 : 2 }, groupName(g.title))),
      ...g.rows.map(r => h("tr", {}, h("th", { scope: "row" }, r.label), h("td", {}, cell(r, r.here)), both ? h("td", {}, cell(r, r.rest)) : null)))));
}

export const notRecorded = (c: MacroCard) => h("p", { class: "muted small macro-note" },
  "Not available: ", c.not_available.map(n => `${n.label} (${n.reason})`).join("; "), ".");

const dlg = h("dialog", { class: "dialog macro-card", "aria-labelledby": "macro-title" });

function gamesList(c: MacroCard): HTMLElement {
  return h("details", {}, h("summary", {}, `The ${plural(c.games, "game")} behind this card`),
    h("div", { class: "macro-games" }, h("table", { class: "data" },
      h("thead", {}, h("tr", {}, ...["Date", "Against", "Game", "Side", "Result", "First objective", "Gold at 15"].map(x => h("th", { scope: "col" }, x)))),
      h("tbody", {}, ...c.from_games.map(g => h("tr", { title: `${g.event || `${g.source} series`} · series ${g.series} · patch ${g.patch}` },
        h("th", { scope: "row" }, g.date), h("td", {}, g.opponent), h("td", {}, g.game), h("td", {}, h("span", { class: `side-tag ${g.side}` }, g.side)),
        h("td", {}, g.won ? "Won" : "Lost"), h("td", {}, g.objective ?? "no data"), h("td", {}, g.gold_15 ?? "no data")))))));
}

/** Open the card for a champion. `filters` are the page's own patch, date and sample filters, if it has any. */
export async function openMacro(team: string, champion: string, filters = new URLSearchParams()): Promise<void> {
  const q = new URLSearchParams(filters);
  q.set("team", team);
  q.set("champion", champion);
  try {
    const c = await api<MacroCard>(`/api/macro?${q}`);
    if (!dlg.isConnected) document.body.append(dlg);
    const filtered = ["patch", "since", "until"].some(k => filters.has(k));
    fill(dlg,
      h("h2", { id: "macro-title", tabindex: "-1", autofocus: true }, `${c.champion}, played by ${c.team}`),
      h("p", { class: "muted" }, `${plural(c.games, "game")}${filtered ? " that match your filters" : ""}`,
        c.wins ? `, ${c.wins.count} won` : "", c.roles.length ? ` · ${c.roles.map(r => (c.roles.length > 1 ? `${r.role} ${r.count}` : r.role)).join(", ")}` : ""),
      h("ul", { class: "callouts" }, ...c.summary.map(s => h("li", {}, s))),
      c.games ? h("div", { class: "macro-scroll" }, macroTable(c)) : null,
      c.games ? gamesList(c) : null,
      h("p", { class: "muted small" }, "This shows what happened in these games. It does not prove that the champion was the reason: opponents and patches differ too."),
      notRecorded(c),
      h("p", { class: "muted small" }, sourceLine(c.data_source)),
      h("div", { class: "actions" }, h("button", { class: "btn", type: "button", onclick: () => dlg.close() }, "Close")));
    if (!dlg.open) dlg.showModal();
    dlg.scrollTop = 0;
  } catch (e) { toast((e as Error).message); }
}

/** A champion's name that opens its card. */
export const champCard = (team: string, champion: string, filters?: () => URLSearchParams) =>
  h("button", { class: "champ-link", type: "button", "aria-haspopup": "dialog", title: `How ${team} play their early game with ${champion}`,
    onclick: () => void openMacro(team, champion, filters?.()) }, champion);
