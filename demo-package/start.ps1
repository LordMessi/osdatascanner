# Starts the OSdatascanner demo: loads the images the first time, then starts everything.
#   .\start.ps1              opens the admin module in your browser when ready
#   .\start.ps1 -NoBrowser   doesn't
param([switch]$NoBrowser)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

# The demo runs in Docker Desktop on this PC, not on a remote Docker engine
. "$PSScriptRoot\config\check-docker.ps1"
docker info *> $null
if ($LASTEXITCODE -ne 0) { throw "Docker Desktop is not running. Start it and try again." }

foreach ($image in "osdatascanner-demo/admin:2026-12-16f", "osdatascanner-demo/report:2026-12-16f") {
    docker image inspect $image *> $null
    if ($LASTEXITCODE -ne 0) {
        Write-Host "Loading the OSdatascanner images (about 1 GB, takes a few minutes)..."
        docker load -i "$PSScriptRoot\images\osds-images.tar.gz"
        if ($LASTEXITCODE -ne 0) { throw "Loading the images failed." }
        break
    }
}

docker compose up -d
if ($LASTEXITCODE -ne 0) { throw "Starting the demo failed. See: docker compose logs" }

Write-Host "Waiting for the admin and report modules..."
foreach ($url in "http://localhost:8020/", "http://localhost:8030/") {
    $ready = $false
    for ($i = 0; $i -lt 90 -and -not $ready; $i++) {
        try {
            Invoke-WebRequest -Uri $url -UseBasicParsing -MaximumRedirection 0 -TimeoutSec 5 *> $null
            $ready = $true
        } catch {
            if ($_.Exception.Response) { $ready = $true } else { Start-Sleep -Seconds 2 }
        }
    }
    if (-not $ready) { throw "$url did not answer. See: docker compose logs" }
}

Write-Host ""
Write-Host "Ready:"
Write-Host "  Admin module:  http://localhost:8020/"
Write-Host "  Report module: http://localhost:8030/"
if (-not $NoBrowser) { Start-Process "http://localhost:8020/" }
