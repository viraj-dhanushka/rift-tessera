// Help for people new to League of Legends: an introduction on every page, a plain explanation behind
// each marked word, and a short guided example. It explains what is on screen and works nothing out itself.
import { $, type Child, fill, h, toast } from "./common.js";

/** Plain meanings. The definitions follow the code: see series/locks.py, scouting/tendencies.py and pools/. */
const TERMS = {
  champion: ["Champion", "A character in the game, each with its own abilities. Every player controls one per game."],
  draft: ["Draft", "The part before each game when the two teams take turns to ban and pick champions."],
  ban: ["Ban", "Blocking a champion so that neither team can pick it in this game."],
  pick: ["Pick", "Choosing a champion for one of your players to use in this game."],
  series: ["Series, or best of 5", "Two teams play several games against each other. In a best of 5, the first to win three games wins."],
  fearless: ["Fearless", "A rule for a series: a champion picked in one game can't be picked again in later games. Under Hard Fearless that applies to both teams. Under Soft Fearless it applies only to the team that picked it."],
  pool: ["Champion pool", "The champions a player is ready to play, sorted into comfort, playable and emergency. Lists built from match data are sorted by how often the player picked each one recently."],
  comfort: ["Comfort pick", "A champion the player knows well and plays often. Below it come playable (used now and then) and emergency (last resort)."],
  short: ["Running short", "A player has almost no comfort picks left, normally fewer than 2, so they may have to play something they are weaker on."],
  deny: ["Deny", "Picking a champion yourself so that the opponent can't use it later in the series."],
  role: ["Role", "Each of a team's five players has one job, named after where they play: top, jungle, mid, bot or support."],
  side: ["Blue side and red side", "The two ends of the map. Each team starts a game from one of them."],
  blind: ["Blind or counter", "Blind: a team picks for a role before seeing who it will face there. Counter: it waits, then picks an answer."],
  rotation: ["First picks", "The picks made in the first half of the draft, before the second round of bans. They often show what a team wants most."],
  flex: ["Flex pick", "A champion the team uses in more than one role, so the opponent can't tell who will play it."],
  patch: ["Patch", "A version of the game. Each update can make champions stronger or weaker."],
  estimate: ["Estimate", "A calculated guess based on past games or simulations. It is not a promise."],
  simulation: ["Simulated series", "The computer plays out the bans and picks of the games still to come many times, using each player's champion pool, then counts what happened."],
  count: ["Numbers like 37/59", "It happened in 37 of 59 games. More games make a number more trustworthy. “Low sample” means there were too few games to rely on."],
  jungle: ["Jungle start", "The jungler collects gold from monsters between the lanes. They start in the top or bottom half of the map and usually finish in the other, so the start hints at where they will help first."],
  objective: ["Objectives", "Big monsters that make the whole team stronger. The dragon is in the bottom half of the map. The void grubs and later the Rift Herald are in the top half."],
  firstblood: ["First blood", "The first kill of the game. It gives extra gold."],
  gold: ["Gold lead", "Gold buys stronger items. +500 means the team had earned 500 more than its opponent by then, and a minus means less."],
  lock: ["Lock", "Marks a game as finished. In a Fearless series its picks then count as used in later games."],
  plan: ["Plan", "A what-if copy of the series. You can try ideas in it without changing the real one."],
} as const;
export type Term = keyof typeof TERMS;

/** A word that explains itself when pointed at, tapped or opened with the keyboard. */
export const term = (key: Term, text: string) => h("button", { class: "term", type: "button", "data-term": key }, text);

// ---------- the explanation bubble ----------

const bubble = h("div", { class: "term-tip", id: "term-tip", role: "tooltip", popover: "manual" });
let shownFor: HTMLElement | null = null;
let held = false; // opened by a click, so it stays until dismissed

function show(el: HTMLElement, hold: boolean): void {
  const def = TERMS[el.dataset.term as Term];
  if (!def) return;
  if (shownFor !== el) hide();
  fill(bubble, h("strong", {}, def[0]), h("span", {}, def[1]));
  shownFor = el;
  held = hold;
  el.setAttribute("aria-describedby", bubble.id);
  // The browser's top layer keeps it above an open dialog.
  if (!bubble.matches(":popover-open")) bubble.showPopover();
  place(el);
}
function place(el: HTMLElement): void {
  const at = el.getBoundingClientRect();
  const box = bubble.getBoundingClientRect();
  const below = at.bottom + 6 + box.height <= innerHeight;
  bubble.style.top = `${Math.max(8, below ? at.bottom + 6 : at.top - box.height - 6)}px`;
  bubble.style.left = `${Math.max(8, Math.min(at.left, document.documentElement.clientWidth - box.width - 8))}px`;
}
function hide(): void {
  shownFor?.removeAttribute("aria-describedby");
  shownFor = null;
  held = false;
  if (bubble.matches(":popover-open")) bubble.hidePopover();
}

