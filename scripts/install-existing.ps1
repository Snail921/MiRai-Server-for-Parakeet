param(
    [string]$PythonPath,
    [switch]$CheckOnly
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$state = Join-Path $root '.runtime-native'
$logs = Join-Path $root 'logs'
New-Item -ItemType Directory -Force -Path $state, $logs | Out-Null
Start-Transcript -Path (Join-Path $logs 'install-existing.log') -Append | Out-Null

function Invoke-Python {
    param([string]$Executable, [string[]]$Arguments)
    & $Executable @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Python command failed (exit $LASTEXITCODE): $($Arguments -join ' ')" }
}
function Get-Probe {
    param([string]$Executable, [switch]$Torch)
    $arguments = @((Join-Path $PSScriptRoot 'probe_environment.py'))
    if ($Torch) { $arguments += '--torch' }
    $result = & $Executable @arguments
    if ($LASTEXITCODE -ne 0) { throw "Could not inspect Python: $Executable" }
    return ($result | Select-Object -Last 1 | ConvertFrom-Json)
}
try {
    Write-Host 'Existing Windows environment setup (experimental native NeMo path).'
    Write-Host 'The WSL installer and its environment will be kept.'
    $env:PYTHONNOUSERSITE = '1'
    $env:PYTHONFAULTHANDLER = '1'
    Remove-Item Env:PYTHONPATH, Env:PYTHONHOME -ErrorAction SilentlyContinue
    Remove-Item Env:PIP_TARGET, Env:PIP_PREFIX, Env:PIP_USER -ErrorAction SilentlyContinue
    $env:PIP_CONFIG_FILE = 'NUL'
    $candidates = @()
    if ($PythonPath) {
        $candidates = @($PythonPath)
    } else {
        if ($env:VIRTUAL_ENV) { $candidates += Join-Path $env:VIRTUAL_ENV 'Scripts\python.exe' }
        if ($env:CONDA_PREFIX) { $candidates += Join-Path $env:CONDA_PREFIX 'python.exe' }
        $candidates += @(Get-Command python.exe -All -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source)
        if (Get-Command py.exe -ErrorAction SilentlyContinue) {
            $launcherOutput = & py.exe -0p
            foreach ($line in $launcherOutput) {
                if ($line -match '([A-Za-z]:\\.+?python(?:w)?\.exe)\s*$') { $candidates += $Matches[1] }
            }
        }
    }
    $valid = @()
    foreach ($candidate in ($candidates | Select-Object -Unique)) {
        # Do not launch Microsoft Store execution aliases during discovery.
        if ($candidate -like '*\Microsoft\WindowsApps\*' -or -not (Test-Path -LiteralPath $candidate)) { continue }
        try {
            $probe = Get-Probe $candidate
            Write-Host "Python $($probe.version): $($probe.executable) / supported=$($probe.supported)"
            if ($probe.supported) { $valid += $probe }
        } catch { Write-Host "Skipped $candidate : $($_.Exception.Message)" }
    }
    $nvcc = Get-Command nvcc.exe -ErrorAction SilentlyContinue
    if (-not $nvcc -and $env:CUDA_PATH) {
        $nvccFile = Join-Path $env:CUDA_PATH 'bin\nvcc.exe'
        if (Test-Path -LiteralPath $nvccFile) { $nvcc = Get-Item -LiteralPath $nvccFile }
    }
    if ($nvcc) {
        $nvccPath = if ($nvcc -is [System.IO.FileInfo]) { $nvcc.FullName } else { $nvcc.Source }
        & $nvccPath --version
    } else { Write-Host 'CUDA Toolkit not found. Prebuilt PyTorch does not require a local Toolkit.' }
    if (Get-Command nvidia-smi.exe -ErrorAction SilentlyContinue) {
        & nvidia-smi.exe --query-gpu=name,driver_version --format=csv,noheader
    }
    if (-not $valid.Count) {
        Write-Host 'Install Python 3.12 or 3.13 x64, then run this batch again.'
        Write-Host 'Download: https://www.python.org/downloads/windows/'
        Write-Host 'Or: winget install --exact --id Python.Python.3.12'
        Write-Host 'Custom interpreter: install_parakeet_existing.bat -PythonPath "C:\path\python.exe"'
        throw 'No supported Python found. Existing Python installations were not changed.'
    }
    # Prefer the first compatible interpreter with an operational torch/audio pair.
    $selected = $valid[0]
    foreach ($candidate in $valid) {
        $probe = Get-Probe $candidate.executable -Torch
        Write-Host ($probe | ConvertTo-Json -Compress)
        if ($probe.reusable) { $selected = $candidate; break }
    }
    $basePython = $selected.executable
    Write-Host "Selected Python: $basePython"
    if ($CheckOnly) {
        Write-Host 'Check only: no packages installed and no model downloaded.'
        Stop-Transcript | Out-Null
        exit 0
    }
    $venv = Join-Path $state 'venv'
    $python = Join-Path $venv 'Scripts\python.exe'
    $selectionFile = Join-Path $state 'base-python.txt'
    if (Test-Path -LiteralPath $selectionFile) {
        if ((Get-Content -LiteralPath $selectionFile -Raw).Trim() -ne $basePython) {
            throw 'Selected Python differs from the existing venv. Re-run with -PythonPath using base-python.txt, or rename .runtime-native to create a fresh environment.'
        }
    }
    if (-not (Test-Path -LiteralPath $python)) {
        Invoke-Python $basePython @('-m', 'venv', '--system-site-packages', $venv)
    } else {
        # Re-running venv invokes ensurepip, which can reintroduce stale pip
        # metadata after an earlier pip upgrade. Keep an existing venv intact.
        Invoke-Python $python @('-c', "import sys; assert sys.prefix != sys.base_prefix, 'Not a virtual environment'")
    }
    # venv does not inherit another venv's packages automatically. Add its site
    # directory explicitly; pip still writes only to the new local environment.
    $sourceSite = & $basePython -c "import sysconfig; print(sysconfig.get_path('purelib'))"
    if ($LASTEXITCODE -ne 0) { throw 'Cannot locate the selected Python package directory.' }
    $pth = Join-Path $venv 'Lib\site-packages\mirai_existing.pth'
    [IO.File]::WriteAllText($pth, ($sourceSite | Select-Object -Last 1) + "`n", [Text.UTF8Encoding]::new($false))
    Set-Content -LiteralPath $selectionFile -Value $basePython -Encoding UTF8
    $env:HF_HOME = Join-Path $state 'cache\huggingface'
    $env:PIP_CACHE_DIR = Join-Path $state 'cache\pip'
    $env:MIRAI_PARAKEET_HOME = $state
    $env:PIP_REQUIRE_VIRTUALENV = 'true'
    Invoke-Python $python @('-m', 'pip', 'install', 'pip==25.3', 'setuptools==80.9.0', 'wheel')
    $probe = Get-Probe $python -Torch
    if (-not $probe.reusable) {
        Write-Host 'No reusable PyTorch >=2.7 / matching torchaudio found.'
        Write-Host '1: Download PyTorch 2.8 CPU / 2: Download PyTorch 2.8 CUDA 12.9 / Enter: stop'
        $choice = Read-Host 'Select'
        switch ($choice) {
            '1' { $index = 'https://download.pytorch.org/whl/cpu' }
            '2' { $index = 'https://download.pytorch.org/whl/cu129' }
            default { throw 'Stopped before PyTorch download.' }
        }
        # Linux releases can exist without corresponding Windows wheels.
        # Verify the selected interpreter and BOTH packages before installation.
        Invoke-Python $python @((Join-Path $PSScriptRoot 'check_torch_wheels.py'), '--index-url', $index, '--version', '2.8.0')
        Invoke-Python $python @('-m', 'pip', 'install', '--ignore-installed', 'torch==2.8.0', 'torchaudio==2.8.0', '--index-url', $index)
        $probe = Get-Probe $python -Torch
        if (-not $probe.reusable) { throw 'Installed PyTorch failed its operation test.' }
        if ($choice -eq '2' -and -not $probe.cuda) {
            Write-Host 'Update Windows NVIDIA driver: https://www.nvidia.com/Download/index.aspx'
            throw 'CUDA PyTorch cannot use GPU. Update the driver or select CPU on a fresh environment.'
        }
    }
    if (-not $probe.cuda) { Write-Host 'Using CPU PyTorch. CUDA Toolkit installation alone will not enable GPU execution.' }
    $constraints = Join-Path $state 'constraints.txt'
    @("torch==$($probe.torch)", "torchaudio==$($probe.torchaudio)", 'nemo_toolkit==3.0.0', 'kaldialign==0.9.1') | Set-Content -LiteralPath $constraints -Encoding ASCII
    Invoke-Python $python @('-m', 'pip', 'install', '-c', $constraints, 'nemo_toolkit[asr]==3.0.0')
    Invoke-Python $python @('-m', 'pip', 'check')
    Invoke-Python $python @((Join-Path $PSScriptRoot 'check_parakeet.py'))
    $freeze = & $python -m pip freeze
    if ($LASTEXITCODE -ne 0) { throw 'Could not save installed package list.' }
    $freeze | Set-Content -LiteralPath (Join-Path $logs 'installed-packages-existing.txt') -Encoding UTF8
    Write-Host "SUCCESS: Native Parakeet inference completed. Python: $python"
} catch {
    Write-Host "ERROR: $($_.Exception.Message)" -ForegroundColor Red
    Write-Host 'Native NeMo dependencies may need Visual C++ Build Tools, Git, or FFmpeg.'
    Write-Host 'Build tools: https://visualstudio.microsoft.com/visual-cpp-build-tools/'
    Write-Host 'Git: https://git-scm.com/downloads/win / FFmpeg: https://ffmpeg.org/download.html'
    Write-Host 'For platform-specific dependency failures, use the retained install_parakeet.bat (WSL2).'
    Stop-Transcript | Out-Null
    exit 1
}
Stop-Transcript | Out-Null
exit 0
