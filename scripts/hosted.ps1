# Runs one job on the hosted (Neon) database. It asks for the address, shows it as dots, never saves
# or prints it, and forgets it when the job ends.
#
#   powershell -ExecutionPolicy Bypass -File scripts\hosted.ps1 copy-preview   what would be copied
#   powershell -ExecutionPolicy Bypass -File scripts\hosted.ps1 copy           first copy, into an empty database
#   powershell -ExecutionPolicy Bypass -File scripts\hosted.ps1 migrate        after an update that adds tables
#   powershell -ExecutionPolicy Bypass -File scripts\hosted.ps1 refresh        new weather
#   powershell -ExecutionPolicy Bypass -File scripts\hosted.ps1 status         when each source was last read
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("copy-preview", "copy", "migrate", "refresh", "status")]
    [string]$Job
)

$jobs = @{
    "copy-preview" = @("-m", "scripts.copy_to_hosted", "--dry-run")
    "copy"         = @("-m", "scripts.copy_to_hosted")
    "migrate"      = @("-m", "backend.migrate_real_data")
    "refresh"      = @("-m", "scripts.ingest", "refresh")
    "status"       = @("-m", "scripts.ingest", "status")
}

$code = 1
Push-Location (Split-Path $PSScriptRoot -Parent)
try {
    $secret = Read-Host "Neon connection string (direct, not pooled)" -AsSecureString
    $address = [System.Net.NetworkCredential]::new("", $secret).Password.Trim()
    if ($address -notmatch "^postgres(ql)?://") {
        Write-Host "That is not a connection string. It starts with postgresql://"
    }
    elseif ($address -match "-pooler\.") {
        Write-Host "That is the pooled address, which is for the website. In Neon, switch Connection pooling off and copy again."
    }
    else {
        Remove-Item Env:PAHADLINK_DB_PATH -ErrorAction SilentlyContinue
        $env:DATABASE_URL = $address
        & .\venv\Scripts\python.exe $jobs[$Job]
        $code = $LASTEXITCODE
    }
}
finally {
    Remove-Item Env:DATABASE_URL -ErrorAction SilentlyContinue
    Remove-Variable address, secret -ErrorAction SilentlyContinue
    Pop-Location
}
exit $code
