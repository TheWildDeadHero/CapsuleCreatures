@echo off
rem Upgrades a game made with an older release to this release's formats (D-41): engine\tools\migrate_project.py,
rem the same upgrade the Studio offers when it opens such a game. The changed files are copied to the game's
rem upgrade-backups\ first.
setlocal
if "%~1"=="" goto usage_error
if "%~1"=="-h" goto help
if "%~1"=="--help" goto help
if not exist "%~dp0engine\tools\migrate_project.py" goto missing
set "py=python"
where py >nul 2>nul && set "py=py -3"
if exist "%~dp0toolkit\.venv\Scripts\python.exe" set "py="%~dp0toolkit\.venv\Scripts\python.exe""
%py% "%~dp0engine\tools\migrate_project.py" %*
exit /b %errorlevel%
:missing
echo error: engine\ is not checked out; run: git submodule update --init --recursive 1>&2
exit /b 1
:usage_error
echo error: give the game's folder (try --help) 1>&2
exit /b 2
:help
echo usage: migrate.cmd GAME [--check] [--no-backup]
echo GAME: the game's folder (GAME\reference\project.json), as build.cmd --game takes it.
echo --check lists what would change and writes nothing (exit 3 when an upgrade is pending).
echo --no-backup skips the copies in GAME\upgrade-backups\ (a game under version control, say).
exit /b 0
