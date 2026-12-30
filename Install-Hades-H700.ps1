$ErrorActionPreference = 'Stop'
$work = $null
try {
    Write-Host 'Hades H700 - unofficial experimental compatibility setup'
    Write-Host 'Target: Anbernic RG35XX Pro, ROCKNIX. Local compatible loader/game required.'
    Write-Host '1. Prepare and install integration'
    Write-Host '2. Finish (delete rollback files after a successful game and exit test)'
    Write-Host '3. Roll back installation'
    Write-Host '4. Check prerequisites only'
    $choice = Read-Host 'Select 1, 2, 3, or 4'
    $flags = @{ '1'='--install'; '2'='--finish'; '3'='--rollback'; '4'='' }
    if (-not $flags.ContainsKey($choice)) { throw 'Invalid selection.' }
    Get-Command ssh.exe, scp.exe -ErrorAction Stop | Out-Null
    $address = $null
    $value = Read-Host 'Handheld IPv4 address (from ROCKNIX network settings)'
    if (-not [System.Net.IPAddress]::TryParse($value,[ref]$address)) { throw 'Invalid IP address.' }
    if ($address.AddressFamily -ne [System.Net.Sockets.AddressFamily]::InterNetwork) {
        throw 'An IPv4 address is required.'
    }
    $remote = 'root@' + $address.ToString()
    if ($choice -eq '1') {
        Write-Host 'Quit any running games. This setup downloads public runtime libraries only.'
        Write-Host 'It needs an independently obtained, compatible loader, game and lightweight textures.'
        if ((Read-Host 'Type INSTALL to proceed') -cne 'INSTALL') { return }
    } elseif ($choice -eq '2') {
        if ((Read-Host 'After testing gameplay and Select+Start exit, type FINISH to permanently remove the rollback backup') -cne 'FINISH') { return }
    } elseif ($choice -eq '3') {
        if ((Read-Host 'Type ROLLBACK to restore the prior launcher and configuration') -cne 'ROLLBACK') { return }
    }

    # Copy only the two original integration scripts, not the game or credentials.
    $work = Join-Path ([System.IO.Path]::GetTempPath()) ([Guid]::NewGuid().ToString())
    $stage = Join-Path $work 'hades-h700-setup'
    New-Item -ItemType Directory -Path $stage -Force | Out-Null
    foreach ($name in @('install_h700.py','finalize_hades.py')) {
        Copy-Item -LiteralPath (Join-Path $PSScriptRoot $name) -Destination $stage
    }
    Write-Host 'Connect using the ROCKNIX root SSH password when prompted.'
    & ssh.exe $remote 'mkdir -p /storage/.cache/hades-h700-setup'
    if ($LASTEXITCODE -ne 0) { throw 'SSH connection or remote setup failed.' }
    & scp.exe (Join-Path $stage 'install_h700.py') (Join-Path $stage 'finalize_hades.py') "${remote}:/storage/.cache/hades-h700-setup/"
    if ($LASTEXITCODE -ne 0) { throw 'Script transfer failed.' }
    $command = 'python3 -B /storage/.cache/hades-h700-setup/install_h700.py ' + $flags[$choice]
    # Remove setup scripts only after explicit finish or successful rollback.
    if ($choice -in @('2','3')) {
        $command += ' && rm -f /storage/.cache/hades-h700-setup/install_h700.py /storage/.cache/hades-h700-setup/finalize_hades.py && rmdir /storage/.cache/hades-h700-setup'
    }
    & ssh.exe -t $remote $command
    if ($LASTEXITCODE -ne 0) { throw 'Setup did not complete. Read the error above; do not purge a failed installation.' }
    if ($choice -eq '1') {
        Write-Host 'On the handheld open Ports > Hades, test gameplay, quit with Select+Start, then run option 2.'
    }
    Write-Host 'Requested operation completed.'
} catch {
    Write-Error -ErrorAction Continue $_
    exit 1
} finally {
    if ($work -and (Test-Path -LiteralPath $work)) {
        Remove-Item -LiteralPath $work -Recurse -Force
    }
}
