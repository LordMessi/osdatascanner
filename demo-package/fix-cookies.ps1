# Patches the demo images already loaded in Docker Desktop, so admin and report use their own
# cookie names (fixes "CSRF token from POST incorrect" when signing in to the report module).
# Builds two small layers on top of the existing images and keeps the same image names, so
# docker-compose.yml needs no change. Safe to run more than once.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
. "$PSScriptRoot\config\check-docker.ps1"

$context = (docker context show).Trim()
if ($context -notin @("desktop-linux", "default")) {
    Write-Error "Docker is set to use '$context', not Docker Desktop. Run: docker context use desktop-linux"
}

foreach ($module in "admin", "report") {
    $image = "osdatascanner-demo/${module}:2026-12-16c"
    docker image inspect $image *> $null
    if ($LASTEXITCODE -ne 0) {
        Write-Error "$image is not loaded. Run .\start.ps1 first."
    }
    $file = "/code/src/os2datascanner/projects/$module/default-settings.toml"
    $dockerfile = @"
FROM $image
USER root
RUN sed -i -e 's/^SESSION_COOKIE_NAME = "sessionid"$/SESSION_COOKIE_NAME = "osds_${module}_sessionid"/' $file \
 && (grep -q '^CSRF_COOKIE_NAME' $file || sed -i '/^SESSION_COOKIE_NAME/a CSRF_COOKIE_NAME = "osds_${module}_csrftoken"' $file) \
 && grep -n 'COOKIE_NAME' $file
USER os2ds_${module}:os2ds_${module}
"@
    Write-Host "Patching $image ..."
    $dockerfile | docker build --quiet --tag $image -
    if ($LASTEXITCODE -ne 0) { Write-Error "Patching $image failed." }
}

Write-Host "Restarting admin, report and report-events ..."
docker compose up -d --force-recreate admin report report-events
Write-Host "Done. Clear the browser's cookies for localhost (or use a private window) and sign in again."
