"use strict";
// Names shown here come from websites. They only ever become text, never HTML.

const $ = (selector, root = document) => root.querySelector(selector);
const api = new Proxy({}, { get: (_, name) => (...args) => window.pywebview.api[name](...args) });

function h(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props || {})) {
    if (value === undefined || value === null || value === false) continue;
    if (key === "class") node.className = value;
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (key === "value" && tag !== "progress") node.value = value;
    else node.setAttribute(key, value === true ? "" : value);
  }
  node.append(...children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false));
  return node;
}

function icon(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("class", "icon");
  svg.setAttribute("aria-hidden", "true");
  const use = document.createElementNS("http://www.w3.org/2000/svg", "use");
  use.setAttribute("href", "#i-" + name);
  svg.append(use);
  return svg;
}

// ---------------------------------------------------------------- words and numbers

const many = (n, one, more = one + "s") => `${n.toLocaleString()} ${n === 1 ? one : more}`;
const short = (name, most = 22) => name.length > most ? name.slice(0, most - 1) + "…" : name;
const listed = (names, most = 3) => names.length > most + 1 ? `${names.slice(0, most).join(", ")} and ${names.length - most} more` : names.length > 1 ? `${names.slice(0, -1).join(", ")} and ${names.at(-1)}` : names[0] || "";

function size(bytes) {
  if (!bytes) return "0 B";
  const units = ["B", "KB", "MB", "GB", "TB"];
  const step = Math.min(units.length - 1, Math.floor(Math.log(bytes) / Math.log(1024)));
  const value = bytes / 1024 ** step;
  return `${value >= 100 || step === 0 ? Math.round(value) : value.toFixed(1)} ${units[step]}`;
}

function ago(seconds) {
  const passed = Date.now() / 1000 - seconds, days = Math.floor(passed / 86400);
  if (!seconds) return "";
  if (passed < 60) return "just now";
  if (passed < 3600) return `${Math.floor(passed / 60)} min ago`;
  if (passed < 86400) return `${Math.floor(passed / 3600)} h ago`;
  return days < 15 ? `${many(days, "day")} ago` : new Date(seconds * 1000).toLocaleDateString();
}

function stays(days) {
  if (days === null || days === undefined) return "Until the browser closes";
  if (days * 1440 < 60) return many(Math.max(1, Math.round(days * 1440)), "minute");
  if (days < 1) return many(Math.round(days * 24), "hour");
  if (days < 60) return many(Math.round(days), "day");
  return days < 700 ? many(Math.round(days / 30.44), "month") : many(Math.round(days / 365), "year");
}

const LEVEL = { low: ["Low", "good"], medium: ["Medium", "look"], high: ["High", "bad"] };
const riskTag = (level, score, checked = true) => h("span", { class: "tag " + (checked || level !== "low" ? LEVEL[level][1] : "") }, checked ? `${LEVEL[level][0]}, ${score}` : `${LEVEL[level][0]} so far`);

function toast(text) {
  const box = $("#toast");
  box.textContent = text;
  box.classList.add("on");
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => box.classList.remove("on"), 4500);
}

const letter = (name, big = false) => h("div", { class: "pic" + (big ? " big" : ""), "aria-hidden": "true" }, (name.match(/[\p{L}\p{N}]/u) || ["?"])[0].toUpperCase());

// A button that does something that can't be undone asks once more, in the button itself
function sure(label, again, action, kind = "btn") {
  return h("button", { class: kind, "data-focus": label, onclick: async (e) => {
    const button = e.currentTarget;
    if (button.dataset.sure) { delete button.dataset.sure; button.textContent = label; state.asking = false; await action(); return; }
    button.dataset.sure = "1"; button.textContent = again; state.asking = true;
    setTimeout(() => { if (button.dataset.sure) { delete button.dataset.sure; button.textContent = label; state.asking = false; } }, 8000);
  } }, label);
}

// ---------------------------------------------------------------- moving between views

const VIEWS = [["websites", "Websites"], ["check", "Check a website"], ["companies", "Companies"], ["computer", "Your computer"], ["browsers", "Browsers"], ["settings", "Settings"]];
const state = { view: "websites", key: null, from: "websites", filter: "all", sort: "risk", search: "", who: "follow", all: {}, status: {}, asking: false };
const pictures = {};
let drawn = "";      // what the page was last drawn from, so an unchanged one is left alone
let loaded = null;   // which version of which page was asked for last
let turn = 0;

function go(view, key = null) {
  if (key && !state.key) state.from = state.view;
  Object.assign(state, { view: key ? "website" : view, key, asking: false, all: {} });
  drawn = "";
  loaded = null;
  turn++;
  $("#main").replaceChildren(h("p", {}, "Loading…"));
  $("#main").scrollTop = 0;
  drawNav();
  refresh().then(() => $("#main").focus({ preventScroll: true }));
}

function drawNav() {
  const here = state.key ? state.from : state.view;
  $("#nav").replaceChildren(...VIEWS.map(([id, label]) => h("li", {}, h("button", { "aria-current": here === id ? "page" : null, onclick: () => go(id) }, icon(id), label))));
}

function draw(data, build) {
  const now = JSON.stringify(data) + JSON.stringify([state.filter, state.sort, state.search, state.who, state.all]);
  if (now === drawn || state.asking) return;
  drawn = now;
  const main = $("#main"), focused = document.activeElement?.dataset?.focus, top = main.scrollTop;
  const open = [...main.querySelectorAll("details[open]")].map((d) => d.dataset.id), typed = $("#address")?.value, cursor = document.activeElement?.selectionStart;
  const [header, ...rest] = [build(data)].flat(Infinity).filter(Boolean);
  main.replaceChildren(header, h("div", { class: "page" }, rest));
  main.querySelectorAll("details").forEach((d) => { d.open = open.includes(d.dataset.id); });
  if (typed && $("#address")) $("#address").value = typed;
  main.scrollTop = top;
  if (focused) {
    const again = [...main.querySelectorAll("[data-focus]")].find((n) => n.dataset.focus === focused);
    again?.focus({ preventScroll: true });
    if (again?.setSelectionRange && again.value) again.setSelectionRange(cursor, cursor);
  }
}

