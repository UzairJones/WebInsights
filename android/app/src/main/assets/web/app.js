"use strict";
// Names shown here come from websites. They only ever become text, never HTML.
// Written for Chromium 74 and newer, the web view of phones from 2019: without ?. and ?? and what came after them.

const $ = (selector, root) => (root || document).querySelector(selector);

// Asks the engine something. The answer comes back by its number.
const waiting = new Map();
let asked = 0;
const api = new Proxy({}, { get: (_, name) => (...given) => new Promise((done, failed) => { asked++; waiting.set(asked, [done, failed]); app.ask(asked, name, JSON.stringify(given)); }) });

function answer(number, text, problem) {
  const [done, failed] = waiting.get(number) || [];
  waiting.delete(number);
  if (problem) { if (failed) failed(new Error("The engine couldn’t answer")); } else if (done) done(JSON.parse(text));
}

function h(tag, props, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props || {})) {
    if (value === undefined || value === null || value === false) continue;
    if (key === "class") node.className = value;
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (key === "value" && tag !== "progress") node.value = value;
    else node.setAttribute(key, value === true ? "" : value);
  }
  node.append(...kept(children));
  return node;
}
const kept = (children) => children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false);
function fill(node, ...children) { node.textContent = ""; node.append(...kept(children)); }

function picture(name, kind = "icon", prefix = "i-") {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg"), use = document.createElementNS("http://www.w3.org/2000/svg", "use");
  if (kind) svg.setAttribute("class", kind);
  svg.setAttribute("aria-hidden", "true");
  use.setAttribute("href", "#" + prefix + name);
  svg.append(use);
  return svg;
}

// ---------------------------------------------------------------- words and numbers

const many = (n, one, more = one + "s") => `${n.toLocaleString()} ${n === 1 ? one : more}`;
const short = (name, most = 22) => name.length > most ? name.slice(0, most - 1) + "…" : name;
const listed = (names, most = 3) => names.length > most + 1 ? `${names.slice(0, most).join(", ")} and ${names.length - most} more` : names.length > 1 ? `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}` : names[0] || "";

function size(bytes) {
  if (!bytes) return "0 B";
  const units = ["B", "KB", "MB", "GB", "TB"], step = Math.min(units.length - 1, Math.floor(Math.log(bytes) / Math.log(1024))), value = bytes / Math.pow(1024, step);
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
  if (days === null || days === undefined) return "until the browser closes";
  if (days * 1440 < 60) return many(Math.max(1, Math.round(days * 1440)), "minute");
  if (days < 1) return many(Math.round(days * 24), "hour");
  if (days < 60) return many(Math.round(days), "day");
  return days < 700 ? many(Math.round(days / 30.44), "month") : many(Math.round(days / 365), "year");
}

const LEVEL = { low: ["Low", "good"], medium: ["Medium", "look"], high: ["High", "bad"] };
const colour = (level, checked) => "tag " + (checked || level !== "low" ? LEVEL[level][1] : "");
const riskTag = (level, score, checked = true) => h("span", { class: colour(level, checked) }, checked ? `${LEVEL[level][0]}, ${score}` : "Not seen");

function toast(text) {
  const box = $("#toast");
  box.textContent = text;
  box.classList.add("on");
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => box.classList.remove("on"), 4500);
}

const letter = (name, big) => h("div", { class: "pic" + (big ? " big" : ""), "aria-hidden": "true" }, (name.match(/[\p{L}\p{N}]/u) || ["?"])[0].toUpperCase());

// A button that does something that can't be undone asks once more, in the button itself
function sure(label, again, action) {
  return h("button", { class: "btn", "data-focus": label, onclick: async (e) => {
    const button = e.currentTarget, calm = () => { delete button.dataset.sure; button.textContent = label; state.asking = false; };
    if (button.dataset.sure) { calm(); await action(); return; }
    button.dataset.sure = "1"; button.textContent = again; state.asking = true;
    setTimeout(() => { if (button.dataset.sure) calm(); }, 8000);
  } }, label);
}

// ---------------------------------------------------------------- moving between views

const VIEWS = [["check", "Check"], ["websites", "Websites"], ["companies", "Companies"], ["phone", "Your phone"], ["settings", "Settings"]];
const state = { view: "check", key: null, from: "check", filter: "all", sort: "risk", search: "", who: "follow", all: {}, status: {}, asking: false, job: 0, watching: false, watched: false, tops: {} };
let drawn = "";      // what the page was last drawn from, so an unchanged one is left alone
let loaded = null;   // which version of which page was asked for last
let turn = 0;
let about = {};

