<# : Creates a new KiCad project. Put this file in the folder with all your PCB-xxxx folders.
@echo off
setlocal
title New KiCad project
set "BM_FILE=%~f0"
set "BM_FOLDER=%~dp0"
set "BM_NUMBER=%~1"
set "BM_NAME=%~2"
powershell -NoLogo -NoProfile -ExecutionPolicy Bypass -Command "& ([ScriptBlock]::Create([IO.File]::ReadAllText($env:BM_FILE)))"
exit /b %errorlevel%
#>