function wireTerms(): void {
  document.body.append(bubble);
  const termAt = (ev: Event) => (ev.target instanceof Element ? ev.target.closest<HTMLElement>(".term") : null);
  document.addEventListener("pointerover", ev => { const el = termAt(ev); if (el && ev.pointerType === "mouse" && !held) show(el, false); });
  document.addEventListener("pointerout", ev => { if (termAt(ev) && ev.pointerType === "mouse" && !held) hide(); });
  document.addEventListener("focusin", ev => { const el = termAt(ev); if (el?.matches(":focus-visible")) show(el, false); });
  document.addEventListener("focusout", ev => { if (termAt(ev) && !held) hide(); });
  document.addEventListener("click", ev => {
    const el = termAt(ev);
    if (!el) { if (!(ev.target instanceof Node && bubble.contains(ev.target))) hide(); return; }
    if (held && shownFor === el) hide(); else show(el, true);
  });
  // Capture, so Escape closes only the bubble and not the dialog or drawer behind it.
  document.addEventListener("keydown", ev => {
    if (ev.key === "Escape" && shownFor) { ev.preventDefault(); ev.stopPropagation(); hide(); }
  }, true);
  // Moving to a word with the keyboard can scroll the page, so follow the word while it is on screen.
  addEventListener("scroll", () => {
    if (!shownFor) return;
    const at = shownFor.getBoundingClientRect();
    if (at.height && at.bottom > 0 && at.top < innerHeight) place(shownFor); else hide();
  }, { capture: true, passive: true });
  addEventListener("resize", hide);
}

// ---------- introduction on each page ----------

export type Page = "draft" | "budget" | "scout" | "pools" | "prep";
const PAGES: { page: Page; path: string; name: string; what: string }[] = [
  { page: "draft", path: "/", name: "Draft Room", what: "Follow a draft as it happens and see what to pick or ban next." },
  { page: "scout", path: "/scout", name: "Scouting", what: "See what the opponent usually does, from their past games." },
  { page: "budget", path: "/budget", name: "Series Budget", what: "Plan who plays which champion in the games still to come." },
  { page: "pools", path: "/pools", name: "Pools", what: "Say which champions each player can play." },
  { page: "prep", path: "/prep", name: "Prep Sheet", what: "Print the important parts on one page for the team." },
];

const idea = (): Child[] => [
  "In League of Legends, two teams of five play against each other. Before each game comes the ", term("draft", "draft"), ": the teams take turns to ",
  term("ban", "ban"), " and ", term("pick", "pick"), " ", term("champion", "champions"), ". Under the ", term("fearless", "Fearless"),
  " rule, a champion used in one game can't be used again later in the ", term("series", "series"),
  ", so players can run out of the ones they know best.",
];

const INTRO: Record<Page, () => { title: string; text: Child[] }> = {
  draft: () => ({ title: "New to this? Start here", text: [...idea(), " Rift Tessera shows a coach what is gone, who is running out, and what to pick next."] }),
  scout: () => ({ title: "What this page shows", text: [
    "What a team did in past games, the opponent's or your own: what they often ", term("ban", "ban"), " and ", term("pick", "pick"), ", what they save for later games, and when each player is likely to be ",
    term("short", "running short"), ". A number like ", term("count", "37/59"), " means it happened in 37 of 59 games."] }),
  budget: () => ({ title: "What this page shows", text: [
    "Under the ", term("fearless", "Fearless"), " rule, using a good champion now means not having it later. This page shows how many ", term("comfort", "comfort picks"),
    " each player should have left in each game. Make a ", term("plan", "plan"), " to spread them over the series."] }),
  pools: () => ({ title: "What this page shows", text: [
    "Each player's ", term("pool", "champion pool"), ": the ", term("champion", "champions"), " they can play, from ", term("comfort", "comfort"),
    " (knows it well) to emergency (last resort). The other pages use these lists."] }),
  prep: () => ({ title: "What this page shows", text: [
    "A one-page summary for the team before a match: what the opponent usually does, what to ", term("pick", "pick"), " and ", term("ban", "ban"), ", and which players are ",
    term("short", "running short"), " of champions they know well."] }),
};

const seenKey = (page: Page) => `rt-intro-hidden:${page}`;
function seen(page: Page): boolean {
  try { return localStorage.getItem(seenKey(page)) !== null; } catch { return false; }
}

/** Put the introduction and the "New here?" button on a page. */
export function initHelp(page: Page): void {
  wireTerms();
  const dlg = h("dialog", { class: "dialog help", "aria-labelledby": "help-title" });
  document.body.append(dlg);
  const open = () => { helpDialog(dlg, page); dlg.showModal(); dlg.scrollTop = 0; };
  const button = h("button", { class: "btn ghost", type: "button", onclick: open }, "New here?");
  document.querySelector(".topbar-controls")?.append(button);
  if (seen(page)) return;

  const { title, text } = INTRO[page]();
  const card = h("section", { class: "intro", "aria-labelledby": "intro-title" },
    h("div", {}, h("h2", { id: "intro-title" }, title), h("p", {}, ...text), h("p", { class: "muted small" }, "Point at or tap a word with a dotted line to see what it means.")),
    h("div", { class: "intro-actions" },
      page === "draft" ? h("button", { class: "btn primary", type: "button", onclick: () => startGuide() }, "Show me in 3 steps") : null,
      h("button", { class: "btn ghost", type: "button", onclick: () => {
        try { localStorage.setItem(seenKey(page), "1"); } catch { /* private mode: it comes back next time */ }
        card.remove();
        button.focus();
      } }, "Hide")));
  document.querySelector(".topbar")?.after(card);
}

