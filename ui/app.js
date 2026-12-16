"use strict";
const TOKEN = location.hash.slice(1);
const LOC = LANG === "pl" ? "pl-PL" : "en-GB";
// t(tekst) albo t`... ${x}`: tłumaczenie z ui/en.json, a gdy go brak, oryginał. LANG i DICT daje /lang.js.
function t(s, ...v) {
  if (typeof s === "string") return DICT[s] ?? s;
  const key = s.reduce((a, x, i) => `${a}{${i - 1}}${x}`);
  return (DICT[key] ?? key).replace(/\{(\d)\}/g, (_, i) => v[i]);
}
const CORE = "ludeon.rimworld";
const ART = "hero.jpg";
const $ = (s) => document.querySelector(s);
const S = { mods: [], by: {}, active: [], saved: [], undo: [], issues: [], swap: [], view: "start", sel: new Set(), last: null, ver: "", q: "", filter: "all", offSort: "name",
  pending: new Set(), set: {}, updates: {}, sizes: {}, saves: null, hunt: null, checked: false,
  shop: { tab: "mods", text: "", sort: "trend", page: 1, compat: true, items: null, pages: 1 } };
const LEVEL = { ok: t("Zgodny"), likely: t("Powinien działać"), replace: t("Jest zamiennik"), risky: t("Niepewny"), bad: t("Niezgodny"), unknown: t("Brak danych") };
const GOOD = ["ok", "likely"];
const NAV = [["start", t("Start")], ["mods", t("Moje mody")], ["shop", t("Warsztat")], ["issues", t("Kontrola")], ["sets", t("Zestawy")], ["diag", t("Diagnostyka")]];
const THEMES = [["piasek", t("Piasek"), "#f0cf97"], ["stal", t("Stal"), "#7dbbf8"], ["mech", "Mechanoid", "#a5dc86"]];
const TOPICS = [[t("Wygoda"), "quality of life"], [t("Interfejs"), "UI"], [t("Pojazdy"), "vehicles"], [t("Średniowiecze"), "medieval"], [t("Broń"), "weapons"], [t("Meble"), "furniture"], [t("Rasy"), "race"],
  [t("Magia"), "magic"], [t("Zwierzęta"), "animals"], [t("Frakcje"), "faction"], [t("Magazyny"), "storage"], [t("Fryzury"), "hair"], ["Vanilla Expanded", "vanilla expanded"], [t("Wydajność"), "performance"]];

// ---------- narzędzia ----------
// Teksty z modów trafiają na stronę wyłącznie jako tekst, nigdy jako HTML.
function h(tag, props = {}, ...kids) {
  const [name, ...cls] = tag.split(".");
  const e = document.createElement(name || "div");
  if (cls.length) e.className = cls.join(" ");
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (k in e && k !== "list") e[k] = v;
    else e.setAttribute(k, v);
  }
  e.append(...kids.flat(2).filter((x) => x != null && x !== false));
  return e;
}
function icon(id) {
  const ns = "http://www.w3.org/2000/svg", s = document.createElementNS(ns, "svg"), u = document.createElementNS(ns, "use");
  s.setAttribute("class", "ic"); s.setAttribute("aria-hidden", "true"); u.setAttribute("href", "#i-" + id); s.append(u);
  return s;
}
async function api(name, body = {}) {
  const r = await fetch("/api/" + name, { method: "POST", headers: { "X-Token": TOKEN }, body: JSON.stringify(body) });
  const d = await r.json();
  if (d.error || !r.ok) throw new Error(d.error || t("Program nie odpowiada."));
  return d.ok;
}
function toast(text, err) {
  const el = h("div.toast" + (err ? ".err" : ""), {}, text);
  $("#toasts").append(el);
  setTimeout(() => el.remove(), err ? 8000 : 3800);
}
const act = (fn) => async (...a) => { try { return await fn(...a); } catch (e) { toast(e.message, true); } };
const dec = (n, d) => n.toLocaleString(LOC, { minimumFractionDigits: d, maximumFractionDigits: d });
const num = (n) => n >= 1e6 ? dec(n / 1e6, 1) + t(" mln") : n >= 1000 ? Math.round(n / 1000) + t(" tys.") : String(n);
const mb = (b) => b >= 1e9 ? dec(b / 1e9, 1) + " GB" : b >= 1e6 ? dec(b / 1e6, b < 1e7 ? 1 : 0) + " MB" : Math.max(1, Math.round(b / 1000)) + " KB";
const date = (s) => s ? new Date(s * 1000).toLocaleDateString(LOC, { day: "numeric", month: "short", year: "numeric" }) : t("brak");
const dateTime = (s) => new Date(s * 1000).toLocaleString(LOC, { dateStyle: "medium", timeStyle: "short" });
function ago(time) {
  const d = Math.floor((Date.now() / 1000 - time) / 86400);
  return d < 1 ? t("dzisiaj") : d === 1 ? t("wczoraj") : d < 30 ? t`${d} dni temu` : date(time);
}
const plural = (n, one, few, many) => `${n.toLocaleString(LOC)} ${n === 1 ? one : LANG === "pl" && n % 10 >= 2 && n % 10 <= 4 && (n % 100 < 12 || n % 100 > 14) ? few : many}`;
const mody = (n) => plural(n, "mod", t("mody"), t("modów"));
const badge = (c) => h("span.badge." + c.level, { title: c.why }, h("i.dot"), LEVEL[c.level]);
const same = (a, b) => a.length === b.length && a.every((x, i) => x === b[i]);
const sleep = (ms) => new Promise((f) => setTimeout(f, ms));
const fallback = (e) => { e.target.style.visibility = "hidden"; };

function ask(title, body, yes, cls = "go") {
  return new Promise((done) => {
    const d = $("#dlg");
    d.replaceChildren(h("h2", {}, title), ...[body].flat().filter(Boolean), h("footer", {}, h("button", { onclick: () => d.close() }, yes ? t("Anuluj") : t("Zamknij")),
      yes ? h("button." + cls, { onclick: () => d.close("yes") }, yes) : null));
    d.returnValue = "";
    d.onclose = () => done(d.returnValue === "yes");
    d.showModal();
  });
}

// ---------- lista aktywnych ----------
function setActive(list, note) {
  if (same(list, S.active)) return;
  S.undo.push(S.active);
  S.active = list;
  changed();
  if (note) toast(note);
}
let checkNo = 0;
async function changed() {
  render();
  bars();
  const no = ++checkNo;
  try {
    const r = await api("check", { active: S.active });
    if (no !== checkNo) return;
    S.issues = r; S.checked = true;
    bars();
    if (["issues", "mods", "start"].includes(S.view)) render();
  } catch (e) { toast(e.message, true); }
}
const on = (id) => S.active.includes(id);
const enable = (...ids) => setActive([...S.active, ...ids.filter((i) => !on(i) && S.by[i])]);
function disable(...ids) {
  if (ids.length === 1 && ids[0] === CORE) return toast(t("RimWorlda (Core) nie da się wyłączyć."), true);
  setActive(S.active.filter((x) => x === CORE || !ids.includes(x)));
}
function move(ids, to) {  // to: numer pozycji albo koniec listy
  const block = S.active.filter((x) => ids.includes(x)), rest = S.active.filter((x) => !ids.includes(x));
  rest.splice(to === "end" ? rest.length : to, 0, ...block);
  setActive(rest);
}
async function sort(quiet) {
  const r = await api("sort", { active: S.active });
  const moved = !same(r.active, S.active);
  setActive(r.active);
  if (!quiet) toast(moved ? t("Posortowano zgodnie z regułami modów.") : t("Kolejność już jest dobra."));
  if (r.skipped.length) toast(t("Sprzeczne reguły, pominięto: ") + r.skipped.slice(0, 3).join("; "), true);
}
async function save(quiet) {
  if (S.hunt) throw new Error(t("Trwa szukanie winowajcy. Najpierw je zakończ w Diagnostyce."));
  const r = await api("save", { active: S.active });
  S.saved = [...S.active]; S.lost = null;
  bars();
  if (r.running) toast(t("Zapisano. Gra jest włączona, więc zmiany zadziałają po jej ponownym uruchomieniu."));
  else if (!quiet) toast(t("Zapisano listę modów."));
}
async function restoreLost() {
  setActive(S.lost.active);
  await save(true);
  toast(t("Przywrócono i zapisano listę modów."));
}
function undo() {
  if (!S.undo.length) return;
  S.active = S.undo.pop();
  changed();
}
const play = act(async () => {
  const errs = errors();
  if (!S.hunt) {
    if (errs && !(await ask(t("Uruchomić mimo problemów?"), h("p", {}, t`Kontrola znalazła ${plural(errs, "problem", t("problemy"), t("problemów"))}. Gra może się nie włączyć albo działać źle.`), t("Graj mimo to")))) return;
    if (!same(S.active, S.saved)) await save(true);
  }
  await api("open", { what: "play" });
  toast(t("Uruchamiam RimWorlda przez Steama."));
});

