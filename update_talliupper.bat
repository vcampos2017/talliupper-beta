@echo off
rem Double-click to stop TalliUpper, pull the latest code, and start it again.
rem All the work is in Update-TalliUpper.ps1 next to this file.
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0Update-TalliUpper.ps1" -PauseAtEnd %*
