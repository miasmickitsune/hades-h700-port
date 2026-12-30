$ErrorActionPreference = 'Stop'
$remoteStage = $null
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

    # Use a private, disposable directory for each run. No game files are uploaded.
    Write-Host 'Connect using the ROCKNIX root SSH password when prompted.'
    $result = & ssh.exe $remote 'mkdir -p /storage/.cache && mktemp -d /storage/.cache/hades-h700-setup.XXXXXXXX'
    if ($LASTEXITCODE -ne 0) { throw 'SSH connection or remote setup failed.' }
    $remoteStage = [string]($result | Select-Object -Last 1)
    $remoteStage = $remoteStage.Trim()
    if ($remoteStage -notmatch '^/storage/\.cache/hades-h700-setup\.[A-Za-z0-9]{8}$') {
        $remoteStage = $null
        throw 'Unexpected remote setup path; refusing to upload.'
    }
    & scp.exe (Join-Path $PSScriptRoot 'install_h700.py') "${remote}:${remoteStage}/"
    if ($LASTEXITCODE -ne 0) { throw 'Script transfer failed.' }
    # All path characters and option flags are constrained above.
    # Preserve the Python exit status even if removing the temporary helper fails.
    $command = "python3 -B $remoteStage/install_h700.py " + $flags[$choice] +
        "; rc=`$?; rm -f $remoteStage/install_h700.py; rmdir $remoteStage; exit `$rc"
    & ssh.exe -t $remote $command
    $resultCode = $LASTEXITCODE
    if ($resultCode -ne 255) { $remoteStage = $null }
    if ($resultCode -ne 0) { throw 'Setup did not complete. Read the error above; do not purge a failed installation.' }
    if ($choice -eq '1') {
        Write-Host 'On the handheld open Ports > Hades, test gameplay, quit with Select+Start, then run option 2.'
    }
    Write-Host 'Requested operation completed.'
} catch {
    Write-Error -ErrorAction Continue $_
    exit 1
} finally {
    if ($remoteStage) {
        Write-Warning "The temporary remote setup directory may remain at $remoteStage. It contains only the installer, if it was transferred."
    }
}
