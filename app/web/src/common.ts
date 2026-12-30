// Shared helpers for the Rift Tessera pages: a tiny DOM builder, the JSON API client and toasts.

export type Child = Node | string | number | null | undefined | false;
export function h<K extends keyof HTMLElementTagNameMap>(tag: K, attrs: Record<string, unknown> = {}, ...kids: Child[]): HTMLElementTagNameMap[K] {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === undefined || v === null || v === false) continue;
    if (k === "class") el.className = String(v);
    else if (k.startsWith("on") && typeof v === "function") el.addEventListener(k.slice(2), v as EventListener);
    else if (v === true) el.setAttribute(k, "");
    else el.setAttribute(k, String(v));
  }
  for (const kid of kids) {
    if (kid === null || kid === undefined || kid === false) continue;
    el.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
  }
  return el;
}
export const $ = <T extends HTMLElement = HTMLElement>(id: string) => document.getElementById(id) as T;
export function fill(el: HTMLElement, ...kids: Child[]): void {
  el.replaceChildren();
  for (const k of kids) if (k !== null && k !== undefined && k !== false) el.append(k instanceof Node ? k : String(k));
}
/** Where the match data comes from; `seed` is set only for generated data. */
export interface DataSource { label: string; seed: number | null; text: string; own_copy?: boolean; }
export const sourceLine = (d: DataSource) => `${d.text} Source: ${d.label}${d.seed === null ? "" : `, seed ${d.seed}`}.`;
/** The same, in everyday words for the banner. The rest goes in its tooltip and on the prep sheet. */
const sourceBanner = (d: DataSource) => (d.seed === null ? sourceLine(d) : `${d.text} The teams, players and results are made up.`);
/** Fill the yellow bar. On the public demo it also says the copy is the visitor's own and lets them start again. */
export function showSource(d: DataSource, extra = ""): void {
  fill($("source-banner"), sourceBanner(d) + extra, d.own_copy && " This copy is yours: nobody else sees your changes. ",
    d.own_copy && h("button", { type: "button", class: "linkish", onclick: () => void startAgain() }, "Start again"));
}
async function startAgain(): Promise<void> {
  if (!confirm("Start again? This clears your picks, plans and pool changes in this demo.")) return;
  try {
    await post("/api/restart", {});
    try { for (const k of Object.keys(localStorage)) if (k.startsWith("rt-deny-")) localStorage.removeItem(k); } catch { /* nothing was stored */ }
    location.href = "/";
  } catch (e) { toast(`Could not start again: ${(e as Error).message}`); }
}
const RULES: Record<string, string> = { hard_fearless: "Hard Fearless", soft_fearless: "Soft Fearless", standard: "Standard rules" };
export const ruleName = (name: string) => RULES[name] ?? name.replaceAll("_", " ");
/** What the rule means for the next games. Empty for a custom rule this does not know. */
export const RULE_MEANS: Record<string, string> = {
  hard_fearless: "A champion picked in one game can't be picked again in this series, by either team.",
  soft_fearless: "A team can't pick a champion again if it already used it in this series. The other team still can.",
  standard: "Every champion is available again in each new game.",
};
export const formatName = (f: string) => f.replace(/^bo(\d)$/i, "Best of $1");
export const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, { headers: { "Content-Type": "application/json" }, ...init });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail = (body as { detail?: unknown }).detail;
    const text = typeof detail === "string" ? detail : Array.isArray(detail) ? detail.map((d: { msg?: string }) => d.msg).join("; ")
      : [502, 503, 504].includes(res.status) ? "The server did not answer. Please try again." : `HTTP ${res.status}`;
    throw Object.assign(new Error(text), { status: res.status });
  }
  return body as T;
}
/** Make the page links open the series on screen. Scouting is per team, so its link is left alone. */
export function linkPages(series: string): void {
  for (const a of document.querySelectorAll<HTMLAnchorElement>(".pages a:not([aria-current])")) {
    const path = new URL(a.href).pathname;
    if (path !== "/scout") a.href = `${path}?series=${encodeURIComponent(series)}`;
  }
}

export const post = <T>(path: string, data: unknown) => api<T>(path, { method: "POST", body: JSON.stringify(data) });

let toastTimer = 0;
export function toast(msg: string, ok = false): void {
  const t = $("toast");
  t.textContent = msg;
  t.className = ok ? "toast ok" : "toast";
  t.hidden = false;
  window.clearTimeout(toastTimer);
  toastTimer = window.setTimeout(() => { t.hidden = true; }, ok ? 2200 : 5200);
}
