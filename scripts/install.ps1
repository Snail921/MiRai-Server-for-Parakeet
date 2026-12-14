$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$state = Join-Path $root '.runtime'
$logDir = Join-Path $root 'logs'
New-Item -ItemType Directory -Force -Path $state, $logDir | Out-Null
Start-Transcript -Path (Join-Path $logDir 'install.log') -Append | Out-Null
try {
    if (-not [Environment]::Is64BitOperatingSystem -or $env:PROCESSOR_ARCHITECTURE -eq 'ARM64') {
        throw 'This installer requires Windows x64 (Intel/AMD).'
    }
    if ($root -notmatch '^[A-Za-z]:\\') { throw 'Use a local drive, not a UNC/network share.' }
    Write-Host 'MiRai Parakeet: isolated Ubuntu / Python / NeMo setup'
    Write-Host 'Allow several GB of downloads and at least 30 GB of free disk space.'
    & wsl.exe --status
    if ($LASTEXITCODE -ne 0) {
        Write-Host 'Installing WSL2. Windows will request administrator approval.'
        $process = Start-Process -FilePath 'wsl.exe' -ArgumentList '--install --no-distribution' -Verb RunAs -Wait -PassThru
        Write-Host "WSL installer exit code: $($process.ExitCode)"
        throw 'Restart Windows, then double-click install_parakeet.bat again. If WSL still fails, enable BIOS virtualization and update WSL.'
    }
    # A distinct registration per clone, without relying on any existing distro.
    $sha = [Security.Cryptography.SHA256]::Create()
    $id = ([BitConverter]::ToString($sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($root.ToLowerInvariant())))).Replace('-', '').Substring(0, 12)
    $sha.Dispose()
    $distro = "MiRai-Parakeet-$id"
    $registered = @(& wsl.exe --list --quiet) | ForEach-Object { ($_ -replace "`0", '').Trim() }
    if ($LASTEXITCODE -ne 0) { throw 'Cannot list WSL distributions. Run wsl --update and restart Windows.' }
    if ($registered -notcontains $distro) {
        $archive = Join-Path $state 'ubuntu-24.04-rootfs.tar.gz'
        $expected = '2a790896740b14d637dbdc583cce1ba081ac53b9e9cdb46dc09a2f73abbd9934'
        if (-not (Test-Path $archive) -or (Get-FileHash $archive -Algorithm SHA256).Hash.ToLowerInvariant() -ne $expected) {
            Write-Host 'Downloading official Ubuntu 24.04 root filesystem...'
            [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
            Invoke-WebRequest -UseBasicParsing -Uri 'https://cloud-images.ubuntu.com/wsl/releases/24.04/current/ubuntu-noble-wsl-amd64-24.04lts.rootfs.tar.gz' -OutFile $archive
        }
        if ((Get-FileHash $archive -Algorithm SHA256).Hash.ToLowerInvariant() -ne $expected) { throw 'Ubuntu SHA256 mismatch. No image was imported.' }
        & wsl.exe --import $distro (Join-Path $state 'wsl') $archive --version 2
        if ($LASTEXITCODE -ne 0) { throw 'WSL2 import failed. Check virtualization, disk space, and wsl --update.' }
    }
    Set-Content -Path (Join-Path $state 'distro.txt') -Value $distro -Encoding ASCII
    $linuxRoot = (& wsl.exe -d $distro -u root -- wslpath -a -u $root)
    if ($LASTEXITCODE -ne 0 -or -not $linuxRoot) { throw 'Cannot access the project from WSL.' }
    $linuxRoot = ($linuxRoot | Select-Object -Last 1).Trim()
    # Feed via stdin to tolerate CRLF checkouts. Paths are arguments, never shell code.
    $script = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'install-linux.sh')).Replace("`r`n", "`n")
    $script | & wsl.exe -d $distro -u root -- bash -s -- $linuxRoot
    if ($LASTEXITCODE -ne 0) { throw 'Linux setup or model smoke test failed. Re-run this batch after resolving the error above.' }
    Write-Host 'SUCCESS: Parakeet model loaded and inference completed.'
    Write-Host "WSL distribution: $distro"
    Write-Host 'To start the HTTP API, double-click start_mirai_parakeet_server.bat.'
} catch {
    Write-Host "ERROR: $($_.Exception.Message)" -ForegroundColor Red
    Stop-Transcript | Out-Null
    exit 1
}
Stop-Transcript | Out-Null
exit 0