let sig = "";
async function reload(keep) {
  const d = await api("state");
  S.ver = d.version; S.mods = d.mods; S.game = d.game; S.lost = d.lost;
  S.by = Object.fromEntries(d.mods.filter((m) => !m.dup).map((m) => [m.id, m]));
  if (!keep) { S.active = d.active; S.saved = [...d.active]; S.undo = []; }
  sig = d.mods.map((m) => m.path).join();
  $("#ver").textContent = d.version ? t("gra ") + d.version : "";
  $("#ver").title = d.full;
  dbLine(d);
  if (!d.game) toast(t("Nie znalazłem RimWorlda w bibliotekach Steama."), true);
  api("sizes").then((r) => { S.sizes = r; if (["start", "mods"].includes(S.view)) render(); }).catch(() => {});
  api("updates").then((r) => { S.updates = r; if (["start", "mods"].includes(S.view)) render(); }).catch(() => {});
  await changed();
}
function dbLine(d) { $("#db").textContent = d.dbState === "ready" ? t("Baza z ") + date(d.dbTime) : d.db; }
// Ten sam brak zgłaszany przez wiele modów to jeden problem do naprawienia.
function problems() {
  const out = [], seen = {};
  for (const i of S.issues) {
    const key = i.kind === "dep" && i.fix && i.fix.type + (i.fix.wid || i.fix.id);
    if (key && seen[key]) seen[key].push(i);
    else out.push(key ? (seen[key] = [i]) : [i]);
  }
  return out.map((all) => all.length < 2 ? all[0] : { ...all[0], more: all.map((x) => S.by[x.id]?.name || x.id),
    text: all[0].fix.type === "activate" ? t`${all[0].fix.name} jest wyłączony, a wymaga go ${mody(all.length)}.` : t`Brakuje: ${all[0].fix.name}. Wymaga tego ${mody(all.length)}.` });
}
const errors = () => problems().filter((i) => i.sev === "error").length;

function bars() {
  const errs = errors(), warns = problems().length - errs, dirty = !same(S.active, S.saved);
  $("#nav").replaceChildren(...NAV.map(([v, label]) => h("button" + (S.view === v ? ".on" : ""), { onclick: () => go(v) }, icon(v), label,
    v === "mods" ? h("i", {}, String(S.active.length || "")) : null, v === "issues" && S.issues.length ? h("i" + (errs ? ".alert" : ""), {}, String(errs || warns)) : null)));
  const l = $("#lost");
  l.hidden = !S.lost;
  if (S.lost) l.replaceChildren(h("p", {}, h("b", {}, t`Gra wyłączyła ${mody(S.lost.count)} z Twojej listy. `), t("Robi to sama, gdy nie uda jej się uruchomić z modami.")),
    h("button.go", { onclick: act(restoreLost) }, t("Przywróć")), h("button", { onclick: act(async () => { await api("keep_list"); S.lost = null; bars(); }) }, t("Zostaw jak jest")));
  const f = $("#dirty");
  f.hidden = !dirty || !!S.hunt;
  f.replaceChildren(h("span", {}, t("Masz niezapisane zmiany na liście modów.")), S.undo.length ? h("button", { onclick: undo, title: "Ctrl+Z" }, t("Cofnij")) : null,
    h("button", { onclick: act(() => sort()) }, t("Sortuj")), h("button.go", { onclick: act(() => save()), title: "Ctrl+S" }, t("Zapisz")));
}

// ---------- pobieranie ----------
async function install(wids, title, force) {
  wids = wids.filter(Boolean);
  if (!wids.length) return;
  const p = await api("plan", { wids });
  const extra = p.items.filter((i) => i.extra).length, risky = p.items.filter((i) => !GOOD.includes(i.compat.level)).length;
  if (force || p.items.length > 1 || risky || p.dlc.length) {
    const ok = await ask(title || t`Pobrać ${mody(p.items.length)}?`, [
      extra ? h("p.dim", {}, t`Wliczone są też wymagane do działania: ${mody(extra)}.`) : null,
      risky ? h("p", {}, t`Uwaga: ${mody(risky)} bez potwierdzonej zgodności z wersją ${S.ver}.`) : null,
      p.dlc.length ? h("p", {}, t("Potrzebny dodatek: ") + p.dlc.join(", ") + t(". Nie masz go zainstalowanego.")) : null,
      h("ul", {}, p.items.map((i) => h("li", {}, h("span", {}, i.name), badge(i.compat)))),
    ], t("Pobierz"));
    if (!ok) return;
  }
  const names = Object.fromEntries(p.items.map((i) => [i.wid, i.name]));
  await api("install", { wids: p.items.map((i) => i.wid), names });
  p.items.forEach((i) => S.pending.add(i.wid));
  redrawCards(); drawHits();
  poll();
}
async function replaceMod(old, f) {
  const gone = old.src === "workshop";
  S.swap = gone ? [{ wid: old.wid, name: old.name, to: f.wid }] : [];
  await install([f.wid], t`Zamienić na „${f.name}”?` + (gone ? t(" Stara wersja zostanie usunięta z dysku.") : ""), true);
  if (S.pending.has(f.wid)) disable(old.id);
  else S.swap = [];
}
async function uninstall(list) {
  list = list.filter((m) => m.wid);
  if (!list.length) return toast(t("Z dysku da się usuwać tylko mody z Warsztatu."), true);
  const ok = await ask(t`Usunąć ${mody(list.length)}?`, [h("p", {}, t("Steam odsubskrybuje i skasuje z dysku:")), h("ul", {}, list.map((m) => h("li", {}, m.name)))], t("Usuń"), "danger");
  if (!ok) return;
  await api("remove", { wids: list.map((m) => m.wid), names: Object.fromEntries(list.map((m) => [m.wid, m.name])) });
  setActive(S.active.filter((a) => !list.some((m) => m.id === a)));
  S.sel.clear(); closePanel();
  poll();
}
let polling = false;
async function poll() {
  if (polling) return;
  polling = true;
  try {
    for (;;) {
      const r = await api("jobs");
      drawJobs(r);
      if (!r.jobs.some((j) => j.status === "work")) {
        if (r.jobs.length && await finished(r)) continue;
        break;
      }
      await sleep(700);
    }
  } catch (e) { toast(e.message, true); }
  polling = false;
}
async function finished(r) {
  const got = new Set(r.jobs.filter((j) => j.op === "install" && j.status === "done" && S.pending.has(j.wid)).map((j) => j.wid));
  const bad = r.jobs.filter((j) => j.status === "error");
  const swap = S.swap.filter((s) => got.has(s.to));
  S.swap = [];
  if (swap.length) {  // zamiennik jest już na dysku, dopiero teraz znika stara kopia
    await api("remove", { wids: swap.map((s) => s.wid), names: Object.fromEntries(swap.map((s) => [s.wid, s.name])) });
    return true;
  }
  S.pending.clear();
  await reload(true);
  if (got.size) {  // pobrane mody od razu trafiają na listę i na właściwe miejsce
    const add = S.mods.filter((m) => got.has(m.wid) && !m.dup && !on(m.id)).map((m) => m.id);
    if (add.length) setActive([...S.active, ...add]);
    await sort(true);
    toast(t`Pobrano ${mody(got.size)} i dodano do listy. Zapisz ją albo kliknij „Graj”.`);
  }
  if (bad.length) toast(r.error || t`Nie udało się: ${bad.map((j) => j.name).join(", ")}`, true);
  else setTimeout(() => { if (!polling) clearJobs().catch(() => {}); }, 4000);
  for (const it of S.shop.items || []) it.installed = S.mods.some((m) => m.wid === it.wid);
  if (S.view === "shop") render(); else redrawCards();
  for (const it of F.shop || []) it.installed = S.mods.some((m) => m.wid === it.wid);
  drawHits();
}
let jobsOpen = false, lastJobs = { jobs: [], error: "" };
function drawJobs(r) {  // mały pasek w menu; lista rozwija się dopiero po kliknięciu
  lastJobs = r;
  const pill = $("#dl"), box = $("#jobs"), all = r.jobs;
  const part = (j) => j.status !== "work" ? 1 : j.total ? j.done / j.total : 0;
  const now = all.filter((j) => j.status === "work" && j.total && j.op === "install"), bad = all.filter((j) => j.status === "error");
  const wait = all.filter((j) => j.status === "work" && !now.includes(j)), done = all.filter((j) => j.status === "done"), left = now.length + wait.length;
  if (!all.length) jobsOpen = false;
  pill.hidden = !all.length;
  box.hidden = !jobsOpen;
  pill.classList.toggle("on", jobsOpen);
  pill.classList.toggle("err", !left && bad.length > 0);
  pill.setAttribute("aria-expanded", String(jobsOpen));
  const removing = all.every((j) => j.op === "remove");
  const title = left ? (removing ? t("Usuwanie") : t("Pobieranie")) : bad.length ? t("Nie udało się: ") + bad.length : removing ? t("Usunięto") : t("Pobrano");
  const pc = all.length ? Math.round(all.reduce((a, j) => a + part(j), 0) / all.length * 100) : 0;
  pill.replaceChildren(h("span", {}, h("b", {}, title), h("span", {}, t`${done.length} z ${all.length}`)), h("div.prog", {}, h("i", { style: `width:${pc}%` })),
    left ? h("small", {}, (now[0] || wait[0]).name) : "");
  if (!jobsOpen) return;
  const top = box.scrollTop, opened = box.querySelector("details")?.open;
  const line = (j, note) => h("div.job", {}, h("span", { title: j.name }, j.name), h("span.dim", {}, note));
  const group = (name, list, draw) => list.length ? [h("h3", {}, `${name} (${list.length})`), ...list.map(draw)] : [];
  box.replaceChildren(h("header", {}, h("b", {}, title), h("span.dim", {}, pc + "%"), h("button.quiet", { onclick: () => toggleJobs(false), title: t("Zwiń (Esc)") }, t("Zwiń"))),
    bad.length ? h("div", {}, ...group(t("Nie udało się"), bad, (j) => line(j, t("błąd"))), r.error ? h("p.dim", {}, r.error) : null,
      left ? null : h("div.btns", {}, h("button.go", { onclick: act(retryJobs) }, t("Spróbuj ponownie")), h("button", { onclick: act(clearJobs) }, t("Ukryj")))) : "",
    ...group(removing ? t("Teraz") : t("Pobierane teraz"), now, (j) => { const p = Math.round(part(j) * 100); return h("div", {}, line(j, t`${p}% z ${mb(j.total)}`), h("div.prog", {}, h("i", { style: `width:${p}%` }))); }),
    ...group(t("W kolejce"), wait, (j) => line(j, j.op === "remove" ? t("do usunięcia") : t("czeka"))),
    done.length ? h("details", { open: opened }, h("summary", {}, t`Gotowe (${done.length})`), done.map((j) => line(j, j.op === "remove" ? t("usunięto") : t("pobrano")))) : "");
  box.scrollTop = top;
}
function toggleJobs(open) { jobsOpen = open; drawJobs(lastJobs); }
async function clearJobs() { await api("jobs", { clear: true }); drawJobs(await api("jobs")); }
async function retryJobs() {
  const bad = lastJobs.jobs.filter((j) => j.status === "error"), names = Object.fromEntries(bad.map((j) => [j.wid, j.name]));
  await api("jobs", { clear: true });
  for (const op of ["install", "remove"]) {
    const wids = bad.filter((j) => j.op === op).map((j) => j.wid);
    if (!wids.length) continue;
    await api(op, { wids, names });
    if (op === "install") wids.forEach((w) => S.pending.add(w));
  }
  poll();
}

