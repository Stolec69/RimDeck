"""Osobny proces rozmawiający ze Steamem przez oficjalną bibliotekę steam_api64.dll z gry.

Osobny, bo Steam pokazuje „w grze” tak długo, jak żyje proces, który się z nim połączył.
Wejście i wyjście: po jednej linii JSON. Kończy się sam, gdy nie ma nic do roboty.
"""
import ctypes
import json
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
from ctypes import POINTER, byref, c_bool, c_char, c_int, c_uint32, c_uint64, c_void_p

from core import APPID, DATA, T

IDLE_SECONDS = 15
DLL = "steam_api64.dll"
SUBSCRIBED, INSTALLED, NEEDS_UPDATE, DOWNLOADING, PENDING = 1, 4, 8, 16, 32


class Ugc:
    def __init__(self, dll_path):
        os.environ["SteamAppId"] = os.environ["SteamGameId"] = APPID
        self.dll = dll = ctypes.CDLL(dll_path)
        err = (c_char * 1024)()
        if hasattr(dll, "SteamAPI_InitFlat"):
            dll.SteamAPI_InitFlat.restype = c_int
            ok = dll.SteamAPI_InitFlat(byref(err)) == 0
        else:
            dll.SteamAPI_Init.restype = c_bool
            ok = dll.SteamAPI_Init()
        if not ok:
            raise RuntimeError(T("Steam nie odpowiada. Uruchom Steama i zaloguj się.") + " " + err.value.decode("utf-8", "replace"))
        self.ugc = None
        for n in range(40, 13, -1):
            get = getattr(dll, f"SteamAPI_SteamUGC_v{n:03d}", None)
            if get:
                get.restype = c_void_p
                self.ugc = get()
                break
        if not self.ugc:
            raise RuntimeError(T("Ta wersja biblioteki Steama nie obsługuje Warsztatu."))

    def _call(self, name, restype, types, *args):
        f = getattr(self.dll, "SteamAPI_ISteamUGC_" + name)
        f.restype, f.argtypes = restype, [c_void_p, *types]
        return f(self.ugc, *args)

    def subscribe(self, i):
        self._call("SubscribeItem", c_uint64, [c_uint64], i)
        self._call("DownloadItem", c_bool, [c_uint64, c_bool], i, True)

    def unsubscribe(self, i):
        self._call("UnsubscribeItem", c_uint64, [c_uint64], i)

    def subscribed(self):
        n = self._call("GetNumSubscribedItems", c_uint32, [c_bool], True)
        arr = (c_uint64 * max(n, 1))()
        n = self._call("GetSubscribedItems", c_uint32, [POINTER(c_uint64), c_uint32, c_bool], arr, n, True)
        return [str(x) for x in arr[:n]]

    def state(self, i):
        s = self._call("GetItemState", c_uint32, [c_uint64], i)
        done, total = c_uint64(), c_uint64()
        self._call("GetItemDownloadInfo", c_bool, [c_uint64, POINTER(c_uint64), POINTER(c_uint64)], i, byref(done), byref(total))
        return s, done.value, total.value

    def pump(self):
        self.dll.SteamAPI_RunCallbacks()

    def close(self):
        self.dll.SteamAPI_Shutdown()


def worker_main():
    """Pętla procesu roboczego. Ładuje zawsze tę samą kopię biblioteki, więc z zewnątrz nie da się podać innej."""
    def say(**k):
        sys.stdout.write(json.dumps(k) + "\n")
        sys.stdout.flush()

    inbox = queue.Queue()

    def reader():
        for line in sys.stdin:
            inbox.put(json.loads(line))
        inbox.put(None)

    threading.Thread(target=reader, daemon=True).start()
    try:
        steam = Ugc(str(DATA / DLL))
    except Exception as e:
        say(error=str(e))
        return
    say(ready=True)
    jobs, last = {}, time.time()  # wid -> (op, czas startu)
    running = True
    while running:
        while not inbox.empty():
            msg = inbox.get()
            if msg is None:
                running = False
                break
            last = time.time()
            if msg["op"] == "list":
                say(subscribed=steam.subscribed())
            for w in msg.get("ids", []):
                (steam.subscribe if msg["op"] == "install" else steam.unsubscribe)(int(w))
                jobs[w] = (msg["op"], time.time())
        steam.pump()
        for w, (op, started) in list(jobs.items()):
            s, done, total = steam.state(int(w))
            if op == "install":
                finished = s & INSTALLED and s & SUBSCRIBED and not s & (NEEDS_UPDATE | DOWNLOADING | PENDING)
            else:
                finished = not s & SUBSCRIBED
            # pobieranie może trwać długo, ale brak jakiejkolwiek reakcji przez 60 s to błąd
            stuck = not finished and time.time() - started > 60 and not s & (SUBSCRIBED | DOWNLOADING | PENDING) and op == "install"
            say(wid=w, op=op, status="done" if finished else "error" if stuck else "work", done=done, total=total)
            if finished or stuck:
                del jobs[w]
            last = time.time()
        if not jobs and time.time() - last > IDLE_SECONDS:
            break
        time.sleep(0.4)
    steam.close()


class Steam:
    """Strona programu: uruchamia proces roboczy na żądanie i zbiera postęp."""

    def __init__(self, game):
        self.game, self.proc, self.jobs, self.error = game, None, {}, ""
        self.subscribed = None
        self.lock = threading.Lock()

    def _start(self):
        src = self.game / DLL
        if not src.exists():
            src = next(self.game.glob("*_Data/Plugins/**/" + DLL), None)
        if not src:
            raise RuntimeError(T("Nie znalazłem biblioteki Steama w folderze gry."))
        DATA.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, DATA / DLL)  # kopia, żeby nie blokować pliku podczas aktualizacji gry
        cmd = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, str(DATA.parent / "app.py")]
        self.error = ""
        self.proc = subprocess.Popen([*cmd, "--steam-worker"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     text=True, encoding="utf-8", creationflags=subprocess.CREATE_NO_WINDOW)
        threading.Thread(target=self._read, args=(self.proc,), daemon=True).start()

    def _read(self, proc):
        for line in proc.stdout:
            if not line.startswith("{"):  # biblioteka Steama czasem wypisuje wlasne komunikaty
                continue
            msg = json.loads(line)
            if "wid" in msg:
                self.jobs[msg["wid"]] = {**self.jobs.get(msg["wid"], {}), **msg}
            elif "error" in msg:
                self.error = msg["error"]
            elif "subscribed" in msg:
                self.subscribed = msg["subscribed"]
        proc.wait()
        with self.lock:
            if self.proc is proc:
                self.proc = None
            for j in self.jobs.values():
                if j["status"] == "work":
                    j["status"] = "error"
                    self.error = self.error or T("Połączenie ze Steamem zostało przerwane.")

    def send(self, op, ids=(), names=None):
        with self.lock:
            if self.proc is None or self.proc.poll() is not None:
                self._start()
            for w in ids:
                self.jobs[w] = {"wid": w, "op": op, "status": "work", "done": 0, "total": 0, "name": (names or {}).get(w, w)}
            self.proc.stdin.write(json.dumps({"op": op, "ids": list(ids)}) + "\n")
            self.proc.stdin.flush()
