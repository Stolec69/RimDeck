"""Lokalna część: ścieżki, skan modów, sortowanie, kontrola listy, zestawy, log gry."""
import ctypes
import heapq
import html
import json
import os
import re
import shutil
import sys
import time
import winreg
import xml.etree.ElementTree as ET
from pathlib import Path

VERSION = "0.9.0"
APPID = "294100"
HOME = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).parent
DATA = HOME / "dane" if (HOME / "dane").is_dir() else HOME / "data"  # "dane" zostaje u tych, którzy już tego folderu używają
USERDIR = Path.home() / "AppData/LocalLow/Ludeon Studios/RimWorld by Ludeon Studios"
MODSCONFIG = USERDIR / "Config/ModsConfig.xml"
CORE = "ludeon.rimworld"
MAX_ABOUT = 2_000_000    # bajtów; zwykły About.xml ma kilka KB
MAX_LOG = 30_000_000     # z większego logu czytamy tylko koniec


UI = Path(getattr(sys, "_MEIPASS", Path(__file__).parent)) / "ui"
LANGS = ("pl", "en")


def lang():
    """Język z ustawień, a gdy go nie ma: polski, jeśli Windows ma polski język, format albo kraj."""
    chosen = settings().get("lang")
    if chosen in LANGS:
        return chosen
    win, country = ctypes.windll.kernel32, ctypes.create_unicode_buffer(16)
    win.GetUserDefaultGeoName(country, 16)
    polish = 0x15 in (win.GetUserDefaultUILanguage() & 0x3FF, win.GetUserDefaultLangID() & 0x3FF) or country.value == "PL"
    return "pl" if polish else "en"


def words():
    """Tłumaczenia na wybrany język. Kluczem jest polski tekst z kodu."""
    return {} if lang() == "pl" else json.loads((UI / "en.json").read_text(encoding="utf-8"))


_words = None


def T(text, **k):
    global _words
    if _words is None:
        _words = words()
    return _words.get(text, text).format(**k)


def is_wid(x):
    """Numer moda w Warsztacie. Wszystko, co idzie do Steama albo do adresu strony, przechodzi przez to sprawdzenie."""
    return bool(re.fullmatch(r"[0-9]{1,20}", str(x)))


