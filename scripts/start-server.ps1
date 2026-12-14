param([Parameter(ValueFromRemainingArguments = $true)][string[]]$ServerArgs)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$env:PYTHONFAULTHANDLER = '1'
$env:PYTHONNOUSERSITE = '1'
Remove-Item Env:PYTHONHOME, Env:PYTHONPATH, Env:PIP_TARGET, Env:PIP_PREFIX, Env:PIP_USER -ErrorAction SilentlyContinue
$env:PIP_CONFIG_FILE = 'NUL'
try {
    $runtime = if ($env:MIRAI_PARAKEET_RUNTIME) { $env:MIRAI_PARAKEET_RUNTIME.ToLowerInvariant() } else { 'auto' }
    if ($runtime -notin @('auto', 'native', 'wsl')) { throw 'MIRAI_PARAKEET_RUNTIME must be auto, native or wsl.' }
    $python = $null
    if ($runtime -ne 'wsl') {
        $candidates = @($env:MIRAI_PARAKEET_PYTHON, $env:PARAKEET_ASR_PYTHON)
        foreach ($folder in @('.runtime-native\venv', 'env', '.venv', 'venv', '.')) {
            $candidates += Join-Path $root "$folder\Scripts\python.exe"
        }
        $candidates += @(Get-Command python.exe -All -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source)
        foreach ($candidate in ($candidates | Select-Object -Unique)) {
            if (-not $candidate -or $candidate -like '*\Microsoft\WindowsApps\*' -or -not (Test-Path -LiteralPath $candidate)) { continue }
            & $candidate -c 'import torch; from nemo.collections.asr.models import ASRModel'
            if ($LASTEXITCODE -eq 0) { $python = $candidate; break }
        }
        if ($env:MIRAI_PARAKEET_PYTHON -and $python -ne $env:MIRAI_PARAKEET_PYTHON) {
            throw 'The explicit MIRAI_PARAKEET_PYTHON could not import NeMo. Fix the environment or remove the override.'
        }
    }
    if ($python) {
        if (-not $env:MIRAI_PARAKEET_HOME) { $env:MIRAI_PARAKEET_HOME = Join-Path $root '.runtime-native' }
        if (-not $env:HF_HOME) { $env:HF_HOME = Join-Path $env:MIRAI_PARAKEET_HOME 'cache\huggingface' }
        & $python -c 'import fastapi, uvicorn, multipart, webrtcvad, imageio_ffmpeg'
        if ($LASTEXITCODE -ne 0) {
            Write-Host '[SETUP] Installing HTTP server dependencies...'
            & $python -m pip install -r (Join-Path $root 'requirements-server.txt')
            if ($LASTEXITCODE -ne 0) { throw 'Could not install server dependencies.' }
        }
        Write-Host "Python: $python"
        & $python -u (Join-Path $root 'mirai_parakeet_server.py') @ServerArgs
        exit $LASTEXITCODE
    }
    $registration = Join-Path $root '.runtime\distro.txt'
    if ($runtime -eq 'native' -or -not (Test-Path -LiteralPath $registration)) {
        throw 'No Parakeet environment found. Run install_parakeet_existing.bat or install_parakeet.bat first.'
    }
    $distro = (Get-Content -LiteralPath $registration -Raw).Trim()
    $forward = @('MIRAI_PARAKEET_API_KEY', 'MIRAI_PARAKEET_HOST', 'MIRAI_PARAKEET_PORT',
                 'MIRAI_PARAKEET_MODEL', 'MIRAI_PARAKEET_DEVICE', 'MIRAI_PARAKEET_MAX_UPLOAD_MIB', 'MIRAI_PARAKEET_GLOSSARY_BOOST',
                 'MIRAI_PARAKEET_MODEL_DIR/p', 'MIRAI_PARAKEET_GLOSSARY/p')
    $env:WSLENV = (@($env:WSLENV) + $forward | Where-Object { $_ }) -join ':'
    $linuxRoot = & wsl.exe -d $distro -u root -- wslpath -a -u $root
    if ($LASTEXITCODE -ne 0) { throw 'Cannot access the installed WSL environment.' }
    $linuxRoot = ($linuxRoot | Select-Object -Last 1).Trim()
    Write-Host 'WSL networking: localhost is forwarded. LAN access requires mirrored networking or Windows port forwarding.'
    $script = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'start-server-linux.sh')).Replace("`r`n", "`n")
    # Preserve flags as argv rather than inserting them into shell source.
    $script | & wsl.exe -d $distro -u root -- bash -s -- $linuxRoot @ServerArgs
    exit $LASTEXITCODE
} catch {
    Write-Host "ERROR: $($_.Exception.Message)" -ForegroundColor Red
    exit 1
}
