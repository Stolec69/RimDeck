"""RimDeck: menedżer modów do RimWorlda. Uruchom: python app.py"""
import hmac
import json
import os
import re
import secrets
import socket
import subprocess
import sys
import threading
import traceback
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import core
from core import T
from steam_worker import Steam, worker_main
from workshop import Workshop

UI = core.UI
TYPES = {".html": "text/html", ".css": "text/css", ".js": "text/javascript", ".png": "image/png", ".jpg": "image/jpeg", ".svg": "image/svg+xml", ".ico": "image/x-icon"}


class Api:
    """Każda metoda bez podkreślenia jest dostępna dla interfejsu jako POST /api/<nazwa>."""

    def __init__(self):
        self._game, self._workshop_dir = core.find_game()
        self._ver, self._full = core.game_version(self._game)
        self._ws = Workshop(self._ver)
        self._steam = Steam(self._game) if self._game else None
        self._mods, self._broken, self._by_id = [], [], {}
        self._scan()
        threading.Thread(target=self._ws.load, daemon=True).start()

    def _scan(self):
        if self._game:
            self._mods, self._broken = core.scan(self._game, self._workshop_dir, self._ver)
        self._by_id = {m["id"]: m for m in self._mods if not m["dup"]}

    def _compat(self, m):
        if m["src"] == "dlc":
            return {"level": "ok", "why": T("Oficjalna część gry.")}
        return self._ws.compat(m["wid"], m["versions"])

    def _have(self):
        return {m["wid"] for m in self._mods if m["wid"]}, {m["pid"] for m in self._mods}

    # ---------- moje mody ----------
    def state(self):
        self._scan()
        keys = ("id", "pid", "name", "author", "desc", "versions", "src", "wid", "path", "dup", "time")
        return {"game": str(self._game or ""), "version": self._ver, "full": self._full, "db": self._ws.status, "dbState": self._ws.state, "dbTime": self._ws.db_time(),
                "mods": [{**{k: m[k] for k in keys}, "img": bool(m["preview"]), "deps": [d["name"] for d in m["deps"]], "compat": self._compat(m)} for m in self._mods],
                "broken": self._broken, "active": core.read_active(), "lost": self._lost()}

    def status(self):
        return {"db": self._ws.status, "dbState": self._ws.state, "dbTime": self._ws.db_time()}

    def check(self, active):
        """Lista problemów; każdy ma gotową propozycję naprawy."""
        by_id, ws, out = self._by_id, self._ws, []
        on = {core.base_id(a) for a in active}
        installed = {}
        for m in self._mods:
            installed.setdefault(m["pid"], m["id"])

        def add(sev, kind, mod, text, fix=None):
            out.append({"sev": sev, "kind": kind, "id": mod, "text": text, "fix": fix})

        missing = [a for a in active if a not in by_id]
        ws.refresh_live([w for a in missing for w in ws.by_pid.get(core.base_id(a), [])])
        for a in missing:
            wid = ws.find_by_pid(a)
            c = ws.compat(wid, ws.versions(wid)) if wid else None
            add("error", "missing", a, T("{name}: nie ma go na dysku.", name=ws.name(wid) if wid else a),
                {"type": "install", "wid": wid, "name": ws.name(wid), "compat": c} if wid else None)
        seen_dep, pairs = set(), set()
        for a in active:
            m = by_id.get(a)
            if not m:
                continue
            for d in m["deps"]:
                options = [d["id"], *d["alt"]]
                if any(x in on for x in options) or (a, d["id"]) in seen_dep:
                    continue
                seen_dep.add((a, d["id"]))
                have = next((installed[x] for x in options if x in installed), None)
                if have:
                    add("error", "dep", a, T("{name} wymaga: {dep}. Masz go, ale jest wyłączony.", name=m["name"], dep=d["name"]), {"type": "activate", "id": have, "name": d["name"]})
                else:
                    wid = ws.find_by_pid(d["id"]) or d["wid"]
                    add("error", "dep", a, T("{name} wymaga: {dep}. Nie masz go.", name=m["name"], dep=d["name"]),
                        {"type": "install", "wid": wid, "name": d["name"], "compat": ws.compat(wid, ws.versions(wid))} if wid else None)
            bad = set(m["inc"]) | {x.lower() for x in (ws.rules.get(m["pid"]) or {}).get("incompatibleWith") or {}}
            for x in bad & on:
                pair = frozenset((m["pid"], x))
                if len(pair) == 2 and pair not in pairs:
                    pairs.add(pair)
                    other = next((by_id[i] for i in active if i in by_id and core.base_id(i) == x), None)
                    add("error", "conflict", a, T("{name} nie działa razem z: {other}.", name=m["name"], other=other["name"] if other else x), {"type": "disable", "id": a})
            c = self._compat(m)
            if c["level"] == "replace":
                add("error", "version", a, f"{m['name']}: {c['why']}", {"type": "replace", "id": a, "wid": c["wid"], "name": c["name"]})
            elif c["level"] == "bad":
                add("error", "version", a, f"{m['name']}: {c['why']}", {"type": "disable", "id": a})
            elif c["level"] in ("risky", "unknown"):
                add("warn", "version", a, f"{m['name']}: {c['why']}")
        wrong = core.order_problems(active, by_id, ws.rules)
        if wrong:
            nm = lambda i: by_id[i]["name"] if i in by_id else i
            lines = [T("{a} powinien być przed: {b}", a=nm(x), b=nm(y)) for x, y in wrong]
            add("error", "order", "", T("Zła kolejność ładowania ({n}).", n=len(wrong)), {"type": "sort"})
            out[-1]["more"] = lines[:40]
        if core.CORE not in active:
            add("error", "core", core.CORE, T("Na liście nie ma RimWorlda (Core)."), {"type": "activate", "id": core.CORE})
        for m in self._mods:
            if m["dup"]:
                add("warn", "dup", "", T("Masz dwie kopie moda {name}. Gra użyje tylko jednej.", name=m["name"]),
                    {"type": "uninstall", "wid": m["wid"], "name": m["name"]} if m["src"] == "workshop" else None)
        for b in self._broken:
            add("warn", "broken", "", T("Uszkodzony mod w {path}: {error}", path=b["path"], error=b["error"]))
        return out

    def sort(self, active):
        order, skipped = core.sort_mods(active, self._by_id, self._ws.rules)
        nm = lambda i: self._by_id[i]["name"] if i in self._by_id else i
        return {"active": order, "skipped": [T("{a} przed {b}", a=nm(a), b=nm(b)) for a, b in skipped]}

    def save(self, active):
        self._write(active)
        self._last_file().write_text(json.dumps(active), encoding="utf-8")
        return {"running": self._running()}

    def _write(self, active):
        core.write_active(active, version=core.game_version(self._game)[1])  # czytane na nowo, bo Steam mógł zaktualizować grę

    def _last_file(self):
        return core.DATA / "ostatnia.json"

    def _lost(self):
        """Ostatnio zapisana lista, jeśli gra sama wyłączyła z niej mody (np. po awarii przy starcie)."""
        p = self._last_file()
        if not p.exists() or self._hunt_file().exists():
            return None
        last, now = json.loads(p.read_text(encoding="utf-8")), set(core.read_active())
        gone = [a for a in last if a in self._by_id and a not in now]
        return {"active": last, "count": len(gone)} if gone else None

    def keep_list(self):
        self._last_file().unlink(missing_ok=True)

    @staticmethod
    def _running():
        tasklist = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32/tasklist.exe"  # pełna ścieżka: obok programu mógłby leżeć podstawiony plik
        r = subprocess.run([str(tasklist), "/fo", "csv", "/nh"], capture_output=True, text=True, errors="replace", creationflags=subprocess.CREATE_NO_WINDOW)
        return bool(re.search(r'^"RimWorld(Win64)?\.exe"', r.stdout, re.M | re.I))

    # ---------- warsztat ----------
    def browse(self, text="", sort="trend", page=1, compat=True, active=()):
        res = self._ws.browse(text.strip(), sort, page, compat)
        return {**res, "items": self._enrich(res["items"], active)}

    def _enrich(self, raw, active):
        wids, pids = self._have()
        items = []
        for it in raw:
            m = self._ws.db["warsztat"].get(it["wid"])
            pid = m[0] if m else ""
            need = [d for d in (m[3] if m else []) if d != it["wid"]]
            items.append({**it, "pid": pid, "compat": self._ws.compat(it["wid"], it["versions"]), "installed": it["wid"] in wids,
                          "same": pid in pids and it["wid"] not in wids, "conflicts": self._ws.conflicts(it["wid"], pid, self._by_id, active),
                          "needs": [{"name": "DLC " + core_dlc, "have": f"{core.CORE}.{core_dlc.lower()}" in pids, "dlc": True} if (core_dlc := DLC_NAMES.get(d))
                                    else {"name": self._ws.name(d), "have": d in wids or (self._ws.db["warsztat"].get(d) or [None])[0] in pids} for d in need]})
        return items

    def collections(self, text="", page=1):
        return self._ws.browse(text.strip(), "textsearch" if text.strip() else "trend", page, False, "collections")

    def lookup(self, wid, active=()):
        """Wklejony link: pojedynczy mod albo cała kolekcja."""
        hit = re.search(r"[0-9]{6,20}", str(wid))
        if not hit:
            raise ValueError(T("W tym linku nie ma numeru moda."))
        wid = hit[0]
        kids = self._ws.collection(wid)
        head = self._ws.details([wid]).get(wid)
        if not head:
            raise RuntimeError(T("Nie znalazłem takiego moda ani kolekcji."))
        return {"title": head["title"], "collection": bool(kids), "wid": wid, "items": self._enrich(self._ws.items(kids or [wid]), active)}

    def saved_items(self, active=()):
        fav = core.settings().get("fav") or []
        return self._enrich(self._ws.items(fav), active) if fav else []

    def updates(self):
        """Kiedy autorzy ostatnio aktualizowali zainstalowane mody."""
        wids = [m["wid"] for m in self._mods if m["wid"]]
        return {w: d.get("time_updated", 0) for w, d in self._ws.details(wids).items()} if wids else {}

    def sizes(self):
        out = {}
        for m in self._mods:
            if m["src"] != "dlc":
                out[m["path"]] = sum(f.stat().st_size for f in Path(m["path"]).rglob("*") if f.is_file())
        return out

    def details(self, wid):
        d = self._ws.details([str(wid)]).get(str(wid))
        if not d:
            raise RuntimeError(T("Steam nie zwrócił danych tego moda."))
        text = re.sub(r"\[img[^\]]*\].*?\[/img\]", "", d.get("description", ""), flags=re.S | re.I)
        text = re.sub(r"\[/?[a-z0-9*]+(=[^\]]*)?\]", "", text, flags=re.I)
        return {"desc": re.sub(r"\n{3,}", "\n\n", text).strip()[:8000]}

    def plan(self, wids):
        """Co dokładnie zostanie pobrane, zanim użytkownik potwierdzi."""
        wids = [w for w in map(str, wids) if core.is_wid(w)]
        self._ws.refresh_live(wids)
        have_w, have_p = self._have()
        ids, dlc = self._ws.plan_install(wids, have_w, have_p)
        self._ws.refresh_live(ids)
        owned = {p.rsplit(".", 1)[-1] for p in have_p if p.startswith(core.CORE + ".")}
        return {"items": [{"wid": w, "name": self._ws.name(w), "extra": w not in wids, "compat": self._ws.compat(w, self._ws.versions(w))} for w in ids],
                "dlc": [d for d in dlc if d.lower() not in owned]}

    def install(self, wids, names=None):
        self._need_steam().send("install", [w for w in map(str, wids) if core.is_wid(w)], names)

    def remove(self, wids, names=None):
        self._need_steam().send("remove", [w for w in map(str, wids) if core.is_wid(w)], names)

    def _need_steam(self):
        if not self._steam:
            raise RuntimeError(T("Nie znalazłem RimWorlda w bibliotekach Steama."))
        return self._steam

    def jobs(self, clear=False):
        if not self._steam:
            return {"jobs": [], "error": ""}
        jobs, err = list(self._steam.jobs.values()), self._steam.error
        if clear:
            self._steam.jobs = {k: j for k, j in self._steam.jobs.items() if j["status"] == "work"}
            self._steam.error = ""
        return {"jobs": jobs, "error": err}

    def refresh_db(self):
        self._ws.cache.clear()
        self._ws.state = "work"
        threading.Thread(target=self._ws.load, args=(True,), daemon=True).start()

    # ---------- zestawy, log, system ----------
    def profiles(self):
        return {"profiles": core.profiles(), "backups": core.backups()}

    def profile_save(self, name, active):
        core.profile_save(name, active)

    def profile_load(self, name):
        return core.profile_load(name)

    def profile_delete(self, name):
        core.profile_delete(name)

    def backup_load(self, file):
        return core.backup_load(file)

    def import_list(self, text):
        ids, wids = core.parse_list(text)
        ids += [m[0] for w in wids if (m := self._ws.db["warsztat"].get(w)) and m[0]]
        if not ids:
            raise ValueError(T("Nie znalazłem w tym pliku listy modów."))
        return list(dict.fromkeys(ids if core.CORE in ids else [core.CORE, *ids]))

    def settings(self, change=None):
        return core.settings(change)

    def saves(self, active):
        on, out = {core.base_id(a) for a in active}, []
        have = {m["pid"] for m in self._mods}
        for s in core.saves():
            ids = [core.base_id(i) for i in s.pop("ids")]
            names = s.pop("names")
            s["missing"] = [names.get(i, i) for i in ids if i not in have]
            s.update(count=len(ids), same=set(ids) == on, old=bool(self._ver) and not s["version"].startswith(self._ver + "."))
            out.append(s)
        return out

    def save_mods(self, file):
        return next(s["ids"] for s in core.saves() if s["file"] == file)

    def share(self, active):
        lines = [T("Lista modów RimWorld {ver}", ver=self._ver)]
        for a in active:
            m = self._by_id.get(a)
            if m and m["src"] == "dlc":
                lines.append(a)
            else:
                wid = (m and m["wid"]) or next(iter(self._ws.by_pid.get(core.base_id(a), [])), "")
                lines.append(f"{core.base_id(a)} | {m['name'] if m else self._ws.name(wid)} | https://steamcommunity.com/sharedfiles/filedetails/?id={wid}" if wid else a)
        return "\n".join(lines)

    # ---------- szukanie winowajcy ----------
    def _hunt_file(self):
        return core.DATA / "szukanie.json"

    def hunt(self):
        p = self._hunt_file()
        return self._hunt_view(json.loads(p.read_text(encoding="utf-8"))) if p.exists() else None

    def _hunt_view(self, s):
        nm = lambda a: self._by_id[a]["name"] if a in self._by_id else a
        return {"step": s["step"], "left": len(s["suspects"]), "done": s["done"], "testing": len(s["test"]), "names": [nm(a) for a in s["suspects"]], "ids": s["suspects"]}

    def _hunt_put(self, s):
        self._write(s["test"])
        self._hunt_file().write_text(json.dumps(s), encoding="utf-8")
        return self._hunt_view(s)

    def hunt_start(self, active):
        active = [a for a in active if a in self._by_id]
        suspects = [a for a in active if self._by_id[a]["src"] != "dlc"]
        if len(suspects) < 2:
            raise ValueError(T("Do szukania potrzebne są co najmniej dwa włączone mody."))
        return self._hunt_put(core.hunt_step({"original": active, "suspects": suspects, "test": active, "step": 1, "done": False}, self._by_id))

    def hunt_answer(self, broken):
        s = json.loads(self._hunt_file().read_text(encoding="utf-8"))
        return self._hunt_put(core.hunt_step(s, self._by_id, bool(broken)))

    def hunt_stop(self, drop=()):
        """Przywraca pierwotną listę, opcjonalnie bez znalezionego moda."""
        s = json.loads(self._hunt_file().read_text(encoding="utf-8"))
        active = [a for a in s["original"] if a not in drop]
        self.save(active)
        self._hunt_file().unlink()
        return active

    def log(self):
        return core.read_log(self._mods)

    def open(self, what, value=""):
        if what == "play":
            full = core.game_version(self._game)[1]
            if full and core.config_version() != full:  # inaczej gra wyzeruje listę modów
                self._write(core.read_active())
            os.startfile(f"steam://rungameid/{core.APPID}")
        elif what == "workshop" and core.is_wid(value):
            webbrowser.open(f"https://steamcommunity.com/sharedfiles/filedetails/?id={value}")
        elif what == "folder" and value in self._by_id:
            os.startfile(os.path.join(self._by_id[value]["path"], ""))  # ukośnik na końcu: zawsze folder, nigdy plik


