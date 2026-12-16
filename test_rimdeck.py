"""Uruchom: python test_rimdeck.py"""
import gzip
import http.client
import json
import re
import socket
import tempfile
import threading
import unittest
from pathlib import Path

import app
import core
import workshop
from workshop import Workshop, _slim_dzialajace, _slim_zamienniki

C = core.CORE


def mod(id, **k):
    return {"id": id, "pid": id, "name": id, "after": [], "before": [], "fafter": [], "fbefore": [], "inc": [], "deps": [], **k}


def table(*mods):
    return {m["id"]: m for m in mods}


class Sorting(unittest.TestCase):
    def test_framework_before_core_and_stable(self):
        t = table(mod(C), mod("harmony", before=[C]), mod("b"), mod("a"), mod("lib"), mod("z", deps=[{"id": "lib", "alt": []}]))
        out, skipped = core.sort_mods(["b", "z", "a", C, "lib", "harmony"], t, {})
        self.assertEqual(out, ["harmony", C, "b", "a", "lib", "z"])
        self.assertEqual(skipped, [])
        self.assertEqual(core.sort_mods(out, t, {})[0], out)

    def test_load_bottom_and_top(self):
        t = table(mod(C), mod("last"), mod("x"), mod("top"))
        rules = {"last": {"loadBottom": {"value": True}}, "top": {"loadTop": {"value": True}}}
        self.assertEqual(core.sort_mods(["last", "x", C, "top"], t, rules)[0], [C, "top", "x", "last"])

    def test_cycle_drops_weakest_and_keeps_all(self):
        t = table(mod("a", after=["c"]), mod("b", after=["a"]), mod("c"))
        out, skipped = core.sort_mods(["a", "b", "c"], t, {"c": {"loadAfter": {"b": {}}}})
        self.assertEqual(sorted(out), ["a", "b", "c"])
        self.assertEqual(skipped, [("b", "c")])
        self.assertEqual(core.order_problems(out, t, {"c": {"loadAfter": {"b": {}}}}), [])

    def test_steam_suffix(self):
        t = table(mod(C), mod("lib_steam", pid="lib"), mod("x", after=["lib"]))
        self.assertEqual(core.order_problems([C, "x", "lib_steam"], t, {}), [("lib_steam", "x")])


class Hunt(unittest.TestCase):
    def test_finds_every_culprit(self):
        dep = lambda x: [{"id": x, "alt": []}]
        t = table(mod(C), mod("lib"), *[mod(f"m{i}", deps=dep("lib") if i % 2 else []) for i in range(14)], mod("top", deps=dep("m3")))
        order = [C, "lib", *[f"m{i}" for i in range(14)], "top"]
        for guilty in order[1:]:
            s = core.hunt_step({"original": order, "suspects": order[1:], "test": order, "step": 1, "done": False}, t)
            while not s["done"]:
                self.assertLess(s["step"], 12)
                self.assertIn(C, s["test"])
                for a in s["test"]:  # nigdy nie testujemy moda bez jego wymagań
                    self.assertTrue(all(d["id"] in s["test"] for d in t[a]["deps"]))
                s = core.hunt_step(s, t, guilty in s["test"])
            self.assertIn(guilty, s["suspects"])
            self.assertLessEqual(len(s["suspects"]), 2, (guilty, s["suspects"]))
            self.assertEqual(s["test"], order)