function go(view, key = null, back = false) {
  const main = $("#main");
  if (!state.key) state.tops[state.view] = main.scrollTop;
  if (key && !state.key) state.from = state.view;
  Object.assign(state, { view: key ? "website" : view, key, asking: false, all: back ? state.all : {} });
  drawn = "";
  loaded = null;
  turn++;
  fill(main, h("p", {}, "Loading…"));
  main.scrollTop = 0;
  drawNav();
  app.inside(Boolean(key) || view !== "check");
  const top = back ? state.tops[view] : 0;
  return refresh().then(() => { if (top) main.scrollTop = top; main.focus({ preventScroll: true }); });
}
function back() { go(state.key ? state.from : "check", null, true); }

function drawNav() {
  const here = state.key ? state.from : state.view;
  fill($("#nav"), VIEWS.map(([id, label]) => h("button", { "aria-current": here === id ? "page" : null, onclick: () => go(id) }, picture(id), h("span", {}, label))));
  fit();
}
// With the large letters of the phone's settings, the names at the bottom become as large as there is room for
function fit() {
  const names = [...$("#nav").querySelectorAll("span")], probe = h("div", {}, "x");
  probe.style.cssText = "position: absolute; visibility: hidden; font-size: 100px; line-height: 1";
  document.body.append(probe);
  document.documentElement.classList.toggle("large", probe.offsetHeight > 135);
  probe.remove();
  names.forEach((name) => { name.style.fontSize = ""; });
  for (let size = 12; size > 4 && names.some((name) => name.scrollWidth > name.clientWidth); size -= 0.5) names.forEach((name) => { name.style.fontSize = size + "px"; });
}
addEventListener("resize", fit);

function draw(data, build) {
  const now = JSON.stringify(data) + JSON.stringify([state.filter, state.sort, state.search, state.who, state.all]);
  if (now === drawn || state.asking) return;
  drawn = now;
  const main = $("#main"), here = document.activeElement, focused = here && here.dataset ? here.dataset.focus : "", top = main.scrollTop;
  const open = [...main.querySelectorAll("details[open]")].map((d) => d.dataset.id), typed = $("#address") ? $("#address").value : "", cursor = focused ? here.selectionStart : 0;
  const aside = $(".tabs") ? $(".tabs").scrollLeft : 0;
  const [header, ...rest] = kept([build(data)]);
  fill(main, header, h("div", { class: "page" }, rest));
  main.querySelectorAll("details").forEach((d) => { d.open = open.includes(d.dataset.id); });
  if (typed && $("#address")) $("#address").value = typed;
  if ($(".tabs")) $(".tabs").scrollLeft = aside;
  main.scrollTop = top;
  if (focused) {
    const again = [...main.querySelectorAll("[data-focus]")].find((n) => n.dataset.focus === focused);
    if (again) again.focus({ preventScroll: true });
    if (again && again.setSelectionRange && again.value) again.setSelectionRange(cursor, cursor);
  }
}

// Asks for a page again when something changed, or while something is going on that it shows
async function refresh(force) {
  const mine = turn;
  state.status = await api.status();
  const s = state.status, wanted = `${mine} ${s.version} ${s.finished} ${s.busy}`;
  if (await ended(s) || mine !== turn) return;
  const live = state.view === "check" && (s.checking || s.watching);
  if (!force && !live && loaded === wanted) return;
  const data = await LOAD[state.view]();
  if (mine !== turn) return;
  loaded = wanted;
  draw(data, DRAW[state.view]);
}

// Shows what came out of a check or a visit as soon as it is over
async function ended(s) {
  if (state.job && !s.checking) {
    const job = (await api.checks()).jobs.find((j) => j.id === state.job);
    state.job = 0;
    if (job && job.state === "done") { go("website", job.site); return true; }
    if (job && job.state === "failed") toast(job.problem);
  }
  if (state.watching && !s.watching) {
    const { session } = await api.checks();
    Object.assign(state, { watching: false, watched: true });
    if (session && session.problem) toast(session.problem);
    if (session && session.sites.length === 1) { go("website", session.sites[0].site); return true; }
    if (state.view !== "check") { go("check"); return true; }
  }
  return false;
}

const head = (title, text, ...actions) => h("div", { class: "head" }, h("h1", {}, title), text && h("p", {}, text), actions);
const again = (build, data) => { drawn = ""; draw(data, build); };
const website = (site, name) => h("button", { class: "link", onclick: () => go("website", site) }, name || site);
const line = (site, name, text, tag) => h("li", {}, h("button", { "data-focus": "site-" + site, onclick: () => go("website", site) }, letter(name), h("div", { class: "what" }, h("strong", {}, name), h("span", { class: "clip small soft" }, text)), tag));