from workshop import DLC as DLC_NAMES  # noqa: E402


MAX_BODY = 64_000_000


class Server(ThreadingHTTPServer):
    allow_reuse_address = False  # w Windowsie "reuse" pozwala innemu programowi przejąć ten sam port
    daemon_threads = True

    def server_bind(self):
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def make_server(api, token, port=0):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, body, ctype="application/json"):
            self.send_response(code)
            self.send_header("Content-Type", ctype + ("; charset=utf-8" if ctype.startswith(("text", "application")) else ""))
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
            self.send_header("Cache-Control", "no-store")
            if ctype == "text/html":
                self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'; img-src 'self' https://*.steamusercontent.com https://*.steamstatic.com; style-src 'self' 'unsafe-inline'")
                self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            self.wfile.write(body)

        def _token_ok(self, given):
            return hmac.compare_digest((given or "").encode(), token.encode())

        def _host_ok(self):  # chroni przed stronami WWW, które próbowałyby sterować programem
            return self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"

        def do_GET(self):
            u = urlparse(self.path)
            if not self._host_ok():
                return self._send(403, b"")
            if u.path == "/preview":
                q = parse_qs(u.query)
                m = api._by_id.get(q.get("id", [""])[0])
                if self._token_ok(q.get("t", [""])[0]) and m and m["preview"]:
                    return self._send(200, Path(m["preview"]).read_bytes(), "image/png")
                return self._send(404, b"")
            if u.path == "/lang.js":
                return self._send(200, f"const LANG = {json.dumps(core.lang())}, DICT = {json.dumps(core.words())};".encode(), "text/javascript")
            f = UI / ("index.html" if u.path == "/" else u.path.lstrip("/"))
            if f.parent == UI and f.is_file():
                return self._send(200, f.read_bytes(), TYPES.get(f.suffix, "application/octet-stream"))
            self._send(404, b"")

        def do_POST(self):
            if not self._host_ok() or not self._token_ok(self.headers.get("X-Token")):
                return self._send(403, b"{}")
            name = self.path.removeprefix("/api/")
            fn = None if name.startswith("_") else getattr(api, name, None)
            if not callable(fn):
                return self._send(404, b"{}")
            try:
                size = int(self.headers.get("Content-Length") or 0)
                if not 0 <= size <= MAX_BODY:
                    raise ValueError(T("Ten plik jest za duży."))
                body = json.loads(self.rfile.read(size) or b"{}")
                out, code = {"ok": fn(**body)}, 200
            except Exception as e:
                traceback.print_exc()
                out, code = {"error": str(e) or type(e).__name__}, 200
            self._send(code, json.dumps(out, ensure_ascii=False).encode())

    return Server(("127.0.0.1", port), Handler)


def main():
    if "--steam-worker" in sys.argv:
        return worker_main()
    if sys.stderr is None:  # program okienkowy nie ma konsoli
        core.DATA.mkdir(parents=True, exist_ok=True)
        sys.stderr = sys.stdout = open(core.DATA / "rimdeck.log", "w", encoding="utf-8", buffering=1)
    dev = "--dev" in sys.argv  # tylko serwer, do podglądu w przeglądarce
    token = secrets.token_urlsafe(24)
    server = make_server(Api(), token, 8765 if dev else 0)
    url = f"http://127.0.0.1:{server.server_port}/#{token}"
    if dev:
        print(url, flush=True)
        return server.serve_forever()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    import webview
    webview.create_window("RimDeck " + core.VERSION, url, width=1360, height=860, min_size=(980, 620), background_color="#11151a")
    webview.start()


if __name__ == "__main__":
    main()