// Asks for a page again when something changed, or while something is going on that it shows
async function refresh(force = false) {
  const mine = turn;
  state.status = await api.status();
  drawWatch();
  const s = state.status, wanted = `${mine} ${s.version} ${s.reading} ${s.finished} ${s.busy}`;
  const live = (state.view === "check" && (s.checking || s.watching)) || state.view === "browsers";
  if (!force && !live && loaded === wanted) return;
  const data = await LOAD[state.view]();
  if (mine !== turn) return;
  loaded = wanted;
  draw(data, DRAW[state.view]);
}

function drawWatch() {
  const s = state.status;
  $("#watch").textContent = !s.ready || s.reading ? "Reading your browsers…" : s.watching ? "Watching along in the other window." : s.checking ? `Checking ${many(s.checking, "website")}…` : "";
}

const head = (title, text, ...actions) => h("div", { class: "head" }, h("div", {}, h("h1", {}, title), text && h("p", {}, text)), h("div", { class: "actions" }, actions));
const again = (build, data) => { drawn = ""; draw(data, build); };
const website = (site, name, props = {}) => h("button", { class: "link", onclick: () => go("website", site), ...props }, name || site);

// ---------------------------------------------------------------- Websites

const mine = (s) => s.visited || s.checked_at;
const FILTERS = {
  all: ["All", mine], high: ["High", (s) => mine(s) && s.level === "high"], medium: ["Medium", (s) => mine(s) && s.level === "medium"], low: ["Low", (s) => mine(s) && s.level === "low"],
  unchecked: ["Not checked", (s) => s.visited && !s.checked && !s.local], never: ["Never opened", (s) => !mine(s)],
};
const SORTS = { risk: ["Highest risk", (a, b) => b.score - a.score || b.last - a.last], last: ["Last used", (a, b) => b.last - a.last], cookies: ["Most cookies", (a, b) => b.cookies - a.cookies], name: ["Name", (a, b) => a.name.localeCompare(b.name)] };
const MOST = 300;

async function checkMostUsed() {
  const number = await api.check_most_used(10);
  if (!number) return toast("Everything you use was checked in the last 7 days.");
  toast(`Checking ${many(number, "website")}. That takes about ${Math.max(1, Math.round(number * 12 / 60))} min.`);
  go("check");
}

function showAll(id, shown, all, build, data) {
  return shown.length < all.length && h("p", { class: "more" }, h("button", { class: "btn", "data-focus": "all-" + id, onclick: () => { state.all[id] = true; again(build, data); } }, `Show all ${all.length.toLocaleString()}`));
}

function drawWebsites(data) {
  const { sites, locked, due } = data, used = sites.filter(mine), words = state.search.toLowerCase().trim();
  if (!sites.length && data.cleared) return [head("Everything was cleared"), h("div", { class: "empty" }, h("p", {}, "WebInsights reads your browsers again when you ask for it, or the next time it starts."), h("p", { class: "more" }, h("button", { class: "btn main", onclick: async () => { toast("Reading your browsers…"); await api.read_again(); refresh(true); } }, "Read my browsers")))];
  if (!sites.length) return [head("No websites yet"), h("div", { class: "empty" }, h("p", {}, h("strong", {}, "Your browsers keep nothing about websites"), "Check a website to see what it looks for."), h("p", { class: "more" }, h("button", { class: "btn main", onclick: () => go("check") }, "Check a website")))];
  const high = used.filter((s) => s.level === "high").length, unchecked = sites.filter(FILTERS.unchecked[1]).length, never = !words && state.filter === "never";
  const found = (words ? sites.filter((s) => (s.name + " " + s.site + " " + s.top.join(" ")).toLowerCase().includes(words)) : sites.filter(FILTERS[state.filter][1])).sort(SORTS[never ? "last" : state.sort][1]);
  const shown = state.all.sites ? found : found.slice(0, MOST);
  return [
    head(used.length ? `You use ${many(used.length, "website")}` : "No websites yet",
      !used.length ? "Your browsers only keep things for websites that you never opened yourself." : unchecked === used.length ? "None of them was checked yet, so only what your browsers keep is known." : `${high ? `${many(high, "has", "have")} a high risk` : "None has a high risk"}${unchecked ? `, but ${unchecked} ${unchecked === 1 ? "wasn’t" : "weren’t"} checked yet. Until then, only what your browsers keep is known.` : "."}`,
      data.can_check && due > 0 && h("button", { class: "btn main", "data-focus": "most", onclick: checkMostUsed }, `Check the ${due > 10 ? "10 " : ""}ones you use most`),
      sites.length > 0 && h("button", { class: "btn", "data-focus": "export", onclick: async () => { const path = await api.export(); if (path) toast(`Saved to ${path}`); } }, "Save as spreadsheet")),
    locked.length > 0 && h("div", { class: "note" }, h("p", {}, h("strong", {}, `${listed(locked)} ${locked.length === 1 ? "is" : "are"} open, so ${locked.length === 1 ? "its" : "their"} cookies aren’t in this list yet. `),
      "Browsers keep those to themselves while they run."), h("button", { class: "btn", onclick: () => go("browsers") }, "What to do")),
    h("div", { class: "bar" },
      h("div", { class: "tabs", role: "group", "aria-label": "Show" }, Object.entries(FILTERS).map(([id, [label, test]]) =>
        h("button", { "aria-pressed": String(!words && state.filter === id), "data-focus": "filter-" + id, onclick: () => { state.filter = id; state.search = ""; state.all = {}; again(drawWebsites, data); } }, label, h("span", {}, sites.filter(test).length)))),
      h("div", { class: "find" }, h("input", { type: "search", placeholder: "Search", "aria-label": "Search websites and companies", value: state.search, "data-focus": "search", oninput: (e) => { state.search = e.target.value; draw(data, drawWebsites); } }),
        !never && h("select", { "aria-label": "Sort by", "data-focus": "sort", onchange: (e) => { state.sort = e.target.value; again(drawWebsites, data); } }, Object.entries(SORTS).map(([id, [label]]) => h("option", { value: id, selected: state.sort === id }, label))))),
    never && found.length > 0 && h("p", { class: "soft" }, "You never opened these yourself. They came along with other websites, and left cookies in your browser."),
    never && shown.length ? h("table", {}, h("colgroup", {}, h("col", { width: "38%" }), h("col"), h("col", { width: "14%" })),
      h("thead", {}, h("tr", {}, h("th", {}, "Address"), h("th", {}, "Belongs to"), h("th", { class: "num" }, "Cookies"))),
      h("tbody", {}, shown.map((s) => h("tr", { class: "open" }, h("td", {}, h("div", { class: "app" }, letter(s.name), h("div", {}, h("button", { class: "cover", "data-focus": s.site, onclick: () => go("website", s.site) }, s.name), h("div", { class: "small soft clip" }, s.last ? `Last used ${ago(s.last)}` : "")))),
        h("td", { class: "whole" }, s.owner ? [h("div", {}, s.owner), h("div", { class: "small soft" }, s.purpose)] : h("span", { class: "soft" }, "Not known")), h("td", { class: "num" }, s.cookies || "–")))))
    : shown.length ? h("table", { class: "main-list" }, h("colgroup", {}, h("col"), h("col"), h("col"), h("col"), h("col")),
      h("thead", {}, h("tr", {}, h("th", {}, "Website"), h("th", {}, "Risk"), h("th", {}, "Can follow you"), h("th", { class: "num" }, "Cookies"), h("th", {}, "Looks for"))),
      h("tbody", {}, shown.map((s) => h("tr", { class: "open" },
        h("td", {}, h("div", { class: "app" }, letter(s.name), h("div", {}, h("button", { class: "cover", "data-focus": s.site, onclick: () => go("website", s.site) }, s.name),
          h("div", { class: "small soft clip" }, s.last ? `Last used ${ago(s.last)}` : s.checked_at ? "Not in your browsers" : "")))),
        h("td", {}, riskTag(s.level, s.score, s.checked), h("div", { class: "small soft clip" }, s.checked ? `Checked ${ago(s.checked_at)}` : s.checked_at ? "Couldn’t be checked" : s.local ? "On your own network" : !s.visited ? "Never opened" : "Not checked")),
        h("td", {}, s.companies ? [h("div", {}, many(s.companies, "company", "companies")), h("div", { class: "small soft clip" }, s.top.join(", "))] : h("span", { class: "soft" }, s.checked ? "Nobody seen" : "–")),
        h("td", { class: "num" }, s.cookies || "–"),
        h("td", {}, h("div", { class: "tags" }, s.print && h("span", { class: "tag you" }, "Fingerprint"), s.looks.filter((l) => !s.print || !["Hidden drawing", "Silent sound", "Graphics card", "Installed fonts"].includes(l)).slice(0, 2).map((l) => h("span", { class: "tag you" }, l)),
          s.access.length > 0 && h("span", { class: "tag look" }, "Has access"), !s.checked && !s.access.length && h("span", { class: "soft" }, "–"), s.checked && !s.print && !s.looks.length && !s.access.length && h("span", { class: "soft" }, "Nothing special")))))))
      : h("div", { class: "empty" }, h("p", {}, words ? `No website matches “${state.search}”.` : state.filter === "high" ? "No website with a high risk." : state.filter === "unchecked" ? "Everything was checked." : "Nothing here.")),
    showAll("sites", shown, found, drawWebsites, data),
  ];
}