// ---------- widok: start ----------
let popular = null;
function viewStart() {
  const errs = errors(), n = S.active.length, total = Object.values(S.sizes).reduce((a, b) => a + b, 0);
  const cls = !S.checked ? "unknown" : errs ? "bad" : S.issues.length ? "risky" : "ok";
  const text = !S.checked ? t("Sprawdzam mody…") : S.hunt ? t("Trwa szukanie winowajcy") : errs ? plural(errs, "problem", t("problemy"), t("problemów")) + t(" do naprawienia") : S.issues.length ? t("Można grać, ale zajrzyj do ostrzeżeń") : t("Wszystko gotowe do gry");
  const hero = h("div.hero", {}, h("img", { src: ART, alt: "", onerror: fallback }), h("div", {}, h("h1", {}, "RimWorld " + S.ver),
    h("div.stat", {}, h("i.dot." + cls), text, h("span", {}, t`· włączone: ${mody(n)}${total ? " · " + mb(total) : ""}`)),
    h("div.row2", {}, h("button.go.play", { onclick: play }, icon("play"), t("Graj")),
      errs ? h("button", { onclick: () => go("issues") }, t("Zobacz problemy")) : null, S.hunt ? h("button", { onclick: () => go("diag") }, t("Wróć do szukania")) : null,
      h("button", { onclick: () => go("shop") }, t("Dodaj mody")), profilePick())));
  const savesBox = h("div.box", {}, h("header", {}, h("h2", {}, t("Zapisy gry")), h("button.quiet", { onclick: () => go("sets") }, t("Wszystkie"))), saveLines(4));
  const ups = S.mods.filter((m) => m.wid && S.updates[m.wid]).sort((a, b) => S.updates[b.wid] - S.updates[a.wid]).slice(0, 4);
  const upBox = h("div.box", {}, h("header", {}, h("h2", {}, t("Ostatnio zaktualizowane"))),
    ups.length ? ups.map((m) => h("div.line", {}, thumb(m), h("div", {}, h("b", {}, m.name), h("small", {}, ago(S.updates[m.wid]))), h("button", { onclick: () => { go("mods"); pick(m.id); } }, t("Pokaż"))))
      : h("p.dim", {}, t("Gdy pobierzesz mody, zobaczysz tu, które ich autorzy niedawno zmienili.")));
  const strip = h("div.grid", {}, popular ? popular.slice(0, 6).map(card) : Array.from({ length: 4 }, () => h("div.skel")));
  if (!popular) {
    popular = [];
    api("browse", { sort: "trend", active: S.active }).then((d) => { popular = d.items; if (S.view === "start") render(); }).catch(() => { strip.replaceChildren(h("p.dim", {}, t("Nie udało się wczytać Warsztatu."))); popular = null; });
  }
  return [hero, h("div.two", {}, savesBox, upBox), h("div.head", {}, h("h2", {}, t`Popularne teraz, zgodne z ${S.ver}`), h("button.quiet", { onclick: () => go("shop") }, t("Cały Warsztat"))), strip];
}
let profileList = null;
function profilePick() {
  if (!profileList) { profileList = []; api("profiles").then((d) => { profileList = d.profiles; if (S.view === "start") render(); }).catch(() => {}); }
  if (!profileList.length) return null;
  return h("select", { title: t("Przełącz zestaw"), onchange: act(async (e) => { const name = e.target.value; if (name) setActive(await api("profile_load", { name }), t("Wczytano zestaw: ") + name); }) },
    h("option", { value: "" }, t("Przełącz zestaw…")), profileList.map((p) => h("option", { value: p.name }, `${p.name} (${p.count})`)));
}
function saveLines(max) {
  const box = h("div", {}, h("p.dim", {}, t("Czytam zapisy…")));
  api("saves", { active: S.active }).then((l) => {
    if (!l.length) return box.replaceChildren(h("p.dim", {}, t("Nie masz jeszcze żadnych zapisów.")));
    box.replaceChildren(...l.slice(0, max).map((s) => {
      const level = s.missing.length ? "bad" : s.old ? "risky" : "ok";
      const note = s.missing.length ? t`Brakujące mody: ${s.missing.length}` : s.same ? t("Pasuje do włączonych modów") : t("Ma inną listę modów");
      return h("div.line", { title: s.missing.length ? t("Brakuje: ") + s.missing.slice(0, 25).join(", ") : "" }, h("i.dot." + level), h("div", {}, h("b", {}, s.name),
        h("small", {}, `${ago(s.time)} · ${note}${s.old ? t(" · z wersji ") + s.version.split(".").slice(0, 2).join(".") : ""}`)),
        h("button", { disabled: s.same, title: s.same ? t("Ta lista jest już wczytana") : "", onclick: act(async () => { setActive(await api("save_mods", { file: s.file }), t`Wczytano mody z zapisu „${s.name}”.`); go("mods"); }) }, t("Wczytaj mody")));
    }));
  }).catch((e) => box.replaceChildren(h("p.dim", {}, e.message)));
  return box;
}

