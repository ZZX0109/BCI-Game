param(
    [string]$Prompt,
    [string]$PromptFile,
    [Parameter(Mandatory = $true)][string]$Workdir,
    [ValidateSet('build','edit','plan','yolo','guarded')][string]$Mode = 'yolo',
    [switch]$Json
)

$ErrorActionPreference = 'Stop'
if ([string]::IsNullOrWhiteSpace($Prompt)) {
    if ([string]::IsNullOrWhiteSpace($PromptFile)) {
        throw 'Provide -Prompt or -PromptFile.'
    }
    $Prompt = Get-Content -Raw -LiteralPath $PromptFile
}
$sourceConfig = 'C:\Users\Ait\.zcode\v2\provider_config.json'
$builtinConfig = 'C:\Users\Ait\.zcode\v2\runtime\provider\windows-x86_64\3.17.2\endpoint-78d7c3bef4024722642626fe3669a799\zcode-builtin.json'
$node = 'C:\Users\Ait\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\node\bin\node.exe'
$cli = 'D:\SoftwareManagement\Zcode\resources\glm\zcode.cjs'
$temporaryConfig = Join-Path $env:TEMP (('zcode-glm-' + [guid]::NewGuid().ToString('N') + '.json'))

try {
    $config = Get-Content -Raw -LiteralPath $sourceConfig | ConvertFrom-Json
    $config.config.providerOrder = @('new-provider')
    $config.config.providerConfigRules.providerRules = @(
        $config.config.providerConfigRules.providerRules | Where-Object providerId -eq 'new-provider'
    )
    $config.config.modelConfigRules.providerModelRules = @(
        $config.config.modelConfigRules.providerModelRules | Where-Object providerId -eq 'new-provider'
    )
    foreach ($rule in $config.config.modelConfigRules.providerModelRules) {
        $rule.config.enabled = ($rule.modelId -eq 'glm-5.3-flash')
    }
    $config | ConvertTo-Json -Depth 20 | Set-Content -LiteralPath $temporaryConfig -Encoding utf8NoBOM

    Remove-Item Env:GIT_CONFIG_COUNT -ErrorAction SilentlyContinue
    $env:ZCODE_BUILTIN_PROVIDER_CONFIG_FILE = $builtinConfig
    $env:ZCODE_PERSONAL_PROVIDER_CONFIG_FILE = $temporaryConfig

    $arguments = @(
        $cli, '--prompt', $Prompt, '--cwd', $Workdir,
        '--mode', $Mode, '--surface', 'terminal', '--no-color'
    )
    if ($Json) { $arguments += '--json' }
    & $node @arguments
    exit $LASTEXITCODE
}
finally {
    Remove-Item -LiteralPath $temporaryConfig -Force -ErrorAction SilentlyContinue
}