// ---------------------------------------------------------------- one website

const GROUPS = { computer: "About your computer", access: "What it needs your permission for", follow: "What you do on the page", keep: "In your browser" };

async function check(address, stay = false) {
  const { problem } = await api.check(address);
  if (problem) return toast(problem);
  if (stay) { toast(`Checking ${address}…`); refresh(true); } else go("check");
}

async function openAndWatch(address) {
  const problem = await api.watch(address);
  if (problem) return toast(problem);
  toast("Opening a window of its own…");
  go("check");
}

function drawRisk(d) {
  const { score, level, checked, parts } = d.risk;
  return h("section", { class: "card risk", "aria-label": "Risk" },
    h("div", {}, h("div", { class: "level" }, h("b", {}, score), h("span", { class: "tag " + (checked || level !== "low" ? LEVEL[level][1] : "") }, LEVEL[level][0] + (checked ? " risk" : " so far"))),
      h("p", { class: "small soft" }, checked ? "Out of 100. Below 20 is low, from 50 is high." : d.visit?.refused ? "The browser wouldn’t open it, so the rest isn’t known." : d.visit ? "The website didn’t show the check its real page. Use “Open and watch” to see what it does." : "Only from what your browsers keep. Check the website to see what it looks for.")),
    h("ul", { class: "parts" }, Object.entries(d.parts).map(([id, [label, most]]) => (checked || id !== "machine") && h("li", {},
      h("div", { class: "line" }, h("span", {}, label), h("span", {}, `${parts[id]} of ${most}`)), h("progress", { max: most, value: parts[id], "aria-label": label })))));
}

function drawLooks(d) {
  if (!d.visit) return h("div", { class: "card soft" }, "Not known yet. Check the website to see what it looks up about your computer.");
  if (!d.looks.length) return h("div", { class: "card soft" }, d.risk.checked ? "It didn’t look up anything." : "Not known, because the check didn’t get to see the website.");
  const row = (l) => h("li", {}, h("div", {}, h("strong", {}, l.label), h("p", { class: "small" }, l.text),
    h("p", { class: "small" }, "By ", listed([l.own && "the website itself", ...l.who].filter(Boolean), 5), l.told.length > 0 && `. Sent to ${listed(l.told, 5)}`, ".")),
  l.telling === 2 ? h("span", { class: "tag you" }, "Tells computers apart") : l.group === "access" ? h("span", { class: "tag look" }, "Asks right away") : null);
  return Object.entries(GROUPS).map(([id, title]) => {
    const list = d.looks.filter((l) => l.group === id).sort((a, b) => b.telling - a.telling), usual = list.filter((l) => id === "computer" && !l.telling), rest = list.filter((l) => !usual.includes(l));
    return list.length > 0 && [h("h3", {}, title), h("ul", { class: "rows" }, rest.map(row), usual.length > 0 && h("li", { class: "fold" }, h("details", { "data-id": "usual" },
      h("summary", {}, rest.length ? "And what" : "Only what", " almost every website asks"), h("p", { class: "small" }, usual.map((l) => l.label).join(", ")), h("ul", { class: "rows" }, usual.map(row)))))];
  });
}

const KIND = { ads: "look", stats: "look", login: "you", "": "" };