// ---------- widok: moje mody ----------
function thumb(m) {
  return m && m.img ? h("img.thumb", { src: `/preview?id=${encodeURIComponent(m.id)}&t=${TOKEN}`, loading: "lazy", alt: "", draggable: false }) : h("div.thumb", {}, (m ? m.name : "?").slice(0, 1).toUpperCase());
}
let visible = [];  // kolejność wierszy na ekranie, potrzebna do zaznaczania z Shiftem
function pick(id, e = {}) {
  if (e.shiftKey && S.last && visible.includes(S.last)) {
    const [a, b] = [visible.indexOf(S.last), visible.indexOf(id)].sort((x, y) => x - y);
    visible.slice(a, b + 1).forEach((x) => S.sel.add(x));
  } else if (e.ctrlKey) { S.sel.has(id) ? S.sel.delete(id) : S.sel.add(id); S.last = id; }
  else { S.sel = new Set([id]); S.last = id; }
  render();
  if (S.sel.size === 1) panelMod([...S.sel][0]);
  else if (S.sel.size) panelMany(); else closePanel();
}
function row(id, i, worst) {
  const m = S.by[id], bad = worst[id], isOn = i != null;
  const c = !m ? { level: "bad", why: t("Nie ma go na dysku.") } : bad ? { level: bad.sev === "error" ? "bad" : "risky", why: bad.text } : m.compat;
  const sub = !m ? t("brak na dysku") : [m.author || m.pid, S.sizes[m.path] ? mb(S.sizes[m.path]) : null].filter(Boolean).join(" · ");
  const r = h("div.row" + (S.sel.has(id) ? ".sel" : ""), { draggable: true, onclick: (e) => pick(id, e), ondblclick: () => isOn ? disable(id) : enable(id),
    oncontextmenu: (e) => { e.preventDefault(); if (!S.sel.has(id)) pick(id); modMenu(e); } },
    isOn ? h("span.no", {}, String(i + 1)) : null, thumb(m),
    h("div.nm", {}, h("b", {}, m ? m.name : bad?.fix?.name || id), h("small", {}, sub)),
    h("button.tgl", { onclick: (e) => { e.stopPropagation(); isOn ? disable(id) : enable(id); } }, isOn ? t("Wyłącz") : t("Włącz")),
    h("i.dot." + c.level, { title: c.why }));
  r.dataset.id = id;
  r.addEventListener("dragstart", (e) => {
    if (!S.sel.has(id)) S.sel = new Set([id]);
    e.dataTransfer.setData("text/plain", id); e.dataTransfer.effectAllowed = "move"; r.classList.add("drag");
  });
  r.addEventListener("dragend", () => r.classList.remove("drag"));
  return r;
}
function dropZone(list, isOn) {
  const clear = () => { list.classList.remove("over"); list.querySelectorAll(".before").forEach((x) => x.classList.remove("before")); };
  list.addEventListener("dragover", (e) => {
    e.preventDefault(); clear(); list.classList.add("over");
    const box = list.getBoundingClientRect();  // przewijanie przy krawędzi podczas przeciągania
    if (e.clientY < box.top + 46) list.scrollTop -= 14; else if (e.clientY > box.bottom - 46) list.scrollTop += 14;
    if (isOn) e.target.closest(".row")?.classList.add("before");
  });
  list.addEventListener("dragleave", (e) => { if (!list.contains(e.relatedTarget)) clear(); });
  list.addEventListener("drop", (e) => {
    e.preventDefault(); clear();
    const ids = [...S.sel].filter((i) => S.by[i] || on(i));
    if (!ids.includes(e.dataTransfer.getData("text/plain"))) return;
    if (!isOn) return disable(...ids);
    const target = e.target.closest(".row")?.dataset.id;
    if (ids.includes(target)) return;
    const rest = S.active.filter((x) => !ids.includes(x));
    const block = [...S.active.filter((x) => ids.includes(x)), ...ids.filter((x) => !on(x))];
    rest.splice(target ? rest.indexOf(target) : rest.length, 0, ...block);
    setActive(rest);
  });
}
function modMenu(e) {
  const ids = [...S.sel], one = ids.length === 1 ? S.by[ids[0]] : null, ons = ids.filter(on), offs = ids.filter((i) => !on(i));
  const mods = ids.map((i) => S.by[i]).filter(Boolean);
  menu(e, [
    offs.length ? [t("Włącz"), () => enable(...offs)] : null, ons.length ? [t("Wyłącz"), () => disable(...ons)] : null, "-",
    ons.length ? [t("Przesuń na początek"), () => move(ons, 0)] : null, ons.length ? [t("Przesuń na koniec"), () => move(ons, "end")] : null, ons.length ? "-" : null,
    one?.wid ? [t("Strona w Warsztacie"), () => api("open", { what: "workshop", value: one.wid })] : null,
    one ? [t("Otwórz folder"), () => api("open", { what: "folder", value: one.id })] : null,
    mods.some((m) => m.src === "workshop") ? [t("Pobierz ponownie (napraw pliki)"), () => install(mods.filter((m) => m.src === "workshop").map((m) => m.wid))] : null,
    mods.some((m) => m.src === "workshop") ? [t("Usuń z dysku…"), () => uninstall(mods.filter((m) => m.src === "workshop")), "danger"] : null,
  ]);
}
function menu(e, items) {
  const box = $("#menu");
  box.hidden = false;
  box.replaceChildren(...items.filter(Boolean).map((i) => i === "-" ? h("hr") : h("button" + (i[2] ? "." + i[2] : ""), { onclick: act(async () => { box.hidden = true; await i[1](); }) }, i[0])));
  box.style.left = Math.min(e.clientX, innerWidth - box.offsetWidth - 8) + "px";
  box.style.top = Math.min(e.clientY, innerHeight - box.offsetHeight - 8) + "px";
}
function viewMods() {
  const q = S.q.toLowerCase(), worst = {}, week = Date.now() / 1000 - 7 * 86400;
  for (const i of S.issues) if (i.id && (!worst[i.id] || i.sev === "error")) worst[i.id] = i;
  const fresh = (id) => S.updates[S.by[id]?.wid] > week;
  const trouble = (id) => worst[id] || (S.by[id] && !GOOD.includes(S.by[id].compat.level));
  const tests = { all: () => true, bad: trouble, fresh, local: (id) => S.by[id]?.src === "local" };
  const hit = (id) => tests[S.filter](id) && (!q || id.includes(q) || (S.by[id] && (S.by[id].name + " " + S.by[id].author).toLowerCase().includes(q)));
  const size = (id) => S.sizes[S.by[id].path] || 0;
  const offAll = Object.keys(S.by).filter((id) => !on(id)).sort({ name: (a, b) => S.by[a].name.localeCompare(S.by[b].name), size: (a, b) => size(b) - size(a), time: (a, b) => S.by[b].time - S.by[a].time }[S.offSort]);
  const offIds = offAll.filter(hit), onIds = S.active.filter(hit);
  visible = [...onIds, ...offIds];
  const A = h("div.list", {}, S.active.map((id, i) => hit(id) ? row(id, i, worst) : null));
  const B = h("div.list.off", {}, offIds.map((id) => row(id, null, {})));
  if (!onIds.length) A.append(h("div.empty", {}, t("Nic tu nie pasuje do filtra.")));
  if (!offAll.length) B.append(h("div.empty", {}, t("Wszystkie pobrane mody są włączone."), h("br"), h("button.go", { onclick: () => go("shop") }, t("Znajdź nowe w Warsztacie"))));
  dropZone(A, true); dropZone(B, false);
  const all = [...S.active, ...offAll], count = (k) => all.filter(tests[k]).length;
  const gone = S.active.filter((id) => !S.by[id]);
  const good = S.issues.filter((i) => i.kind === "missing" && i.fix && GOOD.includes(i.fix.compat?.level));
  return [
    h("div.bar", {}, h("h1", {}, t("Moje mody")), h("input", { type: "search", id: "q", placeholder: t("Filtruj tę listę"), title: "Ctrl+F", value: S.q, oninput: (e) => { S.q = e.target.value; render(); } }),
      h("button", { onclick: act(() => sort()) }, t("Sortuj"))),
    gone.length ? h("div.banner", {}, h("p", {}, t`Na liście jest ${mody(gone.length)}, których nie masz już na dysku.`),
      good.length ? h("button.go", { onclick: act(() => install(good.map((i) => i.fix.wid), t`Pobrać ${mody(good.length)} zgodne z ${S.ver}?`)) }, t`Pobierz zgodne z ${S.ver} (${good.length})`) : null,
      h("button", { onclick: () => setActive(S.active.filter((id) => S.by[id]), t("Usunięto z listy brakujące mody.")) }, t("Usuń je z listy"))) : null,
    h("div.chips", {}, [["all", t("Wszystkie")], ["bad", t("Wymagają uwagi")], ["fresh", t("Zmienione w tym tygodniu")], ["local", t("Spoza Warsztatu")]].filter(([k]) => k === "all" || k === S.filter || count(k))
      .map(([k, label]) => h("button" + (S.filter === k ? ".on" : ""), { onclick: () => { S.filter = k; render(); } }, `${label} ${count(k)}`))),
    h("div.cols", {},
      h("div.col", {}, h("header", {}, h("h2", {}, t("Włączone")), h("span", {}, String(S.active.length)), h("small", {}, t("kolejność ładowania"))), A),
      h("div.col", {}, h("header", {}, h("h2", {}, t("Wyłączone")), h("span", {}, String(offAll.length)),
        offAll.length ? h("select", { title: t("Sortowanie wyłączonych"), onchange: (e) => { S.offSort = e.target.value; render(); } }, [["name", t("Nazwa")], ["size", t("Największe")], ["time", t("Najnowsze")]].map(([v, label]) => h("option", { value: v, selected: S.offSort === v }, label))) : null,
        offAll.length ? h("button.quiet", { onclick: () => enable(...offAll) }, t("Włącz wszystkie")) : null), B)),
  ];
}

