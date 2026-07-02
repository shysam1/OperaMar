@echo off
rem Regenera el acceso directo OperaMar.lnk dentro de esta carpeta y lo abre.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0crear_acceso_directo.ps1"
start "" "%~dp0OperaMar.lnk"
