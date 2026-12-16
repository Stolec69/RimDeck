"""Buduje RimDeck.exe i paczkę do publikacji: release/RimDeck-<wersja>.zip oraz sumę SHA-256."""
import hashlib
import subprocess
import sys
import zipfile
from importlib import metadata
from pathlib import Path

from core import VERSION

ROOT = Path(__file__).parent
OUT, REL = ROOT / "build/out", ROOT / "release"
BUNDLED = ["pywebview", "pythonnet", "clr_loader", "bottle", "proxy_tools", "typing_extensions", "cffi", "pycparser", "pyinstaller"]
# Krótka instrukcja zamiast README z GitHuba: licencja gry nie pozwala reklamować wpłat w samym programie.
README = f"""RimDeck {VERSION}, an unofficial mod manager for RimWorld

EN: Start Steam, then run RimDeck.exe. Keep this folder in a place you can write to, for example Documents.
    To uninstall, delete the folder. Settings, sets and backups are in the "data" subfolder.

PL: Włącz Steama, a potem RimDeck.exe. Trzymaj ten folder w miejscu, w którym możesz zapisywać, np. w Dokumentach.
    Aby odinstalować, usuń folder. Ustawienia, zestawy i kopie są w podfolderze "data".

Help and source code: https://github.com/Stolec69/RimDeck

Portions of the materials used to create this content/mod are trademarks and/or copyrighted works of Ludeon Studios Inc.
All rights reserved by Ludeon. This content/mod is not official and is not endorsed by Ludeon.
""".replace("\n", "\r\n")


def version_file():
    nums = tuple(int(x) for x in VERSION.split(".")) + (0,)
    text = {"FileDescription": "RimDeck, unofficial mod manager for RimWorld", "ProductName": "RimDeck", "FileVersion": VERSION, "ProductVersion": VERSION,
            "OriginalFilename": "RimDeck.exe", "LegalCopyright": "GPL-3.0"}
    rows = ", ".join(f"StringStruct({k!r}, {v!r})" for k, v in text.items())
    path = ROOT / "build/version.txt"
    path.parent.mkdir(exist_ok=True)
    path.write_text(f"VSVersionInfo(ffi=FixedFileInfo(filevers={nums}, prodvers={nums}), kids=[StringFileInfo([StringTable('040904B0', [{rows}])]), "
                    "VarFileInfo([VarStruct('Translation', [1033, 1200])])])", encoding="utf-8")
    return path


def notices():
    """Licencje bibliotek, które są w środku programu."""
    parts = ["RimDeck contains the components below. Each keeps its own license.\n"]
    for name in BUNDLED:
        d = metadata.distribution(name)
        files = [f for f in d.files or [] if ".dist-info" in str(f) and any(w in f.name.upper() for w in ("LICENSE", "COPYING", "NOTICE"))]
        body = "\n\n".join(f.locate().read_text(encoding="utf-8", errors="replace") for f in files)
        parts.append(f"{'=' * 70}\n{name} {d.version}\n{'=' * 70}\n{body or 'License: ' + (d.metadata.get('License') or 'see the project page on pypi.org')}\n")
    parts.append(f"{'=' * 70}\nPython {sys.version.split()[0]}\n{'=' * 70}\n{(Path(sys.base_prefix) / 'LICENSE.txt').read_text(encoding='utf-8', errors='replace')}\n")
    parts.append(f"{'=' * 70}\nMicrosoft Edge WebView2 SDK\n{'=' * 70}\nCopyright (C) Microsoft Corporation. License: https://www.nuget.org/packages/Microsoft.Web.WebView2/\n")
    return "\n".join(parts)


def check_private(files):
    """Paczka nie może zawierać ścieżek z komputera, na którym powstała."""
    home = str(Path.home())
    marks = [m.encode(enc) for m in (home, home.replace("\\", "/"), home.replace("\\", "\\\\")) for enc in ("utf-8", "utf-16-le")]
    for name, data in files.items():
        if any(m.lower() in data.lower() for m in marks):
            sys.exit(f"STOP: {name} zawiera ścieżkę do folderu użytkownika.")


def main():
    subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onefile", "--windowed", "--noupx", "--name", "RimDeck",
                    "--icon", str(ROOT / "icon.ico"), "--add-data", f"{ROOT / 'ui'};ui", "--exclude-module", "PIL", "--version-file", str(version_file()),
                    "--distpath", str(OUT), "--workpath", str(ROOT / "build/work"), "--specpath", str(ROOT / "build"), str(ROOT / "app.py")], check=True)
    files = {"RimDeck.exe": (OUT / "RimDeck.exe").read_bytes(), "LICENSE.txt": (ROOT / "LICENSE").read_bytes(), "README.txt": README.encode(), "THIRD-PARTY-NOTICES.txt": notices().encode()}
    check_private(files)
    REL.mkdir(exist_ok=True)
    pack = REL / f"RimDeck-{VERSION}.zip"
    with zipfile.ZipFile(pack, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr("RimDeck/" + name, data)
    digest = hashlib.sha256(pack.read_bytes()).hexdigest()
    Path(str(pack) + ".sha256").write_text(f"{digest}  {pack.name}\n", encoding="ascii", newline="\n")
    print(pack.name, pack.stat().st_size, digest)


if __name__ == "__main__":
    main()