function drawCookies(d, data) {
  if (!d.cookies.length) return h("div", { class: "card soft" }, d.visit || d.kept.length ? "None found." : "Not known yet.");
  const shown = state.all.cookies ? d.cookies : d.cookies.slice(0, 12), kinds = Object.entries(Object.groupBy(d.cookies, (c) => c.label)).sort(([, a], [, b]) => b.length - a.length).map(([label, list]) => `${label} ${list.length}`);
  return [h("p", { class: "soft" }, kinds.join(", ")), h("table", {},
    h("colgroup", {}, h("col", { width: "34%" }), h("col"), h("col", { width: "19%" })),
    h("thead", {}, h("tr", {}, h("th", {}, "Cookie"), h("th", {}, "What it is for"), h("th", {}, "Stays"))),
    h("tbody", {}, shown.map((c) => h("tr", {},
      h("td", { class: "whole" }, h("div", { class: "mono" }, c.name), h("div", { class: "small soft" }, c.own ? c.domain : `From ${c.domain}`)),
      h("td", { class: "whole" }, h("div", { class: "tags" }, h("span", { class: "tag " + (KIND[c.kind] || "") }, c.label), c.id && ["ads", "stats", ""].includes(c.kind) && h("span", { class: "tag you" }, "Recognises you"), c.kind === "login" && !c.secure && c.sure && h("span", { class: "tag bad" }, "Poorly protected")),
        h("div", { class: "small soft" }, c.company && `${c.company}. `, c.text)),
      h("td", {}, stays(c.days), h("div", { class: "small soft" }, c.where.filter(Boolean).length ? `In ${listed(c.where.filter(Boolean))}` : "Seen in the check")))))),
    showAll("cookies", shown, d.cookies, drawWebsite, data)];
}

function drawOthers(d, data) {
  if (!d.others.length) return h("div", { class: "card soft" }, d.risk.checked ? "Nobody. The website does everything itself." : "None found in your browsers.");
  const following = d.others.filter((o) => o.tracks), rest = d.others.filter((o) => !o.tracks), all = [...following, ...rest], shown = state.all.others ? all : all.slice(0, Math.max(10, Math.min(following.length, 15)));
  return [h("ul", { class: "rows" }, shown.map((o) => h("li", {},
    h("div", {}, h("strong", {}, o.name), o.purpose && `, ${o.purpose.toLowerCase()}`, h("p", { class: "small" }, o.text || (o.tracks ? "It gave your browser a number, with which it can recognise you on other websites." : "WebInsights doesn’t know what this one does.")),
      h("p", { class: "small" }, [o.sites.length && (o.sites.length > 1 || o.sites[0] !== o.name) && listed(o.sites, 4), o.requests > 0 && many(o.requests, "request"), o.cookies > 0 && many(o.cookies, "cookie"), o.told.length > 0 && `gets your ${listed(o.told.map((t) => t.toLowerCase()))}`].filter(Boolean).join(", "))),
    h("div", { class: "tags" }, o.tracks && h("span", { class: "tag look" }, "Can follow you"), o.plain && h("span", { class: "tag bad" }, "Not encrypted"))))), showAll("others", shown, all, drawWebsite, data)];
}

const SAVED = { local: "Notes", database: "Database", files: "Files for offline use" };

function drawKept(d) {
  return h("section", { class: "third" }, h("h2", {}, "In your browsers"), d.kept.length ? d.kept.map((k) => h("div", { class: "card" }, h("strong", {}, k.place),
    h("dl", { class: "facts" }, [
      ["Last used", k.last > 0 && ago(k.last)], ["Cookies", k.cookies_state === "locked" && !k.cookies_at ? "Not known while it is open" : many(k.cookies, "cookie") + (k.cookies_state === "locked" ? `, read ${ago(k.cookies_at)}` : "")],
      ...Object.entries(SAVED).map(([id, label]) => [label, k.storage[id] > 0 && size(k.storage[id])]), ["Background", k.storage.background > 0 && "Has a script that can run by itself"],
      ["Cache", k.cache.files > 0 && `${many(k.cache.files, "file")}, ${size(k.cache.bytes)}`],
      ...k.access.map((a) => [a.allowed ? "May use" : "Blocked", `${FACT[a.what] || a.what}${a.when ? `, since ${new Date(a.when * 1000).toLocaleDateString()}` : ""}`]),
    ].filter(([, v]) => v).map(([k_, v]) => [h("dt", {}, k_), h("dd", {}, v)])))) : h("div", { class: "card soft" }, "Your browsers keep nothing for this website."));
}
const FACT = { location: "your location", camera: "your camera", microphone: "your microphone", screenshare: "your screen", notifications: "notifications", clipboard: "copied text", hardware: "connected devices", idle: "whether you are there", local: "devices on your network" };

function drawVisit(d) {
  const v = d.visit;
  if (!v) return null;
  return h("section", { class: "third" }, h("h2", {}, "About the check"), h("div", { class: "card" }, h("dl", { class: "facts" }, [
    ["When", new Date(v.started * 1000).toLocaleString([], { dateStyle: "medium", timeStyle: "short" })], ["How", v.how.includes("watch") ? (v.how.length > 1 ? "By itself, and while you looked around" : "While you looked around") : "By itself, without clicking anything"],
    ["Took", v.seconds > 0 && many(Math.round(v.seconds), "second")], ["Answered", v.status >= 400 && `With error ${v.status}`], ["Encrypted", v.encrypted === true ? `Yes${v.certificate?.protocol ? `, ${v.certificate.protocol}` : ""}` : v.encrypted === false && "No"],
    ["Certificate", v.certificate?.until && `Valid until ${new Date(v.certificate.until * 1000).toLocaleDateString()}`], ["Came through", v.hops?.length > 0 && listed(v.hops, 5)],
    ["Kept", (d.saved.local || d.saved.database || d.saved.files || d.saved.saved_bytes) && [d.saved.local > 0 && many(d.saved.local, "note"), d.saved.database > 0 && `a database of ${size(d.saved.database)}`, d.saved.files > 0 && `${size(d.saved.files)} for offline use`, d.saved.saved_bytes > 0 && `${size(d.saved.saved_bytes)} of cache`].filter(Boolean).join(", ")],
    ["Before", d.history.length > 1 && d.history.slice(1, 5).map((x) => `${x.score} on ${new Date(x.started * 1000).toLocaleDateString()}`).join(", ")],
  ].filter(([, x]) => x).map(([k, x]) => [h("dt", {}, k), h("dd", {}, x)])),
  h("button", { class: "btn", onclick: async () => { await api.forget_website(d.site); toast("The checks of this website were deleted."); refresh(true); } }, "Delete its checks")));
}