# ---------- ścieżki ----------
def find_game():
    """Zwraca (folder gry, folder warsztatu) na podstawie bibliotek Steama."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
            steam = Path(winreg.QueryValueEx(k, "SteamPath")[0])
    except OSError:
        steam = Path(r"C:\Program Files (x86)\Steam")
    libs = [steam]
    vdf = steam / "steamapps/libraryfolders.vdf"
    if vdf.exists():
        text = vdf.read_text(encoding="utf-8", errors="replace")
        libs += [Path(p.replace("\\\\", "\\")) for p in re.findall(r'"path"\s+"([^"]+)"', text)]
    for lib in libs:
        manifest = lib / f"steamapps/appmanifest_{APPID}.acf"
        if manifest.exists():
            m = re.search(r'"installdir"\s+"([^"]+)"', manifest.read_text(encoding="utf-8", errors="replace"))
            game = lib / "steamapps/common" / (m[1] if m else "RimWorld")
            return game, lib / f"steamapps/workshop/content/{APPID}"
    return None, None


def game_version(game):
    """('1.7', '1.7.5041 rev1065')"""
    try:
        full = (game / "Version.txt").read_text(encoding="utf-8", errors="replace").strip()
        return ".".join(full.split(".")[:2]), full
    except (OSError, TypeError):
        return "", ""


# ---------- skan modów ----------
def _child(e, name):
    return next((c for c in e if c.tag.lower() == name), None)


def _text(e, name):
    c = _child(e, name)
    return (c.text or "").strip() if c is not None else ""


def _ids(node):
    return [x.text.strip().lower() for x in node if x.text and x.text.strip()] if node is not None else []


def _for_version(root, name, ver):
    node = _child(root, name + "byversion")
    return _child(node, "v" + ver) if node is not None else None


def parse_about(path, ver):
    if path.stat().st_size > MAX_ABOUT:
        raise ValueError(T("About.xml jest podejrzanie duży"))
    raw = path.read_bytes().removeprefix(b"\xef\xbb\xbf").lstrip()
    r = ET.fromstring(raw)
    order = {}
    for key in ("loadafter", "loadbefore"):
        order[key] = _ids(_child(r, key)) + _ids(_for_version(r, key, ver))
        order["force" + key] = _ids(_child(r, "force" + key))

    def pick(name):  # wpis dla konkretnej wersji gry zastępuje ogólny
        specific = _for_version(r, name, ver)
        return specific if specific is not None else _child(r, name)

    deps = []
    for d in (pick("moddependencies") if pick("moddependencies") is not None else []):
        pid = _text(d, "packageid").lower()
        if pid:
            wid = re.search(r"(\d{6,})", _text(d, "steamworkshopurl"))
            deps.append({"id": pid, "name": _text(d, "displayname") or pid, "wid": wid[1] if wid else "",
                         "alt": _ids(_child(d, "alternativepackageids"))})
    pid = _text(r, "packageid").lower()
    author = _text(r, "author") or ", ".join(x.text or "" for x in (_child(r, "authors") if _child(r, "authors") is not None else []))
    versions = [x.text.strip() for x in (_child(r, "supportedversions") if _child(r, "supportedversions") is not None else []) if x.text]
    return {"pid": pid, "name": _text(r, "name") or pid, "author": author, "desc": _text(r, "description")[:6000],
            "versions": versions, "after": order["loadafter"], "before": order["loadbefore"],
            "fafter": order["forceloadafter"], "fbefore": order["forceloadbefore"],
            "inc": _ids(pick("incompatiblewith")), "deps": deps}


def scan(game, workshop, ver):
    """Zwraca (mods, broken). Klucz `id` to dokładnie to, co gra zapisuje w ModsConfig.xml."""
    mods, broken, used = [], [], {}
    for src, base in (("dlc", game / "Data"), ("local", game / "Mods"), ("workshop", workshop)):
        if not base.is_dir():
            continue
        for d in sorted(base.iterdir()):
            try:
                about_dir = next((x for x in d.iterdir() if x.name.lower() == "about"), None) if d.is_dir() else None
                about = next((x for x in about_dir.iterdir() if x.name.lower() == "about.xml"), None) if about_dir else None
                if not about:
                    continue
                m = parse_about(about, ver)
                if not m["pid"]:
                    raise ValueError(T("brak packageId"))
            except Exception as e:  # pliki modów są obce: żaden nie może zatrzymać całego programu
                broken.append({"path": str(d), "error": str(e)})
                continue
            m["id"] = m["pid"]
            if used.get(m["id"], src) != src:  # gra dodaje _steam, gdy ten sam mod jest też lokalnie
                m["id"] += "_steam"
            m["dup"] = m["id"] in used
            used.setdefault(m["id"], src)
            wid = d.name if src == "workshop" else ""
            pf = about_dir / "PublishedFileId.txt"
            if not wid and pf.exists():
                with pf.open(errors="replace") as fh:
                    wid = fh.read(40).strip()
                wid = wid if is_wid(wid) else ""
            if src == "dlc" and m["name"] == m["pid"]:
                m["name"] = "RimWorld" if m["pid"] == CORE else "RimWorld: " + d.name
            pv = next((x for x in about_dir.iterdir() if x.name.lower() == "preview.png"), None)
            m.update(src=src, path=str(d), wid=wid, preview=str(pv) if pv else "", time=int(d.stat().st_mtime))
            mods.append(m)
    return mods, broken


# ---------- ModsConfig ----------
def read_active(path=MODSCONFIG):
    try:
        node = ET.parse(path).getroot().find("activeMods")
        return _ids(node)
    except (OSError, ET.ParseError):
        return []


def config_version(path=MODSCONFIG):
    try:
        return (ET.parse(path).getroot().findtext("version") or "").strip()
    except (OSError, ET.ParseError):
        return ""


def write_active(active, path=MODSCONFIG, version=""):
    """Podmienia activeMods i version; przed zapisem robi kopię poprzedniego pliku.

    `version` musi być wersją zainstalowanej gry: przy starej gra wyrzuca całą listę ("Resetting").
    """
    if CORE not in active:
        raise ValueError(T("Na liście musi być RimWorld (Core)."))
    if path.exists():
        tree = ET.parse(path)
        backups = DATA / "kopie"
        backups.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, backups / time.strftime("ModsConfig-%Y%m%d-%H%M%S.xml"))
        for old in sorted(backups.glob("ModsConfig-*.xml"))[:-30]:
            old.unlink()
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        tree = ET.ElementTree(ET.Element("ModsConfigData"))
    root = tree.getroot()
    if version:
        v = root.find("version")
        if v is None:
            v = ET.Element("version")
            root.insert(0, v)
        v.text = version
    node = root.find("activeMods")
    if node is None:
        node = ET.SubElement(root, "activeMods")
    for c in list(node):
        node.remove(c)
    for a in active:
        ET.SubElement(node, "li").text = a
    ET.indent(tree, "  ")
    tmp = path.with_suffix(".tmp")
    tree.write(tmp, encoding="utf-8", xml_declaration=True)
    os.replace(tmp, path)


# ---------- kolejność ----------
def base_id(i):
    return i.removesuffix("_steam")


def edges(active, by_id, rules):
    """{(wcześniej, później): waga}. Im większa waga, tym ważniejsza reguła."""
    present = {base_id(a): a for a in active}
    out = {}

    def add(a, b, w):
        a, b = present.get(base_id(a)), present.get(base_id(b))
        if a and b and a != b:
            out[a, b] = max(w, out.get((a, b), 0))

    for a in active:
        m = by_id.get(a)
        if m:
            for x in m["fafter"]: add(x, a, 4)
            for x in m["fbefore"]: add(a, x, 4)
            for x in m["after"]: add(x, a, 3)
            for x in m["before"]: add(a, x, 3)
            for d in m["deps"]:
                for x in [d["id"], *d["alt"]]: add(x, a, 1)
        r = rules.get(base_id(a))
        if r:
            for x in r.get("loadAfter") or {}: add(x.lower(), a, 2)
            for x in r.get("loadBefore") or {}: add(a, x.lower(), 2)
    # sprzeczna para: zostaje tylko silniejsza reguła
    return {(a, b): w for (a, b), w in out.items()
            if (b, a) not in out or w > out[b, a] or (w == out[b, a] and a < b)}


def _find_cycle(nodes, succ):
    state, stack = {}, []
    for start in nodes:
        if state.get(start):
            continue
        work = [(start, iter(succ.get(start, ())))]
        state[start] = 1
        stack = [start]
        while work:
            n, it = work[-1]
            nxt = next((x for x in it if x in nodes and state.get(x) != 2), None)
            if nxt is None:
                state[n] = 2
                work.pop()
                stack.pop()
            elif state.get(nxt) == 1:
                return stack[stack.index(nxt):]
            else:
                state[nxt] = 1
                stack.append(nxt)
                work.append((nxt, iter(succ.get(nxt, ()))))
    return None


def sort_mods(active, by_id, rules):
    """Stabilne sortowanie topologiczne: zmienia tylko to, czego wymagają reguły.
    Zwraca (nowa kolejność, reguły pominięte z powodu pętli)."""
    active = list(dict.fromkeys(active))
    e = edges(active, by_id, rules)
    skipped = []
    nodes = set(active)
    while True:
        succ = {}
        for a, b in e:
            succ.setdefault(a, []).append(b)
        cyc = _find_cycle(nodes, succ)
        if not cyc:
            break
        worst = min(zip(cyc, cyc[1:] + cyc[:1]), key=lambda p: e[p])
        skipped.append(worst)
        del e[worst]

    def tier(a):
        r = rules.get(base_id(a)) or {}
        if base_id(a).startswith(CORE): return 1
        if (r.get("loadTop") or {}).get("value"): return 2
        if (r.get("loadBottom") or {}).get("value"): return 4
        return 3

    tiers = {a: tier(a) for a in active}
    changed = True
    while changed:  # mod wymagany przez coś z góry listy też musi iść do góry
        changed = False
        for a, b in e:
            if tiers[b] < tiers[a]:
                tiers[a], changed = tiers[b], True
    pos = {a: i for i, a in enumerate(active)}
    need = {a: 0 for a in active}
    for _, b in e:
        need[b] += 1
    heap = [(tiers[a], pos[a], a) for a in active if not need[a]]
    heapq.heapify(heap)
    out = []
    while heap:
        _, _, a = heapq.heappop(heap)
        out.append(a)
        for b in succ.get(a, ()):
            need[b] -= 1
            if not need[b]:
                heapq.heappush(heap, (tiers[b], pos[b], b))
    return out, skipped


def order_problems(active, by_id, rules):
    pos = {a: i for i, a in enumerate(active)}
    _, skipped = sort_mods(active, by_id, rules)
    return [(a, b) for (a, b) in edges(active, by_id, rules) if pos[a] > pos[b] and (a, b) not in skipped]


# ---------- zestawy ----------
def _profile_path(name):
    slug = re.sub(r"[^\w\- ]", "_", name).strip()[:80]
    if not slug:
        raise ValueError(T("Podaj nazwę zestawu."))
    return DATA / "zestawy" / (slug + ".json")


def profiles():
    out = []
    for p in (DATA / "zestawy").glob("*.json"):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            out.append({"name": d["name"], "saved": d["saved"], "count": len(d["active"])})
        except (OSError, ValueError, KeyError):
            pass
    return sorted(out, key=lambda x: -x["saved"])


def profile_save(name, active):
    p = _profile_path(name)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"name": name.strip(), "saved": int(time.time()), "active": active}, ensure_ascii=False, indent=1), encoding="utf-8")


def profile_load(name):
    return json.loads(_profile_path(name).read_text(encoding="utf-8"))["active"]


def profile_delete(name):
    _profile_path(name).unlink(missing_ok=True)


def backups():
    out = []
    for p in sorted((DATA / "kopie").glob("ModsConfig-*.xml"), reverse=True):
        out.append({"file": p.name, "saved": int(time.mktime(time.strptime(p.stem, "ModsConfig-%Y%m%d-%H%M%S"))), "count": len(read_active(p))})
    return out


def backup_load(file):
    if not re.fullmatch(r"ModsConfig-\d{8}-\d{6}\.xml", file):
        raise ValueError(T("Nieprawidłowa nazwa kopii."))
    return read_active(DATA / "kopie" / file)


def parse_list(text):
    """Import: ModsConfig.xml, listy z gry, RimPy i RimSort (XML) albo zwykły tekst z packageId / linkami."""
    m = re.search(r"<(activeMods|modIds)>(.*?)</\1>", text, re.S)
    if m:
        return [x.strip().lower() for x in re.findall(r"<li>([^<]+)</li>", m[2])], []
    ids, wids = [], []
    for line in text.splitlines():
        line = line.split(" | ")[0]  # lista z RimDecka: packageId | nazwa | link
        w = re.search(r"[?&]id=(\d{6,})", line)
        if w:
            wids.append(w[1])
        elif re.fullmatch(r"[A-Za-z0-9_\-]+(\.[A-Za-z0-9_\-]+)+", line.strip()):
            ids.append(line.strip().lower())
    return ids, wids


# ---------- ustawienia ----------
def settings(change=None):
    global _words
    p = DATA / "ustawienia.json"
    try:
        cur = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cur = {}
    if change:
        _words = None
        cur.update(change)
        DATA.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(cur, ensure_ascii=False, indent=1), encoding="utf-8")
    return cur


# ---------- zapisy gry ----------
def _save_header(path):
    """Lista modów siedzi na początku pliku, więc nie czytamy całych kilkunastu MB."""
    head = b""
    with path.open("rb") as f:
        while b"</meta>" not in head and len(head) < 4_000_000:
            part = f.read(65536)
            if not part:
                break
            head += part
    text = head.decode("utf-8", "replace")

    def block(tag):
        m = re.search(rf"<{tag}>(.*?)</{tag}>", text, re.S)
        return [html.unescape(x.strip()) for x in re.findall(r"<li>([^<]*)</li>", m[1])] if m else []

    ver = re.search(r"<gameVersion>([^<]*)<", text)
    ids = [x.lower() for x in block("modIds")]
    names = block("modNames")
    return ver[1] if ver else "", ids, dict(zip(ids, names)) if len(names) == len(ids) else {}


def saves():
    out = []
    for p in (USERDIR / "Saves").glob("*.rws"):
        try:
            ver, ids, names = _save_header(p)
            st = p.stat()
            out.append({"file": p.name, "name": p.stem, "time": int(st.st_mtime), "size": st.st_size, "version": ver, "ids": ids, "names": names})
        except OSError:
            pass
    return sorted(out, key=lambda s: -s["time"])


# ---------- szukanie moda, który psuje grę ----------
def closure(ids, by_id, pool):
    """Podane mody razem z tym, czego wymagają (tylko spośród `pool`)."""
    have = {base_id(a): a for a in pool}
    out, queue = set(), list(ids)
    while queue:
        a = queue.pop()
        if a in out:
            continue
        out.add(a)
        for d in (by_id.get(a) or {"deps": []})["deps"]:
            hit = next((have[x] for x in [d["id"], *d["alt"]] if x in have), None)
            if hit:
                queue.append(hit)
    return out


def hunt_pick(suspects, order, by_id):
    """Wybiera mniej więcej połowę podejrzanych z wymaganymi modami. None, gdy dalej nie da się podzielić."""
    sus, half, chosen = set(suspects), len(suspects) / 2, set()
    for a in suspects:
        grown = chosen | closure([a], by_id, order)
        if len(grown & sus) < len(sus) and (not chosen or len(grown & sus) <= half + 0.5):
            chosen = grown
        if len(chosen & sus) >= half:
            break
    return chosen if chosen & sus else None


def hunt_step(state, by_id, broken=None):
    """state: original, suspects, test, step. broken: czy błąd nadal występuje przy liście `test`."""
    order = state["original"]
    if broken is not None:
        on = set(state["test"])
        state["suspects"] = [a for a in state["suspects"] if (a in on) == broken]
        state["step"] += 1
    pick = hunt_pick(state["suspects"], order, by_id) if len(state["suspects"]) > 1 else None
    state["done"] = pick is None
    state["test"] = order if pick is None else [a for a in order if a in pick or base_id(a).startswith(CORE)]
    return state


# ---------- log gry ----------
_ERR = re.compile(r"Exception|Could not (?:resolve|load|find)|XML error|Config error|^Error |^Failed to |\] (?:Error|Failed)", re.I)


def read_log(mods):
    found = [p for p in (USERDIR / "Logs/Player.log", USERDIR / "Player.log") if p.exists()]  # od 1.7 log jest w Logs
    if not found:
        return {"time": 0, "errors": []}
    path = max(found, key=lambda p: p.stat().st_mtime)
    owners = {}  # nazwa biblioteki dll -> mod, żeby przypisać błąd ze śladu stosu
    for m in mods:
        if m["src"] != "dlc":
            owners[m["pid"]] = m["name"]
            for dll in Path(m["path"]).rglob("*.dll"):
                if dll.stem.lower() not in ("0harmony", "assembly-csharp"):
                    owners.setdefault(dll.stem.lower(), m["name"])
    with path.open("rb") as f:
        f.seek(max(0, path.stat().st_size - MAX_LOG))
        lines = f.read(MAX_LOG).decode("utf-8", "replace").splitlines()
    groups, i = {}, 0
    while i < len(lines):
        line = re.sub(r"^\d{4}-\d\d-\d\d [\d:.]+ +", "", lines[i].strip())  # 1.7 zaczyna wpisy od daty
        if not _ERR.search(line) or line.startswith("at ") or "[Vulkan]" in line:
            i += 1
            continue
        block = [line]
        i += 1
        while i < len(lines) and len(block) < 25 and re.match(r"\s*(at |\(wrapper|- |\[Ref|UnityEngine|Verse\.|RimWorld\.)", lines[i]):
            block.append(lines[i].strip())
            i += 1
        key = re.sub(r"\d+", "#", line)[:140]
        g = groups.setdefault(key, {"text": line[:400], "count": 0, "stack": "\n".join(block[1:])[:3000], "mods": []})
        g["count"] += 1
        for tok in re.findall(r"[A-Za-z_][\w.\-]+", "\n".join(block)):
            tok = tok.lower()
            parts = tok.split(".")
            for n in range(len(parts), 0, -1):
                name = owners.get(".".join(parts[:n]))
                if name:
                    if name not in g["mods"]:
                        g["mods"].append(name)
                    break
    return {"time": int(path.stat().st_mtime), "errors": sorted(groups.values(), key=lambda g: -g["count"])[:100]}