// ---------- panel szczegółów ----------
function closePanel() { $("#panel").hidden = true; }
function zoom(src) { const d = $("#zoom"); d.replaceChildren(h("img", { src, alt: "" })); d.onclick = () => d.close(); d.showModal(); }
function panel(img, ...kids) {
  const p = $("#panel");
  p.hidden = false;
  p.replaceChildren(h("button.x", { onclick: () => { closePanel(); S.sel.clear(); render(); }, title: t("Zamknij szczegóły (Esc)") }, "✕"),
    img ? h("img.shot", { src: img, alt: "", onclick: (e) => zoom(e.target.src), onerror: fallback }) : h("div", { style: "height:42px" }), h("div.in", {}, ...kids));
  p.scrollTop = 0;
}
function panelMod(id) {
  const m = S.by[id], probs = S.issues.filter((i) => i.id === id);
  const probBox = probs.map((i) => h("div.badge.wrap." + (i.sev === "error" ? "bad" : "risky"), {}, h("i.dot"), i.text));
  if (!m) return panel(null, h("h2", {}, probs[0]?.fix?.name || id), ...probBox, h("div.btns", {}, ...probs.map(fixBtn).filter(Boolean), h("button", { onclick: () => { closePanel(); disable(id); } }, t("Usuń z listy"))));
  const needed = S.active.filter((a) => a !== id && S.by[a]?.deps.includes(m.name)).map((a) => S.by[a].name);
  panel(m.img ? `/preview?id=${encodeURIComponent(id)}&t=${TOKEN}` : null,
    h("div", {}, h("h2", {}, m.name), h("small", {}, m.author)),
    h("div", {}, badge(m.compat), h("p.dim", {}, m.compat.why)), ...probBox.slice(0, 5),
    h("div.btns", {},
      id === CORE ? null : h("button" + (on(id) ? "" : ".go"), { onclick: () => { on(id) ? disable(id) : enable(id); panelMod(id); } }, on(id) ? t("Wyłącz") : t("Włącz")),
      ...probs.filter((i) => i.fix && i.fix.type !== "disable").map(fixBtn),
      m.wid ? h("button", { onclick: () => api("open", { what: "workshop", value: m.wid }) }, t("Strona moda")) : null,
      h("button", { onclick: () => api("open", { what: "folder", value: id }) }, "Folder"),
      m.src === "workshop" ? h("button.danger", { onclick: act(() => uninstall([m])) }, t("Usuń z dysku")) : null),
    h("dl", {}, h("dt", {}, t("Wersje gry")), h("dd", {}, m.versions.join(", ") || t("nie podano")), h("dt", {}, t("Wymaga")), h("dd", {}, m.deps.join(", ") || t("niczego")),
      needed.length ? [h("dt", {}, t("Potrzebny dla")), h("dd", {}, needed.join(", "))] : null,
      S.sizes[m.path] ? [h("dt", {}, t("Rozmiar")), h("dd", {}, mb(S.sizes[m.path]))] : null,
      S.updates[m.wid] ? [h("dt", {}, t("Aktualizacja")), h("dd", {}, ago(S.updates[m.wid]))] : null,
      h("dt", {}, t("Źródło")), h("dd", {}, { dlc: t("gra"), local: t("folder Mods"), workshop: t("Warsztat Steam") }[m.src]), h("dt", {}, "ID"), h("dd", {}, m.pid)),
    h("div.desc", {}, m.desc.replace(/<[^>]+>/g, "").replace(/\\n/g, "\n")));
}
function panelMany() {
  const ids = [...S.sel], ons = ids.filter(on), offs = ids.filter((i) => !on(i)), mods = ids.map((i) => S.by[i]).filter(Boolean);
  panel(null, h("h2", {}, t`Zaznaczono ${mody(ids.length)}`), h("small", {}, t("Razem ") + mb(mods.reduce((a, m) => a + (S.sizes[m.path] || 0), 0))),
    h("div.btns", {}, offs.length ? h("button.go", { onclick: () => enable(...offs) }, t`Włącz (${offs.length})`) : null, ons.length ? h("button", { onclick: () => disable(...ons) }, t`Wyłącz (${ons.length})`) : null,
      mods.some((m) => m.src === "workshop") ? h("button.danger", { onclick: act(() => uninstall(mods.filter((m) => m.src === "workshop"))) }, t("Usuń z dysku")) : null),
    h("p.dim", {}, t("Zaznaczone mody możesz też przeciągnąć razem.")));
}
async function panelShop(it, mod) {
  if (!mod && !S.shop.link && it.count != null && S.shop.tab === "coll") return openLink(it.wid);
  const desc = h("div.desc", {}, it.desc + "…");
  panel(it.img, h("div", {}, h("h2", {}, it.name), h("small", {}, it.author)),
    h("div", {}, badge(it.compat), h("p.dim", {}, it.compat.why)),
    ...it.conflicts.map((c) => h("div.badge.bad.wrap", {}, h("i.dot"), t("Nie działa razem z: ") + c)),
    h("div.btns", {}, shopBtn(it), h("button", { onclick: () => { toggleFav(it); panelShop(it); } }, isFav(it) ? t("Usuń z „Na później”") : t("Na później")), h("button", { onclick: () => api("open", { what: "workshop", value: it.wid }) }, t("Strona moda"))),
    h("dl", {}, h("dt", {}, t("Wersje gry")), h("dd", {}, [...it.versions].sort().join(", ") || t("nie podano")), h("dt", {}, t("Wymaga")), h("dd", {}, it.needs.map((n) => n.name + (n.have ? t(" (masz)") : "")).join(", ") || t("niczego")),
      h("dt", {}, t("Graczy")), h("dd", {}, it.subs.toLocaleString(LOC)), h("dt", {}, t("Aktualizacja")), h("dd", {}, ago(it.updated)), h("dt", {}, t("Rozmiar")), h("dd", {}, mb(it.size))), desc);
  try { desc.textContent = (await api("details", { wid: it.wid })).desc; } catch { /* zostaje skrót */ }
}

// ---------- widok: warsztat ----------
const isFav = (it) => (S.set.fav || []).includes(it.wid);
function toggleFav(it) {
  const fav = isFav(it) ? S.set.fav.filter((w) => w !== it.wid) : [...(S.set.fav || []), it.wid];
  S.set.fav = fav;
  api("settings", { change: { fav } }).catch(() => {});
  redrawCards();
}
let shopNo = 0;
async function loadShop(more) {
  const no = ++shopNo, q = S.shop;
  q.loading = true; q.error = "";
  if (!more) { q.page = 1; q.items = null; q.link = null; }
  if (S.view === "shop") render();
  try {
    let d;
    if (q.tab === "fav") d = { items: await api("saved_items", { active: S.active }), pages: 1, page: 1 };
    else if (q.tab === "coll") d = await api("collections", { text: q.text, page: more ? q.page + 1 : 1 });
    else d = await api("browse", { text: q.text, sort: q.text && q.sort === "trend" ? "textsearch" : q.sort, page: more ? q.page + 1 : 1, compat: q.compat, active: S.active });
    if (no !== shopNo) return;
    const seen = new Set((more && q.items || []).map((i) => i.wid));
    q.items = [...(more ? q.items : []), ...d.items.filter((i) => !seen.has(i.wid))];
    q.page = d.page; q.pages = d.pages; q.total = d.total;
  } catch (e) { if (no !== shopNo) return; more ? toast(e.message, true) : q.error = e.message; }
  q.loading = false;
  if (S.view === "shop") render();
}
const openLink = act(async (text) => {  // link do moda albo kolekcji
  const q = S.shop, no = ++shopNo;
  S.view = "shop"; closePanel();
  q.items = null; q.error = ""; q.loading = true; q.link = { title: t("Wczytuję…") }; render(); bars();
  try {
    const d = await api("lookup", { wid: String(text), active: S.active });
    if (no !== shopNo) return;
    q.items = d.items; q.link = d; q.pages = q.page = 1;
  } catch (e) { q.error = e.message; }
  q.loading = false;
  render();
  $("#view").scrollTop = 0;
});
function shopBtn(it) {
  if (it.installed) return h("button.get", { disabled: true }, t("Masz już"));
  if (S.pending.has(it.wid)) return h("button.get", { disabled: true }, t("Pobieranie…"));
  const rep = it.compat.level === "replace";
  return h("button.get" + (GOOD.includes(it.compat.level) && !it.conflicts.length ? ".go" : ""), { title: rep ? it.compat.name : "",
    onclick: act((e) => { e.stopPropagation(); return install([rep ? it.compat.wid : it.wid]); }) }, rep ? t("Pobierz zamiennik") : t("Pobierz"));
}
const cards = new Map();
function redrawCards() { for (const [it, el] of cards) if (el.isConnected) el.replaceWith(card(it)); else cards.delete(it); }
function pic(it) { return h("img", { src: it.img + (it.img.includes("?") ? "&" : "?") + "imw=448&imh=280&ima=fit&impolicy=Letterbox", loading: "lazy", alt: "", onerror: fallback }); }
function card(it) {
  const need = it.needs.filter((n) => !n.have);
  const el = h("article.card", { onclick: () => panelShop(it) },
    h("div.shot", {}, pic(it), badge(it.compat), h("button.fav" + (isFav(it) ? ".on" : ""), { title: isFav(it) ? t("Usuń z „Na później”") : t("Zapisz na później"), onclick: (e) => { e.stopPropagation(); toggleFav(it); } }, icon("heart"))),
    h("div.in", {}, h("b", {}, it.name), it.author ? h("small", {}, it.author) : null,
      h("small", {}, t`${num(it.subs)} graczy · ${ago(it.updated)}`),
      it.conflicts.length ? h("small.note.clash", {}, t("Gryzie się z: ") + it.conflicts.join(", ")) : null,
      it.same ? h("small.note", {}, t("Masz już inną wersję tego moda")) : null,
      need.length && !it.installed ? h("small", { title: need.map((n) => n.name).join(", ") }, t("Wymaga też: ") + need.map((n) => n.name).join(", ")) : null,
      shopBtn(it)));
  cards.set(it, el);
  return el;
}
const collCard = (it) => h("article.card", { onclick: () => openLink(it.wid) }, h("div.shot", {}, pic(it)),
  h("div.in", {}, h("b", {}, it.name), h("small", {}, it.author), h("small", {}, t`${mody(it.count)} · ${num(it.subs)} subskrypcji`), h("button.get", {}, t("Zobacz zawartość"))));