function drawWebsite(d) {
  const back = h("div", { class: "up" }, h("button", { class: "back", onclick: () => go(state.from) }, icon("back"), "Back"));
  if (!d) return [h("div", { class: "head" }, back), h("div", { class: "empty" }, h("p", {}, "Nothing is known about this website any more."))];
  const advice = [...new Set(d.risk.reasons.map((r) => r.advice).filter(Boolean))];
  return [
    h("div", { class: "head" }, back,
      h("div", { class: "title" }, letter(d.name, true), h("div", {}, h("h1", { class: "whole" }, d.name), h("p", {}, [d.owner && !d.name.startsWith(d.owner.toLowerCase()) && `Belongs to ${d.owner}`, d.last > 0 && `last used ${ago(d.last)}`, !d.visited && d.kept.length > 0 && "you never opened this one yourself"].filter(Boolean).join(", ").replace(/^./, (c) => c.toUpperCase())))),
      !d.local && h("div", { class: "actions" }, h("button", { class: "btn main", "data-focus": "check", disabled: d.busy, onclick: () => check(d.site, true) }, d.busy ? "Checking…" : d.visit ? "Check again" : "Check now"),
        h("button", { class: "btn", "data-focus": "watch", onclick: () => openAndWatch(d.site) }, "Open and watch"))),
    drawRisk(d),
    h("div", { class: "columns" },
      h("div", {},
        h("section", {}, h("h2", {}, "Why"), d.risk.reasons.length ? h("ul", { class: "reasons" }, d.risk.reasons.map((r) => h("li", {}, h("span", { class: "points", title: "Points of risk" }, `+${r.points}`), h("div", {}, h("strong", {}, r.title), h("p", {}, r.text)))))
          : h("div", { class: "card soft" }, d.risk.checked ? "Nothing was found that speaks against it." : "Nothing in your browsers speaks against it so far.")),
        h("section", { class: "third" }, h("h2", {}, "What it looks for"), drawLooks(d)),
        h("section", { class: "third" }, h("h2", {}, d.cookies.length ? `Cookies (${d.cookies.length})` : "Cookies"), drawCookies(d, d)),
        h("section", { class: "third" }, h("h2", {}, "Who else is on it"), drawOthers(d, d))),
      h("div", {},
        advice.length > 0 && h("section", { class: "second" }, h("h2", {}, "What you can do"), h("ul", { class: "card advice" }, advice.map((a) => h("li", {}, a)))),
        drawKept(d), drawVisit(d),
        !d.local && h("section", { class: "third" }, h("div", { class: "card" }, h("strong", {}, "Is it honest?"), h("p", { class: "small soft" }, "WebInsights looks at privacy, not at whether a shop delivers or a message is a scam. VirusTotal knows about many dangerous websites."),
          h("button", { class: "btn", onclick: async () => { if (!await api.look_up(d.site)) toast("That didn’t work."); } }, "Check on VirusTotal"), h("p", { class: "small soft" }, "Opens your browser, and sends only the name of the website."))))),
  ];
}

// ---------------------------------------------------------------- Check a website

const JOB = { waiting: "Waiting", running: "Checking", done: "Done", failed: "Didn’t work", stopped: "Stopped" };

function drawCheck(d) {
  const go_ = (watch) => { const field = $("#address"), address = field.value.trim(); if (!address) return field.focus(); (watch ? openAndWatch : check)(address); };
  const active = d.jobs.filter((j) => ["waiting", "running"].includes(j.state)), s = d.session, ended = d.jobs.filter((j) => !active.includes(j));
  const known = new Set(ended.filter((j) => j.state === "done").map((j) => j.site)), before = d.recent.filter((r) => !known.has(r.site));
  if (!d.with) return [head("Check a website"), h("div", { class: "empty" }, h("p", {}, h("strong", {}, "This needs Google Chrome or Microsoft Edge"), "WebInsights opens websites in one of them, separate from your own windows. Neither was found on this computer."))];
  return [
    head("Check a website", `WebInsights opens it in a clean ${d.with} of its own, sees what it does, and closes it again. Nothing is clicked, and your own browsers stay out of it.`),
    h("form", { class: "ask", onsubmit: (e) => { e.preventDefault(); go_(false); } },
      h("input", { id: "address", "data-focus": "address", placeholder: "example.com", "aria-label": "Address of the website", autocomplete: "off", spellcheck: "false", maxlength: 2000 }),
      h("button", { class: "btn main", type: "submit" }, "Check"), h("button", { class: "btn", type: "button", disabled: s?.open, onclick: () => go_(true) }, "Open and watch")),
    h("p", { class: "soft" }, "“Open and watch” gives you a window to look around in. Accept the cookies, search, or sign in, and WebInsights shows what that adds. Downloads don’t work there, and everything in that window is deleted when you close it."),
    s?.problem && h("div", { class: "note bad" }, h("p", {}, s.problem)),
    s?.open && h("section", {}, h("div", { class: "note" }, h("p", {}, h("strong", {}, h("span", { class: "busy" }), "Watching along. "), "Look around in the other window, and close it when you are done."),
      h("button", { class: "btn", "data-focus": "stop-watch", onclick: async () => { toast("Closing the window…"); await api.stop_watching(); refresh(true); } }, "Stop")),
      s.sites.length > 0 && h("table", {}, h("colgroup", {}, h("col", { width: "27%" }), h("col", { width: "17%" }), h("col", { width: "15%" }), h("col", { width: "12%" }), h("col")),
        h("thead", {}, h("tr", {}, h("th", {}, "Website"), h("th", {}, "Risk"), h("th", {}, "Companies"), h("th", { class: "num" }, "Cookies"), h("th", {}, "Looks for"))),
        h("tbody", {}, s.sites.map((x) => h("tr", {}, h("td", { class: "clip" }, h("strong", {}, x.name)), h("td", {}, riskTag(x.level, x.score)), h("td", {}, x.companies), h("td", { class: "num" }, x.cookies), h("td", {}, h("div", { class: "tags" }, x.looks.slice(0, 5).map((l) => h("span", { class: "tag you" }, l)), x.looks.length > 5 && h("span", { class: "tag you" }, `${x.looks.length - 5} more`)))))))),
    active.length > 0 && h("section", {}, h("div", { class: "bar" }, h("h2", {}, `Checking ${many(active.length, "website")}`), h("button", { class: "btn", "data-focus": "stop", onclick: async () => { await api.stop_checks(); refresh(true); } }, "Stop")),
      h("ul", { class: "rows" }, [...active].reverse().map((j) => h("li", {}, h("div", {}, h("strong", {}, j.name), h("p", { class: "small" }, j.state === "waiting" ? "Waiting for its turn" : j.others || j.lookups ? `So far ${many(j.others, "other website")} and ${many(j.lookups, "kind")} of lookups` : "Opening it…")),
        j.state === "running" && h("span", { class: "busy", "aria-label": "Busy" }))))),
    ended.length > 0 && h("section", {}, h("h2", {}, "Just now"), h("ul", { class: "rows" }, ended.map((j) => h("li", {}, h("div", {}, j.state === "done" ? website(j.site, j.name, { class: "link", "data-focus": "job-" + j.id }) : h("strong", {}, j.name), (j.problem || j.checked === false) && h("p", { class: "small" }, j.problem || "It didn’t show the check its real page. Use “Open and watch” to see what it does.")),
      j.state === "done" && j.level ? riskTag(j.level, j.score, j.checked) : h("span", { class: "tag" }, JOB[j.state]))))),
    d.due > 0 && !active.length && h("section", {}, h("div", { class: "card setting" }, h("div", {}, h("strong", {}, "The websites you use most"), h("p", {}, `${many(d.due, "website")} from your browsers ${d.due === 1 ? "wasn’t" : "weren’t"} checked in the last 7 days. Two at a time, about 12 seconds each.`)),
      h("button", { class: "btn", "data-focus": "most", onclick: checkMostUsed }, `Check ${Math.min(10, d.due)}`))),
    before.length > 0 && h("section", {}, h("h2", {}, "Checked before"), h("ul", { class: "rows" }, before.map((r) => h("li", {}, h("div", {}, website(r.site, r.name), h("p", { class: "small" }, ago(r.checked_at))), riskTag(r.level, r.score, r.checked))))),
  ];
}