function showAll(id, shown, all, build, data) {
  return shown.length < all.length && h("p", { class: "more" }, h("button", { class: "btn", "data-focus": "all-" + id, onclick: () => { state.all[id] = true; again(build, data); } }, `Show all ${all.length.toLocaleString()}`));
}

// ---------------------------------------------------------------- Check

async function check(address) {
  const { problem, id } = await api.check(address);
  if (problem) return toast(problem);
  state.job = id;
  refresh(true);
}

async function openAndWatch(address) {
  const problem = await api.watch(address);
  if (problem) return toast(problem);
  Object.assign(state, { watching: true, watched: false });
  refresh(true);
}

async function shared() {
  const address = await api.shared();
  if (!address) return;
  await go("check");
  $("#address").value = address;
  check(address);
}

function drawCheck(d) {
  const begin = (way) => { const field = $("#address"), address = field.value.trim(); if (!address) return field.focus(); field.blur(); way(address); };
  const s = d.session, failed = d.jobs.filter((j) => j.state === "failed").slice(0, 1).filter((j) => Date.now() / 1000 - j.ended < 600), busy = state.status.checking || state.status.watching;
  const looked = state.watched && s && !s.open ? s.sites : [];
  return [
    h("div", { class: "head" }, h("div", { class: "brand" }, picture("mark", null, ""), "WebInsights"), h("h1", {}, "What does a website want from you?"), h("p", {}, "WebInsights opens it in a clean browser of its own, sees what it does, and deletes everything again.")),
    h("form", { class: "ask", novalidate: true, onsubmit: (e) => { e.preventDefault(); begin(check); } },
      h("input", { id: "address", "data-focus": "address", type: "url", inputmode: "url", placeholder: "example.com", "aria-label": "Address of the website", autocomplete: "off", autocapitalize: "none", spellcheck: "false", maxlength: 2000, enterkeyhint: "go",
        onfocus: () => document.body.classList.add("typing"), onblur: () => document.body.classList.remove("typing") }),
      h("div", { class: "pair" }, h("button", { class: "btn main", type: "submit", disabled: busy }, "Check"), h("button", { class: "btn", type: "button", disabled: busy, onclick: () => begin(openAndWatch) }, "Open and watch"))),
    h("p", { class: "small soft" }, "“Check” touches nothing. With “Open and watch” you look around yourself: accept the cookies, search or sign in, and see what that adds."),
    failed.map((j) => h("section", {}, h("div", { class: "note bad" }, h("strong", {}, `${j.name} could not be checked`), j.problem))),
    looked.length > 0 && h("section", {}, h("h2", {}, "You just visited"), h("ul", { class: "list" }, looked.map((x) => line(x.site, x.name, `${many(x.companies, "company", "companies")} can follow you`, riskTag(x.level, x.score))))),
    d.recent.length > 0 ? h("section", {}, h("h2", {}, "Checked before"), h("ul", { class: "list" }, d.recent.slice(0, 8).map((r) => line(r.site, r.name, ago(r.checked_at), riskTag(r.level, r.score, r.checked)))),
      d.recent.length > 8 && h("p", { class: "more" }, h("button", { class: "btn", onclick: () => go("websites") }, "All websites")))
      : h("section", {}, h("div", { class: "card" }, h("strong", {}, "From your own browser"), h("p", { class: "soft" }, "Tap Share in Chrome, Huawei Browser or any other browser, and choose WebInsights. The page you were on is checked right away."))),
  ];
}

// ---------------------------------------------------------------- Websites

const FILTERS = { all: ["All", () => true], high: ["High", (s) => s.level === "high"], medium: ["Medium", (s) => s.level === "medium"], low: ["Low", (s) => s.level === "low"] };
const SORTS = { risk: ["Highest risk", (a, b) => b.score - a.score || b.checked_at - a.checked_at], last: ["Last checked", (a, b) => b.checked_at - a.checked_at], cookies: ["Most cookies", (a, b) => b.cookies - a.cookies], name: ["Name", (a, b) => a.name.localeCompare(b.name)] };

