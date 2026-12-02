$ErrorActionPreference = "Stop"
$root = Get-Location

Push-Location .\frontend
npm ci
if ($LASTEXITCODE -ne 0) { throw "Dependency installation failed" }

npm run build
if ($LASTEXITCODE -ne 0) { throw "Frontend build failed" }
Pop-Location

$stage = Join-Path $env:TEMP ("accelerator-" + [guid]::NewGuid().ToString("N"))

New-Item -ItemType Directory -Path "$stage\backend" -Force | Out-Null
New-Item -ItemType Directory -Path "$stage\frontend" -Force | Out-Null

Copy-Item .\backend\app "$stage\backend\app" -Recurse
Copy-Item .\backend\requirements.txt "$stage\requirements.txt"
Copy-Item .\frontend\dist "$stage\frontend\dist" -Recurse

$zip = "$stage.zip"
Compress-Archive -Path "$stage\*" -DestinationPath $zip

Write-Output "Deployment archive: $zip"