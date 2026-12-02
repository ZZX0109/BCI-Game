[CmdletBinding()]
param([Parameter(ValueFromRemainingArguments = $true)][string[]]$Forwarded)
$ErrorActionPreference = 'Stop'
$Root = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
& python.exe (Join-Path $PSScriptRoot 'role_blackboard.py') --root $Root --role deepseek @Forwarded
exit $LASTEXITCODE