function drawWebsites(data) {
  const { sites } = data, words = state.search.toLowerCase().trim(), high = sites.filter((s) => s.level === "high").length;
  if (!sites.length) return [head("No websites yet"), h("div", { class: "empty" }, h("strong", {}, "Nothing was checked yet"), h("p", {}, "The websites you check are listed here, with the risk of each."), h("button", { class: "btn main", onclick: () => go("check") }, "Check a website"))];
  const found = (words ? sites.filter((s) => (s.name + " " + s.site + " " + s.top.join(" ")).toLowerCase().includes(words)) : sites.filter(FILTERS[state.filter][1])).sort(SORTS[state.sort][1]);
  const shown = state.all.sites ? found : found.slice(0, 100);
  return [
    head(many(sites.length, "website"), high ? `${many(high, "has", "have")} a high risk.` : "None has a high risk."),
    h("div", { class: "find" }, h("input", { type: "search", placeholder: "Search", "aria-label": "Search websites and companies", value: state.search, "data-focus": "search", enterkeyhint: "search", oninput: (e) => { state.search = e.target.value; draw(data, drawWebsites); } }),
      h("select", { "aria-label": "Sort by", "data-focus": "sort", onchange: (e) => { state.sort = e.target.value; again(drawWebsites, data); } }, Object.entries(SORTS).map(([id, [label]]) => h("option", { value: id, selected: state.sort === id }, label)))),
    h("div", { class: "tabs", role: "group", "aria-label": "Show" }, Object.entries(FILTERS).map(([id, [label, test]]) =>
      h("button", { "aria-pressed": String(!words && state.filter === id), "data-focus": "filter-" + id, onclick: () => { state.filter = id; state.search = ""; again(drawWebsites, data); } }, label, h("span", {}, sites.filter(test).length)))),
    shown.length ? h("ul", { class: "list" }, shown.map((s) => line(s.site, s.name, s.checked ? [s.companies ? many(s.companies, "company", "companies") : "nobody follows you", s.cookies > 0 && many(s.cookies, "cookie"), s.print && "fingerprint"].filter(Boolean).join(", ") : "It didn’t show the check its page", riskTag(s.level, s.score, s.checked))))
      : h("div", { class: "empty" }, words ? `No website matches “${state.search}”.` : `No website with a ${state.filter} risk.`),
    showAll("sites", shown, found, drawWebsites, data),
  ];
}

// ---------------------------------------------------------------- one website

const GROUPS = { computer: "About your phone", access: "What it needs your permission for", follow: "What you do on the page", keep: "In your browser" };

function drawRisk(d) {
  const { score, level, checked, parts } = d.risk;
  return h("section", { class: "card", "aria-label": "Risk" },
    h("div", { class: "level" }, h("b", {}, score), h("span", { class: colour(level, checked) }, LEVEL[level][0] + (checked ? " risk" : " so far"))),
    h("p", { class: "small soft" }, checked ? "Out of 100. Below 20 is low, from 50 is high." : d.visit && d.visit.refused ? "The browser wouldn’t open it, so the rest isn’t known." : "The website didn’t show the check its real page. Use “Open and watch” to see what it does."),
    h("ul", { class: "parts" }, Object.entries(d.parts).filter(([id]) => checked || id !== "machine").map(([id, [label, most]]) => h("li", {},
      h("div", { class: "line" }, h("span", {}, label), h("span", {}, `${parts[id]} of ${most}`)), h("progress", { max: most, value: parts[id], "aria-label": label })))));
}

function drawLooks(d) {
  if (!d.looks.length) return h("div", { class: "card soft" }, d.risk.checked ? "It didn’t look up anything." : "Not known, because the check didn’t get to see the website.");
  const row = (l) => h("li", {}, h("strong", {}, l.label), h("p", {}, l.text), h("p", { class: "small" }, "By ", listed([l.own && "the website itself", ...l.who].filter(Boolean), 5), l.told.length > 0 && `. Sent to ${listed(l.told, 5)}`, "."),
    l.telling === 2 ? h("span", { class: "tag you" }, "Tells phones apart") : l.group === "access" ? h("span", { class: "tag look" }, "Asks right away") : null);
  return Object.entries(GROUPS).map(([id, title]) => {
    const list = d.looks.filter((l) => l.group === id).sort((a, b) => b.telling - a.telling), usual = list.filter((l) => id === "computer" && !l.telling), rest = list.filter((l) => !usual.includes(l));
    return list.length > 0 && [h("h3", {}, title), h("ul", { class: "rows" }, rest.map(row), usual.length > 0 && h("li", {}, h("details", { "data-id": "usual" },
      h("summary", {}, rest.length ? "And what" : "Only what", " almost every website asks"), h("p", { class: "small" }, usual.map((l) => l.label).join(", ")), h("ul", { class: "rows" }, usual.map(row)))))];
  });
}

const KIND = { ads: "look", stats: "look", login: "you" };

