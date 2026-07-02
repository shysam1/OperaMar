@echo off
rem Genera dist\OperaMar_entrega_YYYYMMDD.zip listo para enviar al cliente.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0empaquetar_entrega.ps1"
if errorlevel 1 pause
