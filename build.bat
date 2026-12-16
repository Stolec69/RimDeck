@echo off
rem Testuje, buduje paczke w release\ i kopiuje program do dist\. Folder z danymi w dist\ zostaje nietkniety.
cd /d "%~dp0"
if not exist .venv py -3 -m venv .venv
.venv\Scripts\python -m pip install -q --upgrade pip || exit /b 1
.venv\Scripts\python -m pip install -q -r requirements.txt || exit /b 1
.venv\Scripts\python -X utf8 test_rimdeck.py || exit /b 1
.venv\Scripts\python -X utf8 release.py || exit /b 1
if not exist dist mkdir dist
copy /y build\out\RimDeck.exe dist\RimDeck.exe