function drawCookies(d) {
  if (!d.cookies.length) return h("div", { class: "card soft" }, "None found.");
  const shown = state.all.cookies ? d.cookies : d.cookies.slice(0, 8), kinds = new Map();
  d.cookies.forEach((c) => kinds.set(c.label, (kinds.get(c.label) || 0) + 1));
  return [h("p", { class: "soft" }, [...kinds].sort(([, a], [, b]) => b - a).map(([label, n]) => `${label} ${n}`).join(", ")),
    h("ul", { class: "rows" }, shown.map((c) => h("li", {}, h("div", { class: "mono" }, c.name), h("p", { class: "small" }, [c.own ? c.domain : `from ${c.domain}`, `stays ${stays(c.days)}`].join(", ")),
      h("span", { class: "tag " + (KIND[c.kind] || "") }, c.label), c.id && ["ads", "stats", ""].includes(c.kind) && h("span", { class: "tag you" }, "Recognises you"), h("p", { class: "small" }, c.company && `${c.company}. `, c.text)))),
    showAll("cookies", shown, d.cookies, drawWebsite, d)];
}

function drawOthers(d) {
  if (!d.others.length) return h("div", { class: "card soft" }, d.risk.checked ? "Nobody. The website does everything itself." : "Not known.");
  const following = d.others.filter((o) => o.tracks), all = [...following, ...d.others.filter((o) => !o.tracks)], shown = state.all.others ? all : all.slice(0, Math.max(6, Math.min(following.length, 10)));
  return [h("ul", { class: "rows" }, shown.map((o) => h("li", {}, h("strong", {}, o.name), o.purpose && `, ${o.purpose.toLowerCase()}`, h("p", {}, o.text || (o.tracks ? "It gave your browser a number, with which it can recognise you on other websites." : "WebInsights doesn’t know what this one does.")),
    h("p", { class: "small" }, [o.sites.length && (o.sites.length > 1 || o.sites[0] !== o.name) && listed(o.sites, 4), o.requests > 0 && many(o.requests, "request"), o.cookies > 0 && many(o.cookies, "cookie"), o.told.length > 0 && `gets your ${listed(o.told.map((t) => t.toLowerCase()))}`].filter(Boolean).join(", ")),
    o.tracks && h("span", { class: "tag look" }, "Can follow you"), o.plain && h("span", { class: "tag bad" }, "Not encrypted")))), showAll("others", shown, all, drawWebsite, d)];
}

function drawVisit(d) {
  const v = d.visit, day = (seconds) => new Date(seconds * 1000).toLocaleDateString(), saved = d.saved;
  if (!v) return null;
  return h("section", {}, h("h2", {}, "About the check"), h("div", { class: "card" }, h("dl", {}, [
    ["When", new Date(v.started * 1000).toLocaleString()], ["How", v.how.includes("watch") ? (v.how.length > 1 ? "By itself, and while you looked around" : "While you looked around") : "By itself, without touching anything"],
    ["Took", v.seconds > 0 && many(Math.round(v.seconds), "second")], ["Answered", v.status >= 400 && `With error ${v.status}`], ["Encrypted", v.encrypted === true ? `Yes${v.certificate && v.certificate.protocol ? `, ${v.certificate.protocol}` : ""}` : v.encrypted === false && "No"],
    ["Certificate", v.certificate && v.certificate.until > 0 && `Valid until ${day(v.certificate.until)}`], ["Came through", v.hops && v.hops.length > 0 && listed(v.hops, 5)],
    ["Kept", [saved.local > 0 && many(saved.local, "note"), saved.database > 0 && `a database of ${size(saved.database)}`, saved.files > 0 && `${size(saved.files)} for offline use`, saved.saved_bytes > 0 && `${size(saved.saved_bytes)} of cache`].filter(Boolean).join(", ")],
    ["Before", d.history.length > 1 && d.history.slice(1, 5).map((x) => `${x.score} on ${day(x.started)}`).join(", ")],
  ].filter(([, x]) => x).map(([k, x]) => [h("dt", {}, k), h("dd", {}, x)])), sure("Delete its checks", "Yes, delete them", async () => { await api.forget_website(d.site); toast("The checks of this website were deleted."); back(); })));
}

