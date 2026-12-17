# Sets the password of a demo user, asked for twice.
#   .\set-password.ps1 ux-review            (admin module)
#   .\set-password.ps1 ux-review -Report    (report module)
# Works in Windows PowerShell 5.1 and PowerShell 7. The password is sent to the container
# through standard input (base64-encoded), never on a command line or in an environment
# variable, so no quoting can break it and it doesn't show up in process lists.
param(
    [Parameter(Mandatory = $true)][string]$User,
    [switch]$Report
)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
. "$PSScriptRoot\config\check-docker.ps1"

function Read-Password([string]$Prompt) {
    $secure = Read-Host -Prompt $Prompt -AsSecureString
    $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
    try { return [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr) }
    finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr) }
}

$password = Read-Password "New password"
if ($password -ne (Read-Password "New password again")) {
    Write-Host "The passwords differ. Nothing was changed."
    exit 1
}

function ConvertTo-B64([string]$Text) {
    [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($Text))
}
$userB64 = ConvertTo-B64 $User
$passwordB64 = ConvertTo-B64 $password
$password = $null

if ($Report) {
    $service = "report"
    # In the report module people sign in with their account's username
    $find = "from os2datascanner.projects.report.organizations.models import Account`n" +
            "a = Account.objects.filter(username=name).first()`n" +
            "user = a.user if a else None"
} else {
    $service = "admin"
    $find = "from django.contrib.auth import get_user_model`n" +
            "user = get_user_model().objects.filter(username=name).first()"
}

# Only ASCII and no double quotes, so Windows PowerShell can pipe it as it is
$code = @"
import base64, sys
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
name = base64.b64decode('$userB64').decode('utf-8')
password = base64.b64decode('$passwordB64').decode('utf-8')
$find
if user is None:
    sys.exit('No user called ' + name + ' in the $service module.')
try:
    validate_password(password, user)
except ValidationError as e:
    sys.exit('Password not accepted: ' + ' '.join(e.messages))
user.set_password(password)
user.save()
print('Password set for ' + name + ' in the $service module.')
"@

$code | docker compose exec -T $service python manage.py shell
exit $LASTEXITCODE