// ---------------------------------------------------------------- Companies

function drawCompanies(companies) {
  const following = companies.filter((c) => c.tracks), list = state.who === "follow" ? following : companies, most = Math.max(1, ...companies.map((c) => c.sites.length));
  const everywhere = new Set(companies.flatMap((c) => c.sites)).size, shown = state.all.companies ? list : list.slice(0, 60);
  return [
    head(following.length ? `${many(following.length, "company", "companies")} can follow you` : "Nobody was seen following you", everywhere ? `Found on ${many(everywhere, "website")} that you visited or checked. A company that is on many of them can put together where you go.` : "Check some websites, and the companies on them appear here."),
    companies.length > 0 && h("div", { class: "bar" }, h("div", { class: "tabs", role: "group", "aria-label": "Show" }, [["follow", "Can follow you", following], ["all", "All", companies]].map(([id, label, l]) =>
      h("button", { "aria-pressed": String(state.who === id), "data-focus": "who-" + id, onclick: () => { state.who = id; again(drawCompanies, companies); } }, label, h("span", {}, l.length))))),
    shown.length ? h("table", {}, h("colgroup", {}, h("col", { width: "38%" }), h("col", { width: "24%" }), h("col")),
      h("thead", {}, h("tr", {}, h("th", {}, "Company"), h("th", {}, "On your websites"), h("th", {}, "How it recognises you"))),
      h("tbody", {}, shown.map((c) => h("tr", {}, h("td", { class: "whole" }, h("strong", {}, c.name), c.purpose && `, ${c.purpose.toLowerCase()}`, h("div", { class: "small soft" }, c.text || "WebInsights doesn’t know what this one does.")),
        h("td", {}, h("div", {}, many(c.sites.length, "website")), h("progress", { max: most, value: c.sites.length, "aria-label": `${c.name}: ${many(c.sites.length, "website")}` }),
          h("details", { "data-id": "c-" + c.name }, h("summary", { class: "small" }, "Which ones"), h("div", { class: "sites small" }, c.sites.slice(0, 80).map((s, n) => website(s, c.names[n])), c.sites.length > 80 && `and ${c.sites.length - 80} more`))),
        h("td", { class: "whole" }, c.prints.length > 0 && h("div", { class: "tags" }, h("span", { class: "tag you" }, `Fingerprint on ${many(c.prints.length, "website")}`)),
          c.cookies.length > 0 ? h("div", {}, h("span", { class: "small soft" }, `${many(c.cookies.length, "cookie")}: `), h("span", { class: "mono" }, listed(c.cookies.map((name) => short(name)), 3))) : !c.prints.length && h("span", { class: "soft" }, c.tracks ? "No cookie seen" : "–"))))))
      : h("div", { class: "empty" }, h("p", {}, "Nothing here yet.")),
    showAll("companies", shown, list, drawCompanies, companies),
  ];
}

// ---------------------------------------------------------------- Your computer
// These are read here, in this window, the way any website could. They stay in this window.

