# Crea/reemplaza el acceso directo OperaMar.lnk DENTRO de la carpeta del proyecto.
$ErrorActionPreference = "Stop"

$proyecto = Split-Path -Parent $MyInvocation.MyCommand.Path
$lnk = Join-Path $proyecto "OperaMar.lnk"
$launcher = Join-Path $proyecto "iniciar_windows.bat"

if (-not (Test-Path $launcher)) {
  Write-Error "No se encontró el lanzador: $launcher"
}

$wsh = New-Object -ComObject WScript.Shell
$sc = $wsh.CreateShortcut($lnk)
$sc.TargetPath = $launcher
$sc.WorkingDirectory = $proyecto
$sc.WindowStyle = 1
$sc.Description = "OperaMar - ventanas operacionales maritimas"
$sc.IconLocation = "$env:SystemRoot\System32\imageres.dll,109"
$sc.Save()

Write-Host "Acceso directo creado:"
Write-Host "  $lnk"
Write-Host "Apunta a: iniciar_windows.bat (venv + dependencias automaticas)"