function drawWebsite(d) {
  const up = h("button", { class: "back", onclick: back }, picture("back"), "Back");
  if (!d) return [h("div", { class: "head" }, up), h("div", { class: "empty" }, "Nothing is known about this website any more.")];
  const advice = [...new Set(d.risk.reasons.map((r) => r.advice).filter(Boolean))];
  return [
    h("div", { class: "head" }, up, h("div", { class: "title" }, letter(d.name, true), h("div", {}, h("h1", {}, d.name), d.owner && !d.name.startsWith(d.owner.toLowerCase()) && h("p", {}, `Belongs to ${d.owner}`))),
      !d.local && h("div", { class: "pair" }, h("button", { class: "btn main", "data-focus": "check", disabled: d.busy, onclick: () => check(d.visit && d.visit.host ? d.visit.host : d.site) }, d.busy ? "Checking…" : "Check again"), h("button", { class: "btn", "data-focus": "watch", onclick: () => openAndWatch(d.visit && d.visit.host ? d.visit.host : d.site) }, "Open and watch"))),
    drawRisk(d),
    h("section", {}, h("h2", {}, "Why"), d.risk.reasons.length ? h("ul", { class: "reasons" }, d.risk.reasons.map((r) => h("li", {}, h("span", { class: "points" }, `+${r.points}`), h("div", {}, h("strong", {}, r.title), h("p", {}, r.text)))))
      : h("div", { class: "card soft" }, d.risk.checked ? "Nothing was found that speaks against it." : "Not known.")),
    advice.length > 0 && h("section", {}, h("h2", {}, "What you can do"), h("ul", { class: "card advice" }, advice.map((a) => h("li", {}, a)))),
    h("section", {}, h("h2", {}, "What it looks for"), drawLooks(d)),
    h("section", {}, h("h2", {}, d.others.length ? `Who else is on it (${d.others.length})` : "Who else is on it"), drawOthers(d)),
    h("section", {}, h("h2", {}, d.cookies.length ? `Cookies (${d.cookies.length})` : "Cookies"), drawCookies(d)),
    drawVisit(d),
    !d.local && h("section", {}, h("h2", {}, "Is it honest?"), h("div", { class: "card" }, h("p", {}, "WebInsights looks at privacy, not at whether a shop delivers or a message is a scam. VirusTotal knows about many dangerous websites."),
      h("button", { class: "btn", onclick: async () => { if (!await api.look_up(d.site)) toast("There is no browser to open it with."); } }, "Check on VirusTotal"), h("p", { class: "small soft" }, "Opens your browser, and sends only the name of the website."))),
  ];
}

// ---------------------------------------------------------------- Companies

function drawCompanies(companies) {
  const following = companies.filter((c) => c.tracks), list = state.who === "follow" ? following : companies, most = Math.max(1, ...companies.map((c) => c.sites.length));
  const everywhere = new Set(companies.map((c) => c.sites).flat()).size, shown = state.all.companies ? list : list.slice(0, 40);
  return [
    head(following.length ? `${many(following.length, "company", "companies")} can follow you` : "Nobody was seen following you", everywhere ? `Found on ${many(everywhere, "website")} that you checked. A company that is on many of them can put together where you go.` : "Check some websites, and the companies on them appear here."),
    companies.length > 0 && h("div", { class: "tabs", role: "group", "aria-label": "Show" }, [["follow", "Can follow you", following], ["all", "All", companies]].map(([id, label, l]) =>
      h("button", { "aria-pressed": String(state.who === id), "data-focus": "who-" + id, onclick: () => { state.who = id; again(drawCompanies, companies); } }, label, h("span", {}, l.length)))),
    shown.length ? h("ul", { class: "rows" }, shown.map((c) => h("li", {}, h("div", { class: "line" }, h("strong", {}, c.name), h("span", { class: "small soft" }, many(c.sites.length, "website"))),
      h("progress", { max: most, value: c.sites.length, "aria-label": `${c.name}: ${many(c.sites.length, "website")}` }), h("p", {}, c.purpose && `${c.purpose}. `, c.text || "WebInsights doesn’t know what this one does."),
      c.prints.length > 0 && h("span", { class: "tag you" }, `Fingerprint on ${many(c.prints.length, "website")}`), c.cookies.length > 0 && h("p", { class: "small" }, `${many(c.cookies.length, "cookie")}: `, h("span", { class: "mono" }, listed(c.cookies.map((name) => short(name)), 3))),
      h("details", { "data-id": "c-" + c.name }, h("summary", {}, "On which websites"), c.sites.slice(0, 80).map((s, n) => website(s, c.names[n])), c.sites.length > 80 && `and ${c.sites.length - 80} more`))))
      : h("div", { class: "empty" }, "Nothing here yet."),
    showAll("companies", shown, list, drawCompanies, companies),
  ];
}

// ---------------------------------------------------------------- Your phone
// These are read here, in this window, the way any website could. They stay in this window.