async function ownFacts() {
  if (ownFacts.known) return ownFacts.known;
  const n = navigator, out = {}, yes = (x) => x ? "Yes" : "No";
  const safe = async (id, read) => { try { out[id] = await Promise.race([read(), new Promise((done) => setTimeout(done, 1500))]); } catch { /* not known */ } };
  await Promise.all([
    safe("browser", () => [...new Set((n.userAgentData?.brands || []).filter((b) => !/Not.A.Brand|Chromium/i.test(b.brand)).map((b) => `${b.brand.replace(" WebView2", "")} ${b.version}`)), "Windows"].join(", ")),
    safe("language", () => n.languages.join(", ")), safe("screen", () => `${screen.width} × ${screen.height}, at ${Math.round(devicePixelRatio * 100)}%`),
    safe("timezone", () => Intl.DateTimeFormat().resolvedOptions().timeZone), safe("touch", () => n.maxTouchPoints ? `Yes, ${many(n.maxTouchPoints, "finger")}` : "No"),
    safe("wish", () => n.doNotTrack === "1" || n.globalPrivacyControl ? "Asks not to be tracked" : "Not set"), safe("connection", () => n.connection && `About ${n.connection.downlink} Mbit/s`),
    safe("version", async () => { const v = await n.userAgentData.getHighEntropyValues(["platformVersion", "fullVersionList", "architecture", "bitness"]); return `Windows ${parseInt(v.platformVersion) >= 13 ? "11" : "10"}, ${v.bitness}-bit, browser ${v.fullVersionList.at(-1).version}`; }),
    safe("processor", () => `${n.hardwareConcurrency} at once`), safe("memory", () => n.deviceMemory && `${n.deviceMemory} GB${n.deviceMemory >= 8 ? " or more" : ""}`), safe("plugins", () => yes(n.pdfViewerEnabled) + (n.pdfViewerEnabled ? ", PDF" : "")),
    safe("disk", async () => `Websites may use ${size((await n.storage.estimate()).quota)}`),
    safe("graphics", () => { const g = document.createElement("canvas").getContext("webgl"); return g.getParameter(g.getExtension("WEBGL_debug_renderer_info").UNMASKED_RENDERER_WEBGL).replace(/^ANGLE \(\w+, /, "").replace(/ \(0x.*| Direct3D.*/, ""); }),
    safe("drawing", async () => { const c = document.createElement("canvas"), x = c.getContext("2d"); c.width = 240; c.height = 40; x.font = "16px Arial"; x.fillText("Cwm fjordbank glyphs vext quiz", 3, 25); return "Number " + await digest(c.toDataURL()); }),
    safe("sound", async () => { const a = new OfflineAudioContext(1, 5000, 44100), o = a.createOscillator(), k = a.createDynamicsCompressor(); o.connect(k); k.connect(a.destination); o.start(0); return "Number " + await digest((await a.startRendering()).getChannelData(0).slice(4000).join()); }),
    safe("fonts", () => { const found = FONTS.filter(hasFont); return `${found.length} of ${FONTS.length} tried, such as ${found.slice(0, 3).join(", ")}`; }),
    safe("voices", () => new Promise((done) => { const say = () => { const v = speechSynthesis.getVoices(); if (v.length) done(`${v.length}, such as ${v[0].name.replace(/ - .*/, "")}`); }; say(); speechSynthesis.onvoiceschanged = say; })),
    safe("devices", async () => { const d = await n.mediaDevices.enumerateDevices(), has = (kind) => new Set(d.filter((x) => x.kind === kind).map((x) => x.groupId)).size; return `Camera: ${yes(has("videoinput")).toLowerCase()}, microphone: ${yes(has("audioinput")).toLowerCase()}, speakers: ${yes(has("audiooutput")).toLowerCase()}`; }),
    safe("battery", async () => { const b = await n.getBattery(); return `${Math.round(b.level * 100)}%, ${b.charging ? "charging" : "not charging"}`; }),
    safe("keyboard", async () => { const m = await n.keyboard.getLayoutMap(); return ["KeyQ", "KeyW", "KeyE", "KeyR", "KeyT", "KeyY"].map((k) => m.get(k)).join("").toUpperCase(); }),
  ]);
  return ownFacts.known = out;
}
const FONTS = ["Arial", "Bahnschrift", "Calibri", "Cambria", "Candara", "Century Gothic", "Comic Sans MS", "Consolas", "Constantia", "Corbel", "Courier New", "Ebrima", "Franklin Gothic Medium", "Futura", "Gabriola", "Garamond", "Georgia", "Gill Sans MT", "Helvetica Neue", "Impact", "Ink Free", "Lucida Console", "MS Gothic", "Open Sans", "Palatino Linotype", "Roboto", "Segoe Print", "Segoe UI", "Sitka", "Tahoma", "Times New Roman", "Trebuchet MS", "Verdana", "Wingdings"];
function hasFont(name) {
  const x = hasFont.x ||= document.createElement("canvas").getContext("2d"), wide = (f) => { x.font = f; return x.measureText("mmmmmmmmmmlli10OQ@").width; };
  return ["monospace", "serif"].some((base) => wide(`40px "${name}", ${base}`) !== wide(`40px ${base}`));
}
async function digest(text) { return [...new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text)))].slice(0, 4).map((b) => b.toString(16).padStart(2, "0")).join(""); }

const loadComputer = async () => ({ ...await api.computer(), own: await ownFacts() });

function drawComputer({ facts, checked, own }) {
  const table = (list) => h("table", {}, h("colgroup", {}, h("col", { width: "42%" }), h("col", { width: "30%" }), h("col")),
    h("thead", {}, h("tr", {}, h("th", {}, "Detail"), h("th", {}, "What websites see"), h("th", {}, "Looked up by"))),
    h("tbody", {}, list.map((f) => h("tr", {}, h("td", { class: "whole" }, h("strong", {}, f.label), h("div", { class: "small soft" }, f.text)), h("td", { class: "whole" }, own[f.id] || h("span", { class: "soft" }, f.group === "access" ? "Only if you allow it" : "Differs per website")),
      h("td", {}, f.sites.length ? h("details", { "data-id": "f-" + f.id }, h("summary", {}, many(f.sites.length, "website")), h("div", { class: "sites small" }, f.sites.slice(0, 60).map((s) => website(s)))) : h("span", { class: "soft" }, checked ? "Nobody" : "Not known yet"))))));
  const groups = [["Tells your computer apart from others", (f) => f.telling === 2, "One of these says little. Together they are often enough to recognise your computer, without a cookie."], ["Adds a little", (f) => f.group === "computer" && f.telling === 1], ["Almost every website asks", (f) => f.group === "computer" && f.telling === 0], ["Needs your permission", (f) => f.group === "access"]];
  return [
    head("What websites can find out", `Any website can look these up without asking you. ${checked ? `Beside each one: who did, of the ${many(checked, "website")} you checked.` : "Check some websites to see who does."}`),
    groups.map(([title, test, text]) => h("section", {}, h("h2", {}, title), text && h("p", { class: "soft" }, text), table(facts.filter(test)))),
    h("p", { class: "small soft" }, "The values are read in this window, which works like Microsoft Edge. They aren’t saved or sent. Other browsers can show slightly different ones."),
  ];
}

// ---------------------------------------------------------------- Browsers

const OTHERS = { allowed: ["Allowed", "look", "Companies can recognise you on different websites with the same cookie. You can turn that off in its settings."], blocked: ["Blocked", "good", ""], private: ["Blocked in private windows only", "look", "In ordinary windows, companies can recognise you on different websites."], apart: ["Kept apart for every website", "good", ""] };
const SWITCH = { chrome: "Settings › Privacy and security › Third-party cookies", edge: "Settings › Privacy, search, and services › Cookies", brave: "Settings › Shields", vivaldi: "Settings › Privacy and Security › Cookies", opera: "Settings › Privacy & Security › Third-party cookies", operagx: "Settings › Privacy & Security › Third-party cookies", firefox: "Settings › Privacy & Security › Enhanced Tracking Protection", chromium: "Settings › Privacy and security › Third-party cookies" };

