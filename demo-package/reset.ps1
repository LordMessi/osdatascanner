# Removes the demo's containers and database, so the next start.ps1 begins from the original
# demo data again. Everything you changed in the demo is lost.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
. "$PSScriptRoot\config\check-docker.ps1"
$answer = Read-Host "This deletes all changes made in the demo. Type YES to continue"
if ($answer -ne "YES") { Write-Host "Nothing was changed."; exit }
docker compose down -v
Write-Host "Done. Run start.ps1 to start from the original demo data."
