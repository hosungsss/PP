param([Parameter(Mandatory)][string]$Installer,
      [Parameter(Mandatory)][ValidatePattern('^[a-fA-F0-9]{40}$')][string]$Thumbprint,
      [Parameter(Mandatory)][ValidatePattern('^https://')][string]$TimestampUrl)
$ErrorActionPreference = 'Stop'
$file = (Resolve-Path -LiteralPath $Installer).Path
if ((Split-Path $file -Leaf) -ne 'PpalliPpalli-Setup-2.4.1-x64.exe') { throw 'Unexpected filename' }
$tool = (Get-Command signtool.exe -CommandType Application).Source
& $tool sign /sha1 $Thumbprint /fd SHA256 /tr $TimestampUrl /td SHA256 $file
if ($LASTEXITCODE -ne 0) { throw 'Signing failed' }
& $tool verify /pa /v $file
if ($LASTEXITCODE -ne 0) { throw 'Signature verification failed' }
Get-FileHash -Algorithm SHA256 -LiteralPath $file