function viewShop() {
  const q = S.shop, search = (text) => { q.text = text; loadShop(); };
  if (!q.items && !q.loading && !q.error) { q.loading = true; setTimeout(() => loadShop()); }
  const top = [
    h("div.bar", {}, h("h1", {}, q.text && !q.link && q.tab !== "fav" && !TOPICS.some((x) => x[1] === q.text) ? t`Wyniki dla „${q.text}”` : t("Warsztat")),
      q.text && !q.link ? h("button.quiet", { onclick: () => { $("#gq").value = ""; search(""); } }, t("Wyczyść")) : null,
      h("div.tabs", {}, [["mods", t("Mody")], ["coll", t("Kolekcje")], ["fav", t("Na później")]].map(([k, label]) => h("button" + (q.tab === k ? ".on" : ""), { onclick: () => { q.tab = k; if (k === "fav") q.text = ""; loadShop(); } }, label)))),
  ];
  if (q.tab === "mods" && !q.link) top.push(h("div.bar", {},
    h("div.chips", { style: "margin:0;flex:1 1 400px" }, TOPICS.map(([label, w]) => h("button" + (q.text === w ? ".on" : ""), { onclick: () => search(q.text === w ? "" : w) }, label))),
    h("select", { title: t("Sortowanie"), onchange: (e) => { q.sort = e.target.value; loadShop(); } },
      [["trend", q.text ? t("Najtrafniejsze") : t("Popularne teraz")], ["totaluniquesubscribers", t("Najwięcej graczy")], ["lastupdated", t("Ostatnio aktualizowane")], ["mostrecent", t("Najnowsze")]].map(([v, label]) => h("option", { value: v, selected: q.sort === v }, label))),
    h("label.check", {}, h("input", { type: "checkbox", checked: q.compat, onchange: (e) => { q.compat = e.target.checked; loadShop(); } }), t`Tylko zgodne z ${S.ver}`)));
  if (q.link) {
    const fits = (q.items || []).filter((i) => GOOD.includes(i.compat.level)).length;
    const todo = (q.items || []).filter((i) => !i.installed), good = todo.filter((i) => GOOD.includes(i.compat.level));
    top.push(h("div.banner", {}, h("p", {}, h("b", {}, q.link.title), h("br"), h("span.dim", {}, q.items ? q.link.collection ? t`Kolekcja: ${mody(q.items.length)}, zgodne z ${S.ver}: ${fits}` : t`Zgodne z ${S.ver}: ${fits}` : "")),
      q.link.collection && good.length ? h("button.go", { onclick: act(() => install(good.map((i) => i.wid))) }, t`Pobierz zgodne (${good.length})`) : null, h("button", { onclick: () => loadShop() }, t("Wróć"))));
  }
  if (q.error) return [...top, h("div.empty", {}, q.error, h("br"), h("button", { onclick: () => loadShop() }, t("Spróbuj ponownie")))];
  if (!q.items) return [...top, h("div.grid", {}, Array.from({ length: 10 }, () => h("div.skel")))];
  if (!q.items.length) return [...top, h("div.empty", {}, q.tab === "fav" ? t("Kliknij serce na modzie, żeby odłożyć go na później.") : q.compat && q.tab === "mods" ? t`Nic nie znalazłem wśród modów zgodnych z ${S.ver}. Odznacz filtr, żeby zobaczyć starsze.` : t("Nic nie znalazłem."))];
  return [...top, h("div.grid", {}, q.items.map(q.tab === "coll" && !q.link ? collCard : card)),
    q.page < q.pages ? h("div.more", {}, h("button", { disabled: q.loading, onclick: () => loadShop(true) }, q.loading ? t("Wczytuję…") : t("Pokaż więcej"))) : null];
}

// ---------- wyszukiwarka na górze ----------
const F = { text: "", mine: [], shop: null, error: "", open: false, timer: 0, no: 0 };
const LINK = /steamcommunity\.com\S*[?&]id=(\d+)/;
const plain = (s) => s.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/ł/g, "l");
function findMine(text) {  // każde słowo musi pasować; najpierw trafienia w nazwie
  const words = plain(text).split(/\s+/).filter(Boolean);
  const score = (m) => {
    const name = plain(m.name), all = name + " " + plain(m.author) + " " + m.pid;
    if (!words.every((w) => all.includes(w))) return 0;
    return name.startsWith(words[0]) ? 3 : words.every((w) => name.includes(w)) ? 2 : 1;
  };
  return Object.values(S.by).map((m) => [score(m), m]).filter((x) => x[0]).sort((a, b) => b[0] - a[0] || a[1].name.localeCompare(b[1].name)).map((x) => x[1]);
}
function closeHits() { F.open = false; $("#hits").hidden = true; }
function onFind(text) {
  text = text.trim();
  clearTimeout(F.timer);
  const no = ++F.no;
  Object.assign(F, { text, open: !!text, shop: null, error: "", mine: text && !LINK.test(text) ? findMine(text) : [] });
  if (text.length >= 3 && !LINK.test(text)) F.timer = setTimeout(async () => {  // chwila zwłoki, żeby nie pytać Steama przy każdej literze
    try {
      const d = await api("browse", { text, sort: "textsearch", compat: false, active: S.active });
      if (no === F.no) F.shop = d.items;
    } catch (e) { if (no === F.no) F.error = e.message; }
    if (no === F.no) drawHits();
  }, 500);
  drawHits();
}
function submitFind() {
  const text = $("#gq").value.trim();
  if (!text) return;
  clearTimeout(F.timer); F.no++; closeHits();
  const link = text.match(LINK);
  if (link) { $("#gq").value = ""; return openLink(link[1]); }
  if (S.shop.tab === "fav") S.shop.tab = "mods";
  S.shop.text = text; S.shop.items = null; S.shop.loading = true;
  go("shop");
  loadShop();
}
function drawHits() {
  const box = $("#hits");
  box.hidden = !F.open;
  if (!F.open) return;
  if (LINK.test(F.text)) return box.replaceChildren(h("button.hit", { onclick: submitFind }, h("div", {}, h("b", {}, t("Otwórz wklejony link")), h("small", {}, t("mod albo kolekcja z Warsztatu")))));
  const mine = F.mine.slice(0, 5), have = new Set(S.mods.map((m) => m.wid)), shop = (F.shop || []).filter((i) => !have.has(i.wid)).slice(0, 6);
  const line = (pic, name, sub, open, btn) => h("div.hit", { tabIndex: 0, onclick: open, onkeydown: (e) => { if (e.key === "Enter" && e.target === e.currentTarget) open(); } }, pic, h("div", {}, h("b", {}, name), h("small", {}, ...sub)), btn);
  const stop = (fn) => (e) => { e.stopPropagation(); fn(); drawHits(); };
  box.replaceChildren(
    h("h3", {}, t`Twoje mody${F.mine.length ? ` (${F.mine.length})` : ""}`),
    ...(mine.length ? mine.map((m) => line(thumb(m), m.name, [on(m.id) ? t("włączony") : t("wyłączony"), m.author ? " · " + m.author : ""], () => { closeHits(); S.q = ""; S.filter = "all"; go("mods"); pick(m.id); document.querySelector(`.row[data-id="${CSS.escape(m.id)}"]`)?.scrollIntoView({ block: "center" }); },
      m.id === CORE ? null : h("button", { onclick: stop(() => on(m.id) ? disable(m.id) : enable(m.id)) }, on(m.id) ? t("Wyłącz") : t("Włącz")))) : [h("p.dim", {}, t("Nie masz takiego moda."))]),
    h("h3", {}, t("W Warsztacie")),
    ...(F.error ? [h("p.dim", {}, F.error)] : F.text.length < 3 ? [h("p.dim", {}, t("Wpisz co najmniej 3 znaki."))] : !F.shop ? [h("p.dim", {}, t("Szukam…"))] : shop.length
      ? shop.map((i) => line(h("img.thumb", { src: i.img + (i.img.includes("?") ? "&" : "?") + "imw=96&imh=96&ima=fit&impolicy=Letterbox", alt: "", onerror: fallback }), i.name, [badge(i.compat), i.conflicts.length ? t(" · kłóci się z modem, który masz") : t` · ${num(i.subs)} graczy`], () => panelShop(i, true), shopBtn(i)))
      : [h("p.dim", {}, F.shop.length ? t("Wszystkie trafienia już masz.") : t("Nic nie znalazłem. Mody mają zwykle angielskie nazwy."))]),
    F.text.length >= 3 ? h("button.all", { onclick: submitFind }, t`Pokaż wszystkie wyniki dla „${F.text}”`) : "");
}
$("#gq").addEventListener("input", (e) => onFind(e.target.value));
$("#gq").addEventListener("focus", () => { if (F.text && !F.open) { F.open = true; F.mine = findMine(F.text); drawHits(); } });
$("#find").addEventListener("keydown", (e) => {
  if (e.key === "Escape") { e.stopPropagation(); closeHits(); $("#gq").blur(); }
  else if (e.key === "Enter" && e.target.id === "gq") submitFind();
  else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
    const l = [$("#gq"), ...document.querySelectorAll("#hits .hit, #hits .all")], i = l.indexOf(e.target.closest(".hit, .all, input")) + (e.key === "ArrowDown" ? 1 : -1);
    if (l[i]) { e.preventDefault(); l[i].focus(); }
  }
});