function helpDialog(dlg: HTMLDialogElement, page: Page): void {
  // Use the page's own links, which carry the series on screen.
  const href = (path: string) => [...document.querySelectorAll<HTMLAnchorElement>(".pages a")].find(a => new URL(a.href).pathname === path)?.href ?? path;
  const guide = page === "draft"
    ? h("button", { class: "btn primary", type: "button", onclick: () => { dlg.close(); startGuide(); } }, "Show me in 3 steps")
    : h("a", { class: "btn primary", href: `${href("/")}${href("/").includes("?") ? "&" : "?"}guide=1` }, "Show me in 3 steps");
  fill(dlg,
    h("h2", { id: "help-title" }, "What is Rift Tessera?"),
    h("p", {}, ...idea()),
    h("p", {}, "Rift Tessera helps a coach plan for that. It shows what is gone, who is running out, and what to pick next."),
    h("h3", {}, "The pages"),
    h("ul", { class: "help-pages" }, ...PAGES.map(p => h("li", {},
      p.page === page ? h("strong", {}, p.name) : h("a", { href: href(p.path) }, p.name), p.page === page ? " (this page): " : ": ", p.what))),
    h("h3", {}, "Words you will see"),
    h("dl", {}, ...Object.values(TERMS).flatMap(([name, text]) => [h("dt", {}, name), h("dd", {}, text)])),
    h("div", { class: "actions" }, guide, h("button", { class: "btn", type: "button", onclick: () => dlg.close() }, "Close")));
}

// ---------- guided example (Draft Room) ----------

export interface GuideStep { target: string; title: string; text: Child[]; }
let guideSteps: (() => GuideStep[]) | null = null;
let guideAt = -1;
let guideFrom: HTMLElement | null = null;
const guideCard = h("section", { class: "guide", "aria-labelledby": "guide-title", hidden: true });

/** The page supplies the steps, so they describe the series that is really on screen. */
export function setGuide(steps: () => GuideStep[]): void {
  guideSteps = steps;
  document.body.append(guideCard);
  guideCard.addEventListener("keydown", ev => { if (ev.key === "Escape") { ev.stopPropagation(); endGuide(); } });
}

export function startGuide(): void {
  if (!guideSteps?.().length) { toast("The draft is still loading. Try again in a moment."); return; }
  guideFrom = document.activeElement as HTMLElement | null;
  goTo(0);
}

function endGuide(): void {
  guideAt = -1;
  guideCard.hidden = true;
  delete guideCard.dataset.step;
  document.body.classList.remove("guiding");
  document.querySelector(".guide-target")?.classList.remove("guide-target");
  if (guideFrom?.isConnected) guideFrom.focus();
}

function goTo(i: number): void {
  guideAt = i;
  refreshGuide();
  document.querySelector(".guide-target")?.classList.remove("guide-target");
  const el = $(guideSteps?.()[i].target ?? "");
  document.body.classList.add("guiding"); // leaves room under the page for the card
  el.classList.add("guide-target");
  el.scrollIntoView({ block: "start" }); // at once: a redraw would stop a smooth scroll half way
  guideCard.querySelector<HTMLElement>("h2")?.focus({ preventScroll: true });
}

const prepLink = () => document.querySelector<HTMLAnchorElement>('.pages a[href*="prep"]')?.href ?? "/prep"; // carries the series on screen

/** Called after the page redraws: the text may now be out of date. */
export function refreshGuide(): void {
  if (guideAt < 0 || !guideSteps) return;
  const steps = guideSteps();
  const s = steps[guideAt];
  const text = h("p", {}, ...s.text);
  const old = guideCard.querySelector(".guide-text");
  if (old && guideCard.dataset.step === String(guideAt)) { // keep the buttons, and the focus on them
    if (old.textContent !== text.textContent) fill(old as HTMLElement, text);
    const link = guideCard.querySelector("a");
    if (link) link.href = prepLink();
    return;
  }
  guideCard.dataset.step = String(guideAt);
  guideCard.hidden = false;
  const last = guideAt === steps.length - 1;
  fill(guideCard,
    h("p", { class: "muted small" }, `Step ${guideAt + 1} of ${steps.length}`),
    h("h2", { id: "guide-title", tabindex: "-1" }, s.title),
    h("div", { class: "guide-text", "aria-live": "polite" }, text),
    h("div", { class: "actions" },
      h("button", { class: "btn ghost", type: "button", onclick: endGuide }, last ? "Close" : "Stop"),
      guideAt ? h("button", { class: "btn", type: "button", onclick: () => goTo(guideAt - 1) }, "Back") : null,
      last ? h("a", { class: "btn primary", href: prepLink() }, "See the summary page")
        : h("button", { class: "btn primary", type: "button", onclick: () => goTo(guideAt + 1) }, "Next")));
}
