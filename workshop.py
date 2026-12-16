"""Warsztat Steam i bazy społeczności: wyszukiwanie, zgodność, zależności."""
import json
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib

from core import APPID, DATA, VERSION, T, base_id, is_wid

RAW = "https://raw.githubusercontent.com/"
SOURCES = {  # plik: (adres, ile dni jest świeży)
    "zamienniki": (RAW + "emipa606/UseThisInstead/main/replacements.json.gz", 1),
    "dzialajace": (RAW + "emipa606/NoVersionWarning/main/MODS.md", 1),
    "reguly": (RAW + "RimSort/Community-Rules-Database/main/communityRules.json", 1),
    "warsztat": (RAW + "RimSort/Steam-Workshop-Database/main/steamDB.json", 7),
}
DLC = {"1149640": "Royalty", "1392840": "Ideology", "1826140": "Biotech", "2380740": "Anomaly", "3022790": "Odyssey"}
SORTS = {"trend", "totaluniquesubscribers", "mostrecent", "lastupdated", "textsearch"}


MAX_BYTES = 300_000_000  # największa baza ma dziś kilkadziesiąt MB


class _HttpsOnly(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not newurl.lower().startswith("https://"):
            raise urllib.error.URLError("przekierowanie na nieszyfrowany adres")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_OPENER = urllib.request.build_opener(_HttpsOnly)


def gunzip(b):
    """Rozpakowuje z limitem, żeby mały plik nie mógł zapchać całej pamięci."""
    d = zlib.decompressobj(31)
    out = d.decompress(b, MAX_BYTES)
    if d.unconsumed_tail:
        raise RuntimeError(T("Odpowiedź serwera jest za duża."))
    return out


def fetch(url, data=None, timeout=60):
    req = urllib.request.Request(url, data=data, headers={"User-Agent": "RimDeck/" + VERSION, "Accept-Encoding": "gzip"})
    try:
        with _OPENER.open(req, timeout=timeout) as r:
            body = r.read(MAX_BYTES + 1)
            if len(body) > MAX_BYTES:
                raise RuntimeError(T("Odpowiedź serwera jest za duża."))
            return gunzip(body) if r.headers.get("Content-Encoding") == "gzip" else body
    except urllib.error.HTTPError as e:
        raise RuntimeError(T("Steam prosi o chwilę przerwy. Spróbuj za minutę.") if e.code == 429 else T("Serwer odpowiedział błędem {code}. Spróbuj później.", code=e.code)) from e
    except (urllib.error.URLError, TimeoutError) as e:
        raise RuntimeError(T("Brak połączenia z internetem albo serwer nie odpowiada.")) from e


# Każda funkcja skraca surowe dane do tego, czego program potrzebuje.
def _slim_zamienniki(b):
    b = gunzip(b) if b[:2] == b"\x1f\x8b" else b
    return {r["oldWorkshopId"]: {"wid": r["newWorkshopId"], "name": r["newName"], "pid": (r.get("newPackageId") or "").lower(),
                                 "versions": r.get("newVersions") or []} for r in json.loads(b)["rules"] if is_wid(r["newWorkshopId"])}


def _slim_dzialajace(b):
    out, ver = {}, None
    for line in b.decode("utf-8", "replace").splitlines():
        if line.startswith("## "):
            ver = line[3:].strip()
        elif ver and (m := re.search(r"\?id=(\d+)\)\s*$", line)):
            out.setdefault(ver, []).append(m[1])
    return out


def _slim_reguly(b):
    return {k.lower(): v for k, v in json.loads(b)["rules"].items()}


def _slim_warsztat(b):
    out = {}
    for wid, m in json.loads(b)["database"].items():
        vers = {str(v) for v in m.get("gameVersions") or []} if isinstance(m.get("gameVersions"), list) else set()
        vers |= {t["tag"] for t in m.get("tags") or [] if re.fullmatch(r"\d\.\d+", t.get("tag", ""))}
        name = m.get("steamName") or m.get("name")
        if name:
            out[wid] = [(m.get("packageId") or "").lower(), name, sorted(vers), list(m.get("dependencies") or {})]
    return out


class Workshop:
    def __init__(self, ver):
        self.ver = ver
        self.db = {k: {} for k in SOURCES}
        self.by_pid = {}
        self.live = {}      # wid -> (czas, wersje z tagów Steama, nazwa, subskrypcje)
        self.cache = {}     # wyniki wyszukiwania na 5 minut
        self.status, self.state = T("Wczytuję bazę zgodności…"), "work"  # state: work, ready, error
        self.lock = threading.Lock()

    # ---------- bazy ----------
    def load(self, force=False):
        folder = DATA / "baza"
        folder.mkdir(parents=True, exist_ok=True)
        failed = []
        for n, (name, (url, days)) in enumerate(SOURCES.items(), 1):
            path = folder / (name + ".json")
            fresh = path.exists() and time.time() - path.stat().st_mtime < days * 86400
            if force or not fresh:
                self.status = T("Pobieram bazę zgodności ({n} z {all})…", n=n, all=len(SOURCES))
                try:
                    slim = globals()["_slim_" + name](fetch(url, timeout=180))
                    if not slim:
                        raise ValueError("pusta baza")
                    tmp = path.with_suffix(".tmp")
                    tmp.write_text(json.dumps(slim, ensure_ascii=False), encoding="utf-8")
                    tmp.replace(path)
                except Exception as e:  # brak sieci nie może zablokować programu, zostaje starsza baza
                    print(name, repr(e), file=sys.stderr)
                    failed.append(name)
            if path.exists():
                self.db[name] = json.loads(path.read_text(encoding="utf-8"))
        by_pid = {}
        for wid, m in self.db["warsztat"].items():
            by_pid.setdefault(m[0], []).append(wid)
        by_pid.pop("", None)
        self.by_pid = by_pid
        self.status = T("Nie udało się odświeżyć bazy. Używam starszej.") if failed else ""
        self.state = "error" if failed else "ready"

    @property
    def rules(self):
        return self.db["reguly"]

    def db_time(self):
        p = DATA / "baza/zamienniki.json"
        return int(p.stat().st_mtime) if p.exists() else 0

    # ---------- zgodność ----------
    def versions(self, wid):
        if wid in self.live:
            return self.live[wid][1]
        m = self.db["warsztat"].get(wid)
        return m[2] if m else []

    def compat(self, wid, versions):
        v = self.ver
        nums = sorted((tuple(map(int, x.split("."))) for x in versions if re.fullmatch(r"[0-9]{1,4}\.[0-9]{1,4}", x)))
        last = ".".join(map(str, nums[-1])) if nums else ""
        rep = self.db["zamienniki"].get(wid)
        if v in versions:
            return {"level": "ok", "why": T("Autor oznaczył zgodność z {v}.", v=v)}
        if wid in self.db["dzialajace"].get(v, ()):
            return {"level": "likely", "why": T("Bez oznaczenia {v}, ale społeczność zgłasza, że działa.", v=v)}
        if rep and v in rep["versions"] and rep["wid"] != wid:
            return {"level": "replace", "why": T("Stara wersja. Jest zamiennik zgodny z {v}: {name}.", v=v, name=rep["name"]),
                    "wid": rep["wid"], "name": rep["name"]}
        if not nums:
            return {"level": "unknown", "why": T("Mod nie podaje obsługiwanych wersji gry.")}
        major, minor = map(int, v.split(".")) if v else (0, 0)
        if nums[-1] == (major, minor - 1):
            return {"level": "risky", "why": T("Ostatnia oznaczona wersja to {last}. Może działać, ale autor tego nie potwierdził.", last=last)}
        return {"level": "bad", "why": T("Ostatnia oznaczona wersja to {last}. Raczej nie zadziała na {v}.", last=last, v=v)}

    def find_by_pid(self, pid):
        """Najlepszy mod z Warsztatu o danym packageId (najpierw zgodne z grą)."""
        rank = {"ok": 0, "likely": 1, "replace": 2, "risky": 3, "unknown": 4, "bad": 5}
        wids = self.by_pid.get(base_id(pid), [])
        self.refresh_live(wids)
        # przy remisie wygrywa popularniejszy wpis, czyli oryginał, a nie czyjaś kopia
        best = min(wids, key=lambda w: (rank[self.compat(w, self.versions(w))["level"]], -self.live.get(w, (0, 0, "", 0))[3], int(w)), default=None)
        if best:
            c = self.compat(best, self.versions(best))
            if c["level"] == "replace":
                self.refresh_live([c["wid"]])
                return c["wid"]
        return best

    def name(self, wid):
        m = self.db["warsztat"].get(wid)
        return self.live[wid][2] if wid in self.live else m[1] if m else wid

    def conflicts(self, wid, pid, by_id, active):
        """Z czym z aktywnej listy gryzie się ten mod."""
        pid, out = base_id(pid or ""), []
        mine = {x.lower() for x in (self.rules.get(pid) or {}).get("incompatibleWith") or {}}
        for a in active:
            m, b = by_id.get(a), base_id(a)
            if not m or not pid or b == pid:
                continue
            theirs = {x.lower() for x in (self.rules.get(b) or {}).get("incompatibleWith") or {}}
            if b in mine or pid in theirs or pid in m["inc"]:
                out.append(m["name"])
        return out

    def plan_install(self, wids, have_wids, have_pids):
        """Mody do pobrania razem z brakującymi wymaganymi modami."""
        plan, dlc, queue, wanted = [], set(), list(wids), set(wids)
        while queue:
            w = queue.pop(0)
            if w in plan:
                continue
            m = self.db["warsztat"].get(w)
            if w not in wanted:
                if w in have_wids or (m and m[0] in have_pids):
                    continue
                c = self.compat(w, self.versions(w))
                if c["level"] == "replace" and m and self.db["zamienniki"][w]["pid"] == m[0]:
                    queue.append(c["wid"])  # ten sam packageId, więc zamiennik spełnia wymaganie
                    continue
            plan.append(w)
            for d in (m[3] if m else []):
                if d in DLC:
                    dlc.add(DLC[d])
                elif d not in plan:
                    queue.append(d)
        return plan, sorted(dlc)

    # ---------- Steam ----------
    def details(self, wids):
        """Aktualne dane modów wprost ze Steama (bez klucza)."""
        out = {}
        for i in range(0, len(wids), 100):
            part = wids[i:i + 100]
            form = {"itemcount": len(part), **{f"publishedfileids[{n}]": w for n, w in enumerate(part)}}
            body = fetch("https://api.steampowered.com/ISteamRemoteStorage/GetPublishedFileDetails/v1/", urllib.parse.urlencode(form).encode(), 20)
            for d in json.loads(body)["response"].get("publishedfiledetails", []):
                if d.get("result") == 1:
                    out[d["publishedfileid"]] = d
                    self.live[d["publishedfileid"]] = (time.time(), self._vers(d), d.get("title", ""), d.get("subscriptions", 0))
        return out

    def refresh_live(self, wids):
        old = [w for w in wids if w not in self.live or time.time() - self.live[w][0] > 1800]
        if old:
            try:
                self.details(old)
            except Exception:  # bez sieci zostają wersje z lokalnej bazy
                pass

    @staticmethod
    def _vers(d):
        return [t["tag"] for t in d.get("tags") or [] if re.fullmatch(r"\d\.\d+", t["tag"])]

    def collection(self, wid):
        """Numery modów z kolekcji albo [], gdy to zwykły mod."""
        form = urllib.parse.urlencode({"collectioncount": 1, "publishedfileids[0]": wid}).encode()
        body = json.loads(fetch("https://api.steampowered.com/ISteamRemoteStorage/GetCollectionDetails/v1/", form, 20))
        rows = body.get("response", {}).get("collectiondetails") or [{}]
        kids = sorted(rows[0].get("children") or [], key=lambda c: c.get("sortorder", 0))
        return [c["publishedfileid"] for c in kids if c.get("filetype", 0) == 0]

    def items(self, wids):
        """Mody o podanych numerach w tym samym kształcie co wyniki wyszukiwania."""
        got = self.details(wids)
        return [{"wid": w, "name": d["title"], "author": "", "img": d.get("preview_url", ""), "desc": d.get("description", "")[:250], "subs": d.get("subscriptions", 0),
                 "stars": 0, "updated": d.get("time_updated", 0), "size": int(d.get("file_size") or 0), "versions": self._vers(d)} for w in wids if (d := got.get(w))]

    def browse(self, text, sort, page, only_compat, section="readytouseitems"):
        sort = sort if sort in SORTS else "trend"
        q = [("appid", APPID), ("searchtext", text), ("browsesort", sort), ("section", section), ("p", str(max(1, int(page)))), ("l", "english")]
        if sort == "trend":
            q.append(("days", "90"))
        if only_compat and self.ver:
            q.append(("requiredtags[]", self.ver))
        url = "https://steamcommunity.com/workshop/browse/?" + urllib.parse.urlencode(q)
        with self.lock:
            hit = self.cache.get(url)
        if hit and time.time() - hit[0] < 300:
            return hit[1]
        out = self._parse_browse(fetch(url, timeout=30).decode("utf-8", "replace"))
        with self.lock:
            self.cache[url] = (time.time(), out)
        return out

    def _parse_browse(self, page):
        m = re.search(r'id="valve-ssr-data"[^>]*>(.*?)</script>', page, re.S)
        if not m:
            raise RuntimeError(T("Steam zmienił wygląd strony Warsztatu albo chwilowo nie odpowiada."))
        qd = json.loads(m[1])["renderContext"]["queryData"]
        qd = json.loads(qd) if isinstance(qd, str) else qd
        data, names = None, {}
        for q in qd["queries"]:
            key, val = q["queryKey"], q["state"]["data"]
            if key[0] == "workshop_browse":
                data = val
            elif key[0] == "PlayerLinkDetails" and val:
                names[key[1]] = (val.get("public_data") or {}).get("persona_name", "")
        if data is None:
            raise RuntimeError(T("Steam nie zwrócił wyników. Spróbuj ponownie."))
        items = []
        for r in data.get("results") or []:
            vers = self._vers(r)
            self.live[r["publishedfileid"]] = (time.time(), vers, r["title"], r.get("subscriptions", 0))
            items.append({"wid": r["publishedfileid"], "name": r["title"], "author": names.get(r["creator"], ""), "img": r.get("preview_url", ""),
                          "desc": r.get("short_description", ""), "subs": r.get("subscriptions", 0), "stars": r.get("star_rating", 0),
                          "updated": r.get("time_updated", 0), "size": int(r.get("file_size") or 0), "versions": vers,
                          "count": r.get("num_children", 0)})
        return {"items": items, "page": data.get("current_page", 1), "pages": data.get("total_pages", 1), "total": data.get("total_count", 0)}