async function ownFacts() {
  if (ownFacts.known) return ownFacts.known;
  const n = navigator, out = {}, yes = (x) => x ? "Yes" : "No";
  const safe = async (id, read) => { try { out[id] = await Promise.race([read(), new Promise((done) => setTimeout(done, 1500))]); } catch (e) { /* not known */ } };
  await Promise.all([
    safe("browser", () => `Chrome ${about.view.split(".")[0]}, Android ${about.android}`), safe("version", () => `${about.view}, ${about.model}`),
    safe("language", () => n.languages.join(", ")), safe("screen", () => `${screen.width} × ${screen.height}, at ${Math.round(devicePixelRatio * 100)}%`),
    safe("timezone", () => Intl.DateTimeFormat().resolvedOptions().timeZone), safe("touch", () => n.maxTouchPoints ? `Yes, ${many(n.maxTouchPoints, "finger")}` : "No"),
    safe("wish", () => n.doNotTrack === "1" || n.globalPrivacyControl ? "Asks not to be tracked" : "Not set"), safe("connection", () => n.connection && `About ${n.connection.downlink} Mbit/s`),
    safe("processor", () => `${n.hardwareConcurrency} at once`), safe("memory", () => n.deviceMemory && `${n.deviceMemory} GB${n.deviceMemory >= 8 ? " or more" : ""}`), safe("plugins", () => yes(n.pdfViewerEnabled || n.plugins.length)),
    safe("disk", async () => `Websites may use ${size((await n.storage.estimate()).quota)}`),
    safe("graphics", () => { const g = document.createElement("canvas").getContext("webgl"); return g.getParameter(g.getExtension("WEBGL_debug_renderer_info").UNMASKED_RENDERER_WEBGL); }),
    safe("drawing", async () => { const c = document.createElement("canvas"), x = c.getContext("2d"); c.width = 240; c.height = 40; x.font = "16px sans-serif"; x.fillText("Cwm fjordbank glyphs vext quiz", 3, 25); return "Number " + await digest(c.toDataURL()); }),
    safe("sound", async () => { const a = new OfflineAudioContext(1, 5000, 44100), o = a.createOscillator(), k = a.createDynamicsCompressor(); o.connect(k); k.connect(a.destination); o.start(0); return "Number " + await digest((await a.startRendering()).getChannelData(0).slice(4000).join()); }),
    safe("fonts", () => { const found = FONTS.filter(hasFont); return `${found.length} of ${FONTS.length} tried${found.length ? `, such as ${found.slice(0, 2).join(" and ")}` : ""}`; }),
    safe("devices", async () => { const d = await n.mediaDevices.enumerateDevices(), number = (kind) => d.filter((x) => x.kind === kind).length; return `${many(number("videoinput"), "camera")}, ${many(number("audioinput"), "microphone")}`; }),
    safe("battery", async () => { const b = await n.getBattery(); return `${Math.round(b.level * 100)}%, ${b.charging ? "charging" : "not charging"}`; }),
  ]);
  return ownFacts.known = out;
}
const FONTS = ["Roboto", "Roboto Condensed", "Noto Serif", "Noto Sans", "Droid Sans Mono", "Cutive Mono", "Coming Soon", "Dancing Script", "Carrois Gothic SC", "Source Sans Pro", "Google Sans", "HarmonyOS Sans", "Samsung One", "SamsungOneUI", "SEC Roboto Light", "MiSans", "OPPOSans", "OnePlus Sans", "Arial", "Georgia", "Verdana", "Courier New"];
function hasFont(name) {
  const x = hasFont.x = hasFont.x || document.createElement("canvas").getContext("2d"), wide = (f) => { x.font = f; return x.measureText("mmmmmmmmmmlli10OQ@").width; };
  return ["monospace", "serif"].some((base) => wide(`40px "${name}", ${base}`) !== wide(`40px ${base}`));
}
async function digest(text) { return [...new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text)))].slice(0, 4).map((b) => b.toString(16).padStart(2, "0")).join(""); }

const loadPhone = async () => Object.assign({}, await api.computer(), { own: await ownFacts() });

function drawPhone({ facts, checked, own }) {
  const list = (some) => h("ul", { class: "rows" }, some.map((f) => h("li", {}, h("strong", {}, f.label), h("p", {}, f.text), h("div", { class: "value" }, own[f.id] || (f.group === "access" ? "Only if you allow it" : "Differs per website or browser")),
    f.sites.length ? h("details", { "data-id": "f-" + f.id }, h("summary", {}, `Looked up by ${many(f.sites.length, "website")}`), f.sites.slice(0, 60).map((s) => website(s))) : h("p", { class: "small" }, checked ? "None of the websites you checked looked it up." : ""))));
  const groups = [["Tells your phone apart from others", (f) => f.telling === 2, "One of these says little. Together they are often enough to recognise your phone, without a cookie."], ["Adds a little", (f) => f.group === "computer" && f.telling === 1], ["Almost every website asks", (f) => f.group === "computer" && f.telling === 0], ["Needs your permission", (f) => f.group === "access"]];
  return [
    head("What websites can find out", `Any website can look these up without asking you. ${checked ? `With each one: who did, of the ${many(checked, "website")} you checked.` : "Check some websites to see who does."}`),
    groups.map(([title, test, text]) => h("section", {}, h("h2", {}, title), text && h("p", { class: "soft" }, text), list(facts.filter(test)))),
    h("section", {}, h("p", { class: "small soft" }, "The values are read in this window, the way a website would. They aren’t saved or sent. Your own browser can show slightly different ones.")),
  ];
}

