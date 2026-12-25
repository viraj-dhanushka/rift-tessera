// Shared helpers for the Rift Tessera pages: a tiny DOM builder, the JSON API client and toasts.
export function h(tag, attrs = {}, ...kids) {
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
export const $ = (id) => document.getElementById(id);
export function fill(el, ...kids) {
    el.replaceChildren();
    for (const k of kids)
        if (k !== null && k !== undefined && k !== false)
            el.append(k instanceof Node ? k : String(k));
}
export const sourceLine = (d) => `${d.text} Source: ${d.label}${d.seed === null ? "" : `, seed ${d.seed}`}.`;
/** The same, in everyday words for the banner. The rest goes in its tooltip and on the prep sheet. */
export const sourceBanner = (d) => (d.seed === null ? sourceLine(d) : `${d.text} The teams, players and results are made up.`);
const RULES = { hard_fearless: "Hard Fearless", soft_fearless: "Soft Fearless", standard: "Standard rules" };
export const ruleName = (name) => RULES[name] ?? name.replaceAll("_", " ");
/** What the rule means for the next games. Empty for a custom rule this does not know. */
export const RULE_MEANS = {
    hard_fearless: "A champion picked in one game can't be picked again in this series, by either team.",
    soft_fearless: "A team can't pick a champion again if it already used it in this series. The other team still can.",
    standard: "Every champion is available again in each new game.",
};
export const formatName = (f) => f.replace(/^bo(\d)$/i, "Best of $1");
export const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
export async function api(path, init) {
    const res = await fetch(path, { headers: { "Content-Type": "application/json" }, ...init });
    const body = await res.json().catch(() => ({}));
    if (!res.ok) {
        const detail = body.detail;
        throw new Error(typeof detail === "string" ? detail : Array.isArray(detail) ? detail.map((d) => d.msg).join("; ") : `HTTP ${res.status}`);
    }
    return body;
}
/** Make the page links open the series on screen. Scouting is per team, so its link is left alone. */
export function linkPages(series) {
    for (const a of document.querySelectorAll(".pages a:not([aria-current])")) {
        const path = new URL(a.href).pathname;
        if (path !== "/scout")
            a.href = `${path}?series=${encodeURIComponent(series)}`;
    }
}
export const post = (path, data) => api(path, { method: "POST", body: JSON.stringify(data) });
let toastTimer = 0;
export function toast(msg, ok = false) {
    const t = $("toast");
    t.textContent = msg;
    t.className = ok ? "toast ok" : "toast";
    t.hidden = false;
    window.clearTimeout(toastTimer);
    toastTimer = window.setTimeout(() => { t.hidden = true; }, ok ? 2200 : 5200);
}
