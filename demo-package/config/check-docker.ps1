# Stops a package script unless Docker points at Docker Desktop on this PC. Without this check,
# a script run on a PC whose Docker points at another machine would act on that machine.
$context = (docker context show).Trim()
if ($context -notin "desktop-linux", "default") {
    throw "Docker is set to use '$context', not Docker Desktop. Run: docker context use desktop-linux"
}
