# Stops the demo. The data is kept; start it again with start.ps1.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
. "$PSScriptRoot\config\check-docker.ps1"
docker compose stop
