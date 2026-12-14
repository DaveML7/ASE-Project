<#
.SYNOPSIS
  Makes this Windows account trust the project's private CA, so the browser opens
  https://localhost:8443 without the "not secure" warning.

.DESCRIPTION
  `init` creates a private CA when the stack starts and signs the gateway's certificate with it
  (the certificate is valid for localhost). The CA certificate is public: this script copies it
  out of the running gateway container and adds it to YOUR trusted root authorities (current user
  only, no administrator rights). Windows asks you to confirm once.

  Run it from the project folder, with the backend running:   .\scripts\trust-gateway-certificate.ps1
  Run it again after `docker compose down -v` (a new CA is created) and to undo it:  -Remove

  Only for your own development machine: whoever can read the CA's private key (the Docker volume
  config_master) could issue certificates that this browser trusts, so remove it when you are done.
  Edge and Chrome use the Windows store; Firefox needs security.enterprise_roots.enabled = true.
#>
param([switch]$Remove)

$ErrorActionPreference = "Stop"
$name = "monster-tamers-ca"

# An older CA of the same name (from before `down -v`) must not stay trusted.
$ErrorActionPreference = "Continue"   # "not found" is not an error here
certutil -user -delstore Root $name *> $null
$ErrorActionPreference = "Stop"
if ($Remove) {
    Write-Host "Removed '$name' from the trusted root authorities of this user."
    return
}

$file = Join-Path $env:TEMP "$name.crt"
docker compose cp gateway:/run/app-config/ca.crt $file
if (-not (Test-Path $file)) { throw "Could not copy the CA: is the backend running (docker compose up -d --wait)?" }
certutil -user -addstore Root $file
Remove-Item $file
Write-Host "Done. Restart the browser, then open http://localhost:8000 - no certificate warning."