// ---------- widok: kontrola ----------
function fixBtn(i) {
  const f = i.fix;
  if (!f) return null;
  const todo = { install: [t("Pobierz"), () => install([f.wid])], activate: [t("Włącz"), () => { enable(f.id); return sort(true); }], disable: [t("Wyłącz mod"), () => disable(f.id)],
    replace: [t("Zamień"), () => replaceMod(S.by[f.id], f)], uninstall: [t("Usuń kopię"), () => uninstall([{ wid: f.wid, name: f.name + t(" (kopia)"), id: "" }])], sort: [t("Sortuj"), () => sort()] }[f.type];
  return h("button", { onclick: act(todo[1]) }, todo[0]);
}
async function fixAll() {
  setActive([...new Set([...S.active, ...S.issues.filter((i) => i.fix?.type === "activate").map((i) => i.fix.id)])]);
  await sort(true);
  const wids = [...new Set(S.issues.filter((i) => i.fix?.type === "install" && GOOD.includes(i.fix.compat?.level)).map((i) => i.fix.wid))];
  if (wids.length) await install(wids);
  else toast(t("Naprawiono to, co dało się naprawić automatycznie."));
}
function viewIssues() {
  const todo = problems();
  const names = { core: t("Gra"), missing: t("Brakujące mody"), dep: t("Brakujące wymagania"), conflict: t("Konflikty"), version: t("Zgodność z wersją gry"), order: t("Kolejność"), dup: t("Podwójne mody"), broken: t("Uszkodzone") };
  const auto = todo.some((i) => i.fix && ["install", "activate", "sort"].includes(i.fix.type));
  return [h("div.bar", {}, h("h1", {}, t("Kontrola")), auto ? h("button.go", { onclick: act(fixAll) }, t("Napraw automatycznie")) : null),
    todo.length ? h("div.stack", {}, Object.entries(names).flatMap(([k, label]) => {
      const l = todo.filter((i) => i.kind === k);
      return l.length ? [h("h2.group", {}, `${label} (${l.length})`, k === "missing" ? h("button.quiet", { onclick: () => setActive(S.active.filter((id) => S.by[id]), t("Usunięto z listy brakujące mody.")) }, t("Usuń wszystkie z listy")) : null), ...l.map((i) => h("div.item." + i.sev, {}, h("i.dot"),
        h("div", {}, i.text, i.more ? h("details", {}, h("summary", {}, t("Pokaż szczegóły")), h("pre", {}, i.more.join("\n"))) : null),
        i.fix?.compat ? badge(i.fix.compat) : null, fixBtn(i)))] : [];
    })) : h("div.empty", {}, S.checked ? t("Nie znalazłem żadnych problemów. Możesz grać.") : t("Sprawdzam mody…"), h("br"), S.checked ? h("button.go", { onclick: play }, t("Graj")) : null)];
}

// ---------- widok: zestawy ----------
function viewSets() {
  const box = h("div.stack", {}, h("div.empty", {}, t("Wczytuję…")));
  const load = (list, name) => { setActive(list, t`Wczytano: ${name}.`); go("mods"); };
  const draw = act(async () => {
    const d = await api("profiles");
    profileList = d.profiles;
    box.replaceChildren(h("h2.group", {}, t("Twoje zestawy")),
      ...(d.profiles.length ? d.profiles.map((p) => h("div.item", {}, h("div", {}, h("b", {}, p.name), h("br"), h("small", {}, `${mody(p.count)} · ${dateTime(p.saved)}`)),
        h("button", { onclick: act(async () => load(await api("profile_load", { name: p.name }), p.name)) }, t("Wczytaj")),
        h("button.quiet", { title: t("Zastąp zestaw obecną listą modów"), onclick: act(async () => { if (await ask(t`Nadpisać zestaw „${p.name}”?`, h("p", {}, t`Zapisze w nim obecną listę: ${mody(S.active.length)}.`), t("Nadpisz"))) { await api("profile_save", { name: p.name, active: S.active }); draw(); } }) }, t("Nadpisz")),
        h("button.quiet.danger", { onclick: act(async () => { if (await ask(t`Usunąć zestaw „${p.name}”?`, h("p", {}, t("Same mody zostaną na dysku.")), t("Usuń"), "danger")) { await api("profile_delete", { name: p.name }); draw(); } }) }, t("Usuń"))))
        : [h("p.dim", {}, t("Zapisz obecną listę jako zestaw, żeby szybko przełączać się między różnymi rozgrywkami."))]),
      h("h2.group", {}, t("Mody z zapisów gry")), h("div.box", {}, saveLines(50)),
      h("h2.group", {}, t("Automatyczne kopie")),
      ...(d.backups.length ? d.backups.map((b) => h("div.item", {}, h("div", {}, dateTime(b.saved), h("br"), h("small", {}, mody(b.count))),
        h("button", { onclick: act(async () => load(await api("backup_load", { file: b.file }), t("kopia z ") + dateTime(b.saved))) }, t("Przywróć"))))
        : [h("p.dim", {}, t("Przed każdym zapisem program robi tu kopię poprzedniej listy."))]));
  });
  draw();
  const file = h("input", { type: "file", accept: ".xml,.rws,.rml,.txt", hidden: true, onchange: act(async (e) => { const f = e.target.files[0]; if (f) load(await api("import_list", { text: await f.text() }), f.name); }) });
  return [h("div.bar", {}, h("h1", {}, t("Zestawy")), file,
    h("button", { onclick: act(async () => { await navigator.clipboard.writeText(await api("share", { active: S.active })); toast(t("Skopiowano listę. Wklej ją znajomemu, a on wczyta ją w RimDecku.")); }) }, t("Kopiuj listę")),
    h("button", { onclick: act(async () => {
      const area = h("textarea", { placeholder: t("Wklej listę od znajomego albo linki do modów, po jednym w wierszu") });
      if (await ask(t("Wczytaj listę"), [area, h("button.quiet", { onclick: () => { $("#dlg").close(); file.click(); } }, t("Wybierz plik zamiast tego"))], t("Wczytaj")) && area.value.trim()) load(await api("import_list", { text: area.value }), t("wklejona lista"));
    }) }, t("Wczytaj listę")),
    h("button.go", { onclick: act(async () => {
      const name = h("input", { type: "text", placeholder: t("np. Średniowiecze"), maxLength: 60 });
      if (await ask(t("Zapisz obecną listę jako zestaw"), name, t("Zapisz zestaw"))) { await api("profile_save", { name: name.value, active: S.active }); draw(); }
    }) }, t("Nowy zestaw"))), box];
}