async function closeAndRead(browser) {
  toast(`Closing ${browser.name} for a moment…`);
  const problem = await api.close_and_read(browser.id);
  toast(problem || `Done. ${browser.name} is back, and its cookies are in the list.`);
  drawn = "";
  refresh(true);
}

function drawBrowsers({ browsers, reading }) {
  return [
    head("Your browsers", "WebInsights reads what they keep for websites, and never changes anything. It doesn’t open the files with your passwords and history, or read what is in a cookie.",
      h("button", { class: "btn", "data-focus": "read", disabled: reading, onclick: async () => { toast("Reading your browsers…"); await api.read_again(); drawn = ""; refresh(true); } }, reading ? "Reading…" : "Read again")),
    browsers.length ? browsers.map((b) => { const locked = b.profiles.filter((p) => p.cookies === "locked"); return h("div", { class: "card" },
      h("div", { class: "browser" }, pictures[b.id] ? h("div", { class: "pic big has", "aria-hidden": "true" }, h("img", { src: pictures[b.id], alt: "" })) : letter(b.name, true),
        h("div", {}, h("h2", {}, b.name), h("div", { class: "small soft" }, [b.version && `Version ${b.version}`, b.open ? "open now" : "closed"].filter(Boolean).join(", "))),
        b.id === "firefox" && h("span", { class: "tag" }, "Can’t be used for checks")),
      !b.profiles.length && h("p", { class: "soft" }, "Nobody has used it yet."),
      b.profiles.map((p) => { const [label, colour, text] = OTHERS[p.settings?.others] || ["Not known", "", ""]; return h("div", { class: "person" }, b.profiles.length > 1 && h("strong", {}, p.name),
        h("div", { class: "numbers" }, [["Websites you opened", p.websites.toLocaleString()], ["Never opened", p.others.toLocaleString()], ["Cookies", p.cookies === "locked" && !p.cookies_at ? "?" : p.cookies_count.toLocaleString()], ["Cache", p.cache === "unknown" ? "?" : size(p.bytes)], ["Saved by websites", size(p.storage)], ["May use something", p.access.toLocaleString()]]
          .map(([name, value]) => h("div", {}, h("b", {}, value), h("span", { class: "small soft" }, name)))),
        h("p", {}, "Cookies of other companies: ", h("span", { class: "tag " + colour }, label), text && h("span", { class: "small soft" }, ` ${text}`), text && SWITCH[b.id] && h("span", { class: "small soft" }, ` Look under ${SWITCH[b.id]}.`))); }),
      locked.length > 0 && h("div", { class: "note" }, h("p", {}, h("strong", {}, `${b.name} is open, and keeps its cookies to itself. `), locked.every((p) => p.cookies_at) ? `The list shows those of ${ago(Math.min(...locked.map((p) => p.cookies_at)))}, and is renewed when you close it. ` : "They are read as soon as you close it. ", `${b.id === "edge" ? "Edge often stays open in the background, also without a window. " : ""}`,
        b.can_close && `WebInsights can also close it for a few seconds. Your windows and tabs come back${b.profiles.length > 1 && b.id !== "edge" ? ", with one empty tab added" : ""}. Private windows, text you didn’t send yet, and running downloads don’t.`),
        b.can_close && sure(`Close it and read`, "Yes, close it now", () => closeAndRead(b)))); })
      : h("div", { class: "empty" }, h("p", {}, "No browser was found on this computer.")),
  ];
}

// ---------------------------------------------------------------- Settings

function drawSettings(s) {
  const row = (title, text, control) => h("div", { class: "setting" }, h("div", {}, h("strong", {}, title), h("p", {}, text)), control);
  return [
    head("Settings"),
    h("div", { class: "card" },
      s.checkers.length > 0 && row("Browser for checks", "Opened with an empty profile of its own, which is deleted afterwards.", h("select", { "aria-label": "Browser for checks", "data-focus": "with", onchange: (e) => api.set_checks_with(e.target.value) },
        s.checkers.map((c) => h("option", { value: c.id, selected: s.checks_with === c.id }, c.name)))),
      row("Keep checks for", "What websites did when you checked them. Never the values of cookies, or what you typed.", h("select", { "aria-label": "Keep checks for", "data-focus": "k", onchange: (e) => api.set_keep_days(Number(e.target.value)) },
        [[7, "7 days"], [30, "30 days"], [90, "90 days"], [365, "1 year"]].map(([v, l]) => h("option", { value: v, selected: s.keep_days === v }, l)))),
      row("Clear everything", "Deletes all checks, and what was read from your browsers. Those are read again at the next start. The browsers themselves are never changed.", sure("Clear everything", "Yes, clear it", async () => { await api.clear_history(); toast("Everything was cleared."); refresh(true); }))),
    h("p", { class: "small soft" }, `WebInsights ${s.version}. What it knows is kept in ${s.folder}.`),
    h("section", {}, h("h2", {}, "How the risk is counted"), h("div", { class: "card" }, h("p", {}, "Every website starts at 0, and its page shows each point it gets and why. It counts who can follow you (up to 40), how well your computer can be recognised (25), how well you are protected (40), what you let it use (15) and what it keeps (10). Below 20 is low, from 50 is high."),
      h("p", {}, "It says nothing about whether a website is honest. A scam can have a low risk here."))),
  ];
}

const LOAD = { websites: () => api.websites(), website: async () => { const d = await api.website(state.key); return d && { ...d, busy: state.status.busy.includes(d.site) }; }, check: () => api.checks(), companies: () => api.companies(), computer: loadComputer,
  browsers: async () => { if (!Object.keys(pictures).length) Object.assign(pictures, await api.icons()); return api.browsers(); }, settings: () => api.settings() };
const DRAW = { websites: drawWebsites, website: drawWebsite, check: drawCheck, companies: drawCompanies, computer: drawComputer, browsers: drawBrowsers, settings: drawSettings };

// ---------------------------------------------------------------- start

async function loop() {
  try { await refresh(); } catch (error) { console.error(error); }
  const s = state.status;
  setTimeout(loop, document.hidden ? 8000 : s.checking || s.watching || s.reading || !s.ready ? 1000 : 2500);
}
window.addEventListener("pywebviewready", () => { drawNav(); loop(); }, { once: true });
document.addEventListener("keydown", (event) => { if (event.key === "Escape" && state.key) go(state.from); });