// ---------------------------------------------------------------- Settings

function drawSettings(s) {
  const row = (title, text, control) => h("div", { class: "setting" }, h("strong", {}, title), h("p", {}, text), control);
  return [
    head("Settings"),
    h("div", { class: "card" },
      row("Keep checks for", "What websites did when you checked them. Never the values of cookies, or what you typed.", h("select", { "aria-label": "Keep checks for", "data-focus": "k", onchange: (e) => api.set_keep_days(Number(e.target.value)) },
        [[7, "7 days"], [30, "30 days"], [90, "90 days"], [365, "1 year"]].map(([v, l]) => h("option", { value: v, selected: s.keep_days === v }, l)))),
      row("Save as spreadsheet", "All websites you checked, with their risk and the reasons, in a file you can open in Excel.", h("button", { class: "btn", "data-focus": "export", onclick: () => api.export() }, "Save")),
      row("Clear everything", "Deletes all checks from this phone.", sure("Clear everything", "Yes, clear it", async () => { await api.clear_history(); Object.assign(state, { watched: false }); toast("Everything was cleared."); refresh(true); }))),
    h("section", {}, h("h2", {}, "How the risk is counted"), h("div", { class: "card" }, h("p", {}, "Every website starts at 0, and its page shows each point it gets and why. It counts who can follow you (up to 40), how well your phone can be recognised (25), how well you are protected (40), what it asks to use (15) and what it keeps (10). Below 20 is low, from 50 is high."),
      h("p", {}, "It says nothing about whether a website is honest. A scam can have a low risk here."))),
    h("section", {}, h("h2", {}, "What a phone doesn’t allow"), h("div", { class: "card" }, h("p", {}, "Android keeps every app’s files to itself. So WebInsights can’t see which websites you visited, or what your own browsers keep for them, as it can on Windows. Share a page from your browser to check it."))),
    h("section", {}, h("h2", {}, "About"), h("div", { class: "card" }, h("p", {}, `WebInsights ${about.version} for Android. Websites are opened with this phone’s web view, version ${about.view}.`), h("p", {}, "What it finds stays on this phone. There are no adverts, no accounts and no trackers in it. It is open source, under the Apache License 2.0."),
      h("button", { class: "btn", onclick: () => api.source() }, "Look at the source"),
      h("details", { "data-id": "notice", ontoggle: async (e) => { const box = $("pre", e.target); if (e.target.open && !box.textContent) box.textContent = await api.notice(); } }, h("summary", {}, "Work of others in this app"), h("pre", {})))),
  ];
}

const LOAD = { check: () => api.checks(), websites: () => api.websites(), website: async () => { const d = await api.website(state.key); return d && Object.assign({}, d, { busy: state.status.busy.includes(d.site) }); }, companies: () => api.companies(), phone: loadPhone, settings: () => api.settings() };
const DRAW = { check: drawCheck, websites: drawWebsites, website: drawWebsite, companies: drawCompanies, phone: drawPhone, settings: drawSettings };

// ---------------------------------------------------------------- start

function theme(dark) { document.documentElement.dataset.theme = dark ? "dark" : "light"; }

async function loop() {
  clearTimeout(loop.timer);
  try { await refresh(); } catch (error) { console.error(error); }
  const s = state.status;
  loop.timer = setTimeout(loop, s.checking || s.watching ? 700 : document.hidden ? 8000 : 2500);
}
document.addEventListener("visibilitychange", () => { if (!document.hidden) loop(); });

theme(app.dark());
drawNav();
fill($("#main"), h("p", {}, "Starting…"));
api.start().then(async (now) => {
  about = now;
  if (now.shared) { await go("check"); $("#address").value = now.shared; check(now.shared); }
  loop();
}).catch(() => fill($("#main"), h("div", { class: "head" }, h("h1", {}, "WebInsights could not start"), h("p", {}, "Close it and open it again. If that doesn’t help, install it again."))));
