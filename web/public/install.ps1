# Clipper installer for Windows. Run it in PowerShell:
#   irm https://clipper-lake.vercel.app/install.ps1 | iex
# Run it again any time to update. Your videos, keys and creator files are kept.
# Optional: $env:CLIPPER_DIR sets the folder, $env:CLIPPER_ZIP sets another download address or a local zip,
# $env:CLIPPER_TEST = 1 puts the shortcut in the Clipper folder and doesn't start the app.
& {
    $ErrorActionPreference = 'Stop'
    $ProgressPreference = 'SilentlyContinue'   # the progress bar makes downloads very slow
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12

    $dir = if ($env:CLIPPER_DIR) { $env:CLIPPER_DIR } else { Join-Path $HOME 'Clipper' }
    $zipFrom = if ($env:CLIPPER_ZIP) { $env:CLIPPER_ZIP } else { 'https://github.com/lonzlow/clipper/releases/latest/download/clipper-windows.zip' }

    function Say($text) { Write-Host "  $text" }
    function Update-SessionPath {
        $env:Path = (@($env:Path) + @('Machine', 'User' | ForEach-Object { [Environment]::GetEnvironmentVariable('Path', $_) }) +
            @("$HOME\.local\bin")) -join ';'
    }
    function Test-Tool($name) { [bool](Get-Command $name -CommandType Application -ErrorAction SilentlyContinue) }

    Write-Host "`nInstalling Clipper in $dir`n"

    # Never write into a folder that belongs to something else.
    if (Test-Path "$dir\.git") { throw "$dir is a git checkout. Set `$env:CLIPPER_DIR to another folder." }
    if ((Test-Path $dir) -and (Get-ChildItem $dir -Force | Select-Object -First 1) -and -not (Test-Path "$dir\clipper\cli.py")) {
        throw "$dir already has other files in it. Move them, or set `$env:CLIPPER_DIR to another folder."
    }
    $venv = "$dir\.venv\"
    $running = Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath -and $_.ExecutablePath.StartsWith($venv, 'OrdinalIgnoreCase') }
    if ($running) { throw 'Clipper is running. Close its window, then run this line again.' }

    Update-SessionPath
    if (Test-Tool 'uv') { Say '[1/4] uv is already installed' }
    else {
        Say '[1/4] Installing uv (runs Clipper)...'
        powershell -NoProfile -ExecutionPolicy Bypass -Command 'irm https://astral.sh/uv/install.ps1 | iex' | Out-Null
        Update-SessionPath
        if (-not (Test-Tool 'uv')) { throw 'uv did not install. Check your internet and run this line again.' }
    }

    if ((Test-Tool 'ffmpeg') -and (Test-Tool 'ffprobe')) { Say '[2/4] FFmpeg is already installed' }
    else {
        if (-not (Test-Tool 'winget')) { throw 'Install "App Installer" from the Microsoft Store, then run this line again.' }
        Say '[2/4] Installing FFmpeg (makes the videos). This can take a few minutes...'
        winget install --id Gyan.FFmpeg -e --source winget --silent --accept-source-agreements --accept-package-agreements | Out-Null
        Update-SessionPath
        if (-not ((Test-Tool 'ffmpeg') -and (Test-Tool 'ffprobe'))) { throw 'FFmpeg did not install. Run: winget install Gyan.FFmpeg' }
    }

    Say '[3/4] Downloading Clipper...'
    $tmp = Join-Path ([IO.Path]::GetTempPath()) "clipper-install-$([guid]::NewGuid().ToString('N'))"
    New-Item -ItemType Directory -Path $tmp | Out-Null
    try {
        if (Test-Path $zipFrom) { Copy-Item $zipFrom "$tmp\clipper.zip" }
        else { Invoke-WebRequest -UseBasicParsing $zipFrom -OutFile "$tmp\clipper.zip" }
        Expand-Archive "$tmp\clipper.zip" "$tmp\new"
        if (-not (Test-Path "$tmp\new\clipper\cli.py")) { throw 'The download is not a Clipper package. Run this line again later.' }

        New-Item -ItemType Directory -Force -Path "$dir\creators" | Out-Null
        # Program folders are replaced whole, so files removed in a new version don't linger.
        foreach ($part in 'clipper', 'prompts', 'web') {
            if (Test-Path "$dir\$part") { Remove-Item "$dir\$part" -Recurse -Force }
            Copy-Item "$tmp\new\$part" "$dir\$part" -Recurse
        }
        # Keep the user's own settings.
        Get-ChildItem "$tmp\new\creators" -File | Where-Object { -not (Test-Path "$dir\creators\$($_.Name)") } | Copy-Item -Destination "$dir\creators"
        if ((Test-Path "$dir\config.toml") -and (Get-FileHash "$dir\config.toml").Hash -ne (Get-FileHash "$tmp\new\config.toml").Hash) {
            Copy-Item "$dir\config.toml" "$dir\config.toml.old" -Force
        }
        foreach ($file in 'config.toml', 'pyproject.toml', 'uv.lock') { Copy-Item "$tmp\new\$file" "$dir\$file" -Force }
    }
    finally { Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue }

    Say '[4/4] Setting up. The first time downloads about 200 MB...'
    uv sync --directory $dir --frozen --no-dev --quiet
    if ($LASTEXITCODE -ne 0) { throw 'Setup did not finish. Check your internet and run this line again.' }

    $where = if ($env:CLIPPER_TEST) { $dir } else { [Environment]::GetFolderPath('Desktop') }
    $link = (New-Object -ComObject WScript.Shell).CreateShortcut("$where\Clipper.lnk")
    $link.TargetPath = "$dir\.venv\Scripts\clipper.exe"
    $link.Arguments = 'app'
    $link.WorkingDirectory = $dir
    $link.Description = 'Turn long videos into short vertical clips'
    $link.Save()

    Write-Host "`nClipper is ready. Open it any time with the Clipper shortcut on your desktop.`n"
    if (-not $env:CLIPPER_TEST) { Start-Process "$where\Clipper.lnk" }
}