// ---------- widok: diagnostyka ----------
async function huntDo(call, body) { S.hunt = await api(call, body); render(); bars(); }
const huntStop = (drop) => act(async () => {
  S.active = await api("hunt_stop", { drop });
  S.saved = [...S.active]; S.undo = []; S.hunt = null;
  toast(drop.length ? t("Przywrócono listę bez winowajcy.") : t("Przywrócono Twoją listę modów."));
  await changed();
})();
function huntBox() {
  const s = S.hunt;
  if (!s) return h("div.hunt", {}, h("div.big", {}, t("Znajdź moda, który psuje grę")),
    h("p.dim", {}, t("Program włącza po połowie modów, a Ty tylko mówisz, czy błąd nadal jest. Przy 100 modach wystarcza zwykle około 7 uruchomień gry.")),
    h("ol.dim", {}, h("li", {}, t("Wiesz, jak wywołać błąd, np. pojawia się po wejściu do menu albo w nowej grze.")), h("li", {}, t("Testuj na nowej grze. Nie wczytuj swojej kolonii, bo w trakcie szukania brakuje części modów."))),
    h("div.btns", {}, h("button.go", { onclick: act(async () => { if (!same(S.active, S.saved)) await save(true); await huntDo("hunt_start", { active: S.active }); }) }, t("Zacznij szukanie"))));
  if (s.done) return h("div.hunt", {}, h("div.big", {}, s.left === 1 ? t`Winowajca: ${s.names[0]}` : t`Podejrzane są tylko ${mody(s.left)}`),
    s.left === 1 ? h("p.dim", {}, t("Błąd znika, gdy tego moda nie ma. Jeśli jednak występuje tylko przy dwóch modach naraz, wynik może wskazać jeden z nich."))
      : h("p", {}, s.names.join(", ") + t(". Wymagają siebie nawzajem, więc nie da się ich sprawdzić osobno.")),
    h("div.btns", {}, h("button.go", { onclick: () => huntStop(s.ids) }, t("Przywróć listę bez ") + (s.left === 1 ? t("niego") : t("nich"))), h("button", { onclick: () => huntStop([]) }, t("Przywróć całą listę"))));
  return h("div.hunt", {}, h("div.big", {}, t`Krok ${s.step}: zostało ${plural(s.left, t("podejrzany"), t("podejrzanych"), t("podejrzanych"))}`),
    h("p", {}, t`Włączyłem na próbę ${mody(s.testing)}. Uruchom grę, sprawdź, czy błąd występuje, i zamknij ją.`),
    h("div.btns", {}, h("button.go", { onclick: play }, t("Uruchom grę")), h("button", { onclick: act(() => huntDo("hunt_answer", { broken: true })) }, t("Błąd nadal jest")),
      h("button", { onclick: act(() => huntDo("hunt_answer", { broken: false })) }, t("Błędu nie ma")), h("button.quiet", { onclick: () => huntStop([]) }, t("Przerwij i przywróć listę"))),
    h("details.dim", {}, h("summary", {}, t("Pokaż podejrzanych")), h("p", {}, s.names.join(", "))));
}
let logData = null;
function viewDiag() {
  const box = h("div.stack", {});
  const draw = () => {
    const d = logData;
    if (!d) return box.replaceChildren(h("p.dim", {}, t("Czytam log gry…")));
    box.replaceChildren(h("h2.group", {}, t("Błędy z ostatniej gry"), h("button.quiet", { onclick: () => { logData = null; render(); } }, t("Odśwież"))),
      h("p.dim", {}, d.time ? t`${dateTime(d.time)}. Mody są dopasowane na podstawie śladu błędu, więc traktuj je jako podejrzanych.` : t("Gra nie zapisała jeszcze logu.")),
      ...d.errors.map((e) => h("div.item." + (e.mods.length ? "error" : "warn"), {}, h("i.dot"), h("div", {}, e.text,
        e.mods.length ? h("p", {}, h("small", {}, t("Podejrzane mody: ")), h("b", {}, e.mods.slice(0, 5).join(", "))) : null,
        e.stack ? h("details", {}, h("summary", {}, t("Ślad błędu")), h("pre", {}, e.stack)) : null), e.count > 1 ? h("span.dim", {}, e.count + "×") : null)),
      d.time && !d.errors.length ? h("div.empty", {}, t("W ostatniej grze nie było błędów.")) : "");
  };
  draw();
  if (!logData) api("log").then((d) => { logData = d; draw(); }).catch((e) => toast(e.message, true));
  return [h("div.bar", {}, h("h1", {}, t("Diagnostyka"))), huntBox(), box];
}

// ---------- całość ----------
const VIEWS = { start: viewStart, mods: viewMods, shop: viewShop, issues: viewIssues, sets: viewSets, diag: viewDiag };
function render() {
  const v = $("#view"), scroll = [...v.querySelectorAll(".list")].map((l) => l.scrollTop), top = v.scrollTop;
  const f = document.activeElement, keep = f && v.contains(f) && f.id ? [f.id, f.selectionStart, f.value] : null;
  v.classList.toggle("fill", S.view === "mods");
  v.replaceChildren(...VIEWS[S.view]().flat().filter(Boolean));
  v.querySelectorAll(".list").forEach((l, i) => { l.scrollTop = scroll[i] || 0; });
  v.scrollTop = top;
  const e = keep && document.getElementById(keep[0]);
  if (e) { e.value = keep[2]; e.focus(); e.setSelectionRange?.(keep[1], keep[1]); }
}
function go(view) {
  S.view = view; S.sel.clear();
  closePanel(); $("#menu").hidden = true;
  $("#view").replaceChildren();
  render(); bars();
}
function theme(name) {
  document.documentElement.dataset.theme = name;
  $("#themes").replaceChildren(...THEMES.map(([id, label, color]) => h("button" + (id === name ? ".on" : ""), { title: t("Motyw: ") + label, "aria-label": label, style: "background:" + color,
    onclick: () => { theme(id); S.set.theme = id; api("settings", { change: { theme: id } }).catch(() => {}); } })));
}
function languages() {
  $("#langs").replaceChildren(...[["pl", "Polski"], ["en", "English"]].map(([id, label]) => h("button" + (id === LANG ? ".on" : ""), { title: label, "aria-label": label, lang: id,
    onclick: act(async () => {
      if (id === LANG) return;
      if (!same(S.active, S.saved)) throw new Error(t("Najpierw zapisz albo cofnij zmiany na liście modów."));
      await api("settings", { change: { lang: id } });
      location.reload();
    }) }, id.toUpperCase())));
}
async function waitDb() {
  for (;;) {
    const d = await api("status");
    dbLine(d);
    if (d.dbState !== "work") { await reload(true); return d.dbState; }
    await sleep(600);
  }
}
$("#refresh-db").onclick = act(async () => { await api("refresh_db"); await sleep(300); if (await waitDb() === "ready") toast(t("Baza zgodności jest aktualna.")); });
document.addEventListener("click", (e) => { if (!e.target.closest("#menu")) $("#menu").hidden = true;
  if (e.target.isConnected && !e.target.closest("#find,dialog,#panel")) closeHits();
  if (jobsOpen && e.target.isConnected && !e.target.closest("#jobs,#dl,dialog")) toggleJobs(false);
});
$("#dl").onclick = () => toggleJobs(!jobsOpen);
document.addEventListener("contextmenu", (e) => { if (!e.target.closest("input,textarea,.row,.desc,pre")) e.preventDefault(); });
document.addEventListener("keydown", act(async (e) => {
  const typing = e.target.closest("input,textarea,select"), k = e.key.toLowerCase();
  if ($("#dlg").open || $("#zoom").open) return;
  if (e.ctrlKey && k === "s") { e.preventDefault(); if (!same(S.active, S.saved)) await save(); }
  else if (e.ctrlKey && (k === "k" || k === "f")) { e.preventDefault(); const f = (k === "f" && $("#q")) || $("#gq"); f.focus(); f.select(); }
  else if (typing) return;
  else if (e.ctrlKey && k === "z") { e.preventDefault(); undo(); }
  else if (e.ctrlKey && k === "a" && S.view === "mods") { e.preventDefault(); const l = S.last && !on(S.last) ? visible.filter((i) => !on(i)) : visible.filter(on); S.sel = new Set(l); render(); panelMany(); }
  else if (k === "delete" && S.sel.size) disable(...S.sel);
  else if (k === "escape") { if (jobsOpen) return toggleJobs(false); $("#menu").hidden = true; S.sel.clear(); closePanel(); render(); }
}));
// Po powrocie do okna sprawdzamy, czy na dysku przybyło lub ubyło modów (np. po subskrypcji w Steamie).
let lastFocus = 0;
window.addEventListener("focus", act(async () => {
  if (polling || !sig || Date.now() - lastFocus < 4000) return;
  lastFocus = Date.now();
  const d = await api("state");
  if (d.mods.map((m) => m.path).join() !== sig) { await reload(true); toast(t("Wykryłem zmiany w folderze modów.")); }
  else if (!S.hunt && !same(d.active, S.saved)) {  // listę zmieniła sama gra
    if (same(S.active, S.saved)) await reload();
    else { S.lost = d.lost; bars(); }
  }
}));
// Upuszczenie pliku albo linku na okno nie może otworzyć w nim obcej strony.
for (const kind of ["dragover", "drop"]) window.addEventListener(kind, (e) => { if (!e.target.closest?.("input,textarea")) e.preventDefault(); });
document.documentElement.lang = LANG;
for (const e of document.querySelectorAll("[title],[placeholder],[aria-label],[data-t]")) {
  for (const a of ["title", "placeholder", "aria-label"]) if (e.hasAttribute(a)) e.setAttribute(a, t(e.getAttribute(a)));
  if ("t" in e.dataset) e.textContent = t(e.textContent);
}
languages();
theme("piasek");
act(async () => {
  S.set = await api("settings");
  theme(S.set.theme || "piasek");
  S.hunt = await api("hunt");
  bars();
  await reload();
  await waitDb();
})();