class Files(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.old, core.DATA = core.DATA, self.dir / "dane"

    def tearDown(self):
        core.DATA = self.old
        self.tmp.cleanup()

    def test_save_keeps_rest_and_makes_backup(self):
        p = self.dir / "ModsConfig.xml"
        p.write_text(f"<ModsConfigData><version>1.6.4871 rev591</version><activeMods><li>{C}</li><li>old.mod</li></activeMods>"
                     f"<knownExpansions><li>{C}.royalty</li></knownExpansions></ModsConfigData>", encoding="utf-8")
        core.write_active([C, "new.mod"], p, "1.7.5041 rev1065")
        self.assertEqual(core.config_version(p), "1.7.5041 rev1065")
        self.assertEqual(core.read_active(p), [C, "new.mod"])
        self.assertIn(f"{C}.royalty", p.read_text(encoding="utf-8"))
        self.assertEqual(core.backup_load(core.backups()[0]["file"]), [C, "old.mod"])
        with self.assertRaises(ValueError):
            core.write_active(["new.mod"], p)

    def test_about_versioned_fields(self):
        p = self.dir / "About.xml"
        p.write_bytes(b"\xef\xbb\xbf\n<?xml version='1.0' encoding='utf-8'?><ModMetaData><packageId>A.B</packageId><name>N</name>"
                      b"<supportedVersions><li>1.6</li><li>1.7</li></supportedVersions><loadAfter><li>X.Y</li></loadAfter>"
                      b"<modDependencies><li><packageId>old.dep</packageId></li></modDependencies>"
                      b"<modDependenciesByVersion><v1.7><li><packageId>New.Dep</packageId><steamWorkshopUrl>steam://url/CommunityFilePage/2009463077</steamWorkshopUrl></li></v1.7></modDependenciesByVersion></ModMetaData>")
        m = core.parse_about(p, "1.7")
        self.assertEqual((m["pid"], m["after"], [d["id"] for d in m["deps"]], m["deps"][0]["wid"]), ("a.b", ["x.y"], ["new.dep"], "2009463077"))
        self.assertEqual([d["id"] for d in core.parse_about(p, "1.6")["deps"]], ["old.dep"])

    def test_scan_duplicates(self):
        for d in ("game/Mods/loc", "ws/1", "ws/2", "ws/3"):
            (self.dir / d / "About").mkdir(parents=True)
            (self.dir / d / "About/About.xml").write_text(f"<ModMetaData><packageId>{'b' if d == 'ws/3' else 'a'}</packageId></ModMetaData>")
        mods, _ = core.scan(self.dir / "game", self.dir / "ws", "1.7")
        self.assertEqual([(m["id"], m["dup"]) for m in mods], [("a", False), ("a_steam", False), ("a_steam", True), ("b", False)])

    def test_save_header(self):
        old, core.USERDIR = core.USERDIR, self.dir
        (self.dir / "Saves").mkdir()
        (self.dir / "Saves/Gra.rws").write_text("<savegame><meta><gameVersion>1.7.1</gameVersion><modIds><li>A.b</li></modIds><modNames><li>X &amp; Y</li></modNames></meta>" + "x" * 200000, encoding="utf-8")
        s = core.saves()[0]
        core.USERDIR = old
        self.assertEqual((s["name"], s["version"], s["ids"], s["names"]), ("Gra", "1.7.1", ["a.b"], {"a.b": "X & Y"}))

    def test_import_and_names(self):
        self.assertEqual(core.parse_list("<savedModList><modIds><li>A.b</li></modIds></savedModList>")[0], ["a.b"])
        self.assertEqual(core.parse_list("brrainz.harmony\nhttps://steamcommunity.com/sharedfiles/filedetails/?id=2009463077\nzwykły tekst"), (["brrainz.harmony"], ["2009463077"]))
        self.assertEqual(core.parse_list("Lista modów RimWorld 1.7\na.b | Nazwa | https://s/?id=2009463077\nc.d"), (["a.b", "c.d"], []))
        core.profile_save("../zły: zestaw", [C])
        self.assertEqual(core.profiles()[0]["name"], "../zły: zestaw")
        self.assertEqual(len(list((core.DATA / "zestawy").glob("*.json"))), 1)
        with self.assertRaises(ValueError):
            core.backup_load("../x.xml")


class Compat(unittest.TestCase):
    def setUp(self):
        self.w = w = Workshop("1.7")
        w.refresh_live = lambda wids: None
        w.db["zamienniki"] = {"10": {"wid": "11", "name": "Nowy", "pid": "p.a", "versions": ["1.7"]}}
        w.db["dzialajace"] = _slim_dzialajace(b"# x\n## 1.7\n- [[M] A](https://s/?id=20)\n## 1.6\n- [B](https://s/?id=21)\n")
        w.db["warsztat"] = {"10": ["p.a", "Stary", ["1.4"], []], "11": ["p.a", "Nowy", ["1.7"], ["30"]], "30": ["lib", "Lib", ["1.7"], []],
                            "40": ["m", "M", ["1.7"], ["10", "1149640", "30"]]}
        w.by_pid = {"p.a": ["10", "11"]}

    def test_levels(self):
        lv = lambda wid, v: self.w.compat(wid, v)["level"]
        self.assertEqual([lv("1", ["1.6", "1.7"]), lv("20", ["1.5"]), lv("10", ["1.4"]), lv("21", ["1.6"]), lv("1", ["1.4"]), lv("1", [])],
                         ["ok", "likely", "replace", "risky", "bad", "unknown"])

    def test_plan_pulls_dependencies_and_replacement(self):
        self.assertEqual(self.w.plan_install(["40"], set(), set()), (["40", "30", "11"], ["Royalty"]))
        self.assertEqual(self.w.plan_install(["40"], {"30"}, {"p.a"})[0], ["40"])
        self.assertEqual(self.w.find_by_pid("p.a"), "11")


class HostileMods(unittest.TestCase):
    """Pliki modów piszą obcy ludzie. Zły mod ma trafić do "uszkodzonych", a reszta działać dalej."""

    def test_bad_files_do_not_stop_the_scan(self):
        bomb = "<!DOCTYPE x [<!ENTITY a0 'aaaaaaaaaa'>" + "".join(f"<!ENTITY a{i} '{f'&a{i - 1};' * 10}'>" for i in range(1, 10)) + "]>"
        files = {
            "dobry": "<ModMetaData><packageId>ok.mod</packageId></ModMetaData>",
            "bomba": bomb + "<ModMetaData><packageId>a.b</packageId><name>&a9;</name></ModMetaData>",
            "plik": "<!DOCTYPE x [<!ENTITY e SYSTEM 'file:///C:/Windows/win.ini'>]><ModMetaData><packageId>c.d</packageId><name>&e;</name></ModMetaData>",
            "kodowanie": "<?xml version='1.0' encoding='nie-ma-takiego'?><ModMetaData/>",
            "ogromny": "<ModMetaData><packageId>e.f</packageId><description>" + "x" * core.MAX_ABOUT + "</description></ModMetaData>",
        }
        with tempfile.TemporaryDirectory() as tmp:
            for name, text in files.items():
                (Path(tmp) / "Mods" / name / "About").mkdir(parents=True)
                (Path(tmp) / "Mods" / name / "About/About.xml").write_text(text, encoding="utf-8")
            (Path(tmp) / "Mods/dobry/About/PublishedFileId.txt").write_text("1&x=https://zly.example")
            mods, broken = core.scan(Path(tmp), Path(tmp) / "nic", "1.7")
        self.assertEqual([(m["id"], m["wid"]) for m in mods], [("ok.mod", "")])
        self.assertEqual(len(broken), 4)

    def test_huge_version_number(self):
        self.assertEqual(Workshop("1.7").compat("1", ["9" * 5000 + ".1"])["level"], "unknown")

    def test_ids(self):
        self.assertTrue(core.is_wid("2009463077"))
        for bad in ("", "12a", "\u00b2", "1 2", "-1", "9" * 30, "1\n"):
            self.assertFalse(core.is_wid(bad), repr(bad))


class Downloads(unittest.TestCase):
    def test_gzip_bomb(self):
        old, workshop.MAX_BYTES = workshop.MAX_BYTES, 1_000_000
        try:
            self.assertEqual(workshop.gunzip(gzip.compress(b"ok")), b"ok")
            with self.assertRaises(RuntimeError):
                workshop.gunzip(gzip.compress(b"0" * 50_000_000))
        finally:
            workshop.MAX_BYTES = old

    def test_no_plain_http(self):
        with self.assertRaises(workshop.urllib.error.URLError):
            workshop._HttpsOnly().redirect_request(None, None, 302, "", {}, "http://zly.example/")

    def test_replacement_must_be_a_number(self):
        rule = {"oldWorkshopId": "1", "newName": "x", "newWorkshopId": "2&y"}
        self.assertEqual(_slim_zamienniki(json.dumps({"rules": [rule, {**rule, "newWorkshopId": "3"}]}).encode())["1"]["wid"], "3")


class LocalServer(unittest.TestCase):
    """Obca strona w przeglądarce ani inny komputer nie mogą sterować programem."""

    @classmethod
    def setUpClass(cls):
        class Fake:
            _by_id = {"m": {"preview": str(core.UI / "app.css")}}
            def hello(self): return "hej"
            def _secret(self): return "nie"
        cls.server = app.make_server(Fake(), "dobry-token")
        cls.port = cls.server.server_port
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def ask(self, method, path, body=None, **headers):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        c.request(method, path, body, {k.replace("_", "-"): v for k, v in headers.items()})
        r = c.getresponse()
        out = r.status, r.read(), dict(r.getheaders())
        c.close()
        return out

    def test_needs_token_and_host(self):
        self.assertEqual(json.loads(self.ask("POST", "/api/hello", "{}", X_Token="dobry-token")[1]), {"ok": "hej"})
        self.assertEqual(self.ask("POST", "/api/hello", "{}")[0], 403)
        self.assertEqual(self.ask("POST", "/api/hello", "{}", X_Token="zly")[0], 403)
        self.assertEqual(self.ask("POST", "/api/hello", "{}", X_Token="dobry-token", Host="zla-strona.example")[0], 403)
        self.assertEqual(self.ask("GET", "/", Host="zla-strona.example")[0], 403)
        self.assertEqual(self.ask("POST", "/api/_secret", "{}", X_Token="dobry-token")[0], 404)
        self.assertEqual(self.ask("GET", "/preview?id=m&t=zly")[0], 404)
        self.assertNotIn("Access-Control-Allow-Origin", self.ask("GET", "/")[2])
        self.assertGreaterEqual(self.ask("OPTIONS", "/api/hello", Origin="https://zla.example")[0], 400)

    def test_no_files_outside_ui(self):
        for path in ("/../app.py", "/..\\app.py", "/%2e%2e/app.py", "/C:\\Windows\\win.ini", "/C:/Windows/win.ini", "/\\\\127.0.0.1\\c$\\x", "/sub/../../core.py"):
            self.assertEqual(self.ask("GET", path)[0], 404, path)
        self.assertEqual(self.ask("GET", "/app.js")[0], 200)

    def test_body_limit(self):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        c.putrequest("POST", "/api/hello")
        c.putheader("X-Token", "dobry-token")
        c.putheader("Content-Length", str(10 ** 12))
        c.endheaders()
        self.assertIn("error", json.loads(c.getresponse().read()))
        c.close()

    def test_only_this_computer_and_port_is_exclusive(self):
        self.assertEqual(self.server.server_address[0], "127.0.0.1")
        with socket.socket() as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            with self.assertRaises(OSError):
                s.bind(("127.0.0.1", self.port))


class Translations(unittest.TestCase):
    def test_every_text_has_english(self):
        root, en = Path(__file__).parent, json.loads((core.UI / "en.json").read_text(encoding="utf-8"))
        used = {x for f in ("app.py", "core.py", "workshop.py", "steam_worker.py") for x in re.findall(r'\bT\("([^"]+)"', (root / f).read_text(encoding="utf-8"))}
        js = (core.UI / "app.js").read_text(encoding="utf-8")
        used |= set(re.findall(r'(?<![\w.$])t\("([^"]+)"\)', js))
        self.assertEqual(used - set(en), set())
        for pl, txt in en.items():
            self.assertEqual(sorted(re.findall(r"\{\w+\}", pl)), sorted(re.findall(r"\{\w+\}", txt)), pl)
            self.assertNotRegex(txt, "[żźćńółęąśŻŹĆŃÓŁĘĄŚ]")


if __name__ == "__main__":
    unittest.main()
