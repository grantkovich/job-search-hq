@echo off
rem Job Search HQ on this Windows computer: runs scripts\local.ps1 (see docs\local.md).
rem In PowerShell, in this folder, type:  .\local help
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\local.ps1" %*
exit /b %errorlevel%
