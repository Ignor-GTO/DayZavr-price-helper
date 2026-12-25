# Detects which map you are playing (running DayZ or the last session log)
# and writes data\detected.js for the map viewer.
$ErrorActionPreference = 'SilentlyContinue'
$root = Split-Path -Parent $PSScriptRoot
$table = Join-Path $PSScriptRoot 'servers.json'
$out = Join-Path $root 'data\detected.js'
$worlds = @{ chernarusplus = 'chernarus'; chernarus = 'chernarus'; enoch = 'livonia'; livonia = 'livonia'; sakhal = 'sakhal' }

# 1) command line of the running game, 2) otherwise the newest non-empty log
$cmd = $null; $running = $false
$p = Get-CimInstance Win32_Process | Where-Object { $_.Name -match '^DayZ(_x64|_BE)?\.exe$' -and $_.CommandLine -match '-connect=|-mission=' } | Select-Object -First 1
if ($p) { $cmd = $p.CommandLine; $running = $true }
if (-not $cmd) {
    $rpt = Get-ChildItem "$env:LOCALAPPDATA\DayZ\DayZ_x64_*.RPT" | Where-Object Length -gt 0 | Sort-Object LastWriteTime -Descending | Select-Object -First 1
    if ($rpt) { $cmd = (Get-Content $rpt.FullName -TotalCount 60 | Where-Object { $_ -match '-connect=|-mission=' } | Select-Object -First 1) }
}

$info = [ordered]@{ map = $null; host = $null; server = $null; title = $null; running = $running; at = [DateTimeOffset]::Now.ToUnixTimeMilliseconds() }
if ($cmd) {
    if ($cmd -match '-mission=\S*?\.(\w+)(["\s]|$)') { $info.map = $Matches[1].ToLower() }
    if ($cmd -match '-connect=([^\s"]+)') {
        $info.host = $Matches[1]
        if ($cmd -match '-port=(\d+)' -and $info.host -notmatch ':') { $info.host += ':' + $Matches[1] }
    }
}

$known = @{ dayzavr = @{}; hosts = @{} }
if (Test-Path $table) {
    $j = Get-Content $table -Raw -Encoding UTF8 | ConvertFrom-Json
    foreach ($n in $j.dayzavr.PSObject.Properties) { $known.dayzavr[$n.Name] = $n.Value }
    foreach ($n in $j.hosts.PSObject.Properties) { $known.hosts[$n.Name] = $n.Value }
}

if ($info.host -and -not $info.map) {
    if ($known.hosts.ContainsKey($info.host)) {
        $info.map = $known.hosts[$info.host]
    } elseif ($info.host -match 'server(\d+)\.dayzavr') {
        $num = $Matches[1]
        $info.server = $num
        # refresh the DayZavr server list when online (quietly skipped offline)
        if (-not $known.dayzavr.ContainsKey($num) -or ((Get-Date) - (Get-Item $table).LastWriteTime).TotalDays -gt 3) {
            try {
                $r = Invoke-WebRequest 'https://dayzavr.ru/servers.html' -UseBasicParsing -TimeoutSec 4
                $html = [Text.Encoding]::UTF8.GetString($r.RawContentStream.ToArray())
                $fresh = @{}
                foreach ($m in [regex]::Matches($html, 'data-num="(\d+)"[^>]*?data-map="(\w+)"[^>]*?data-x="([^"]*)"')) {
                    $fresh[$m.Groups[1].Value] = @{ map = $m.Groups[2].Value; title = $m.Groups[3].Value }
                }
                if ($fresh.Count -gt 0) {
                    $known.dayzavr = $fresh
                    $json = @{ dayzavr = $fresh; hosts = $known.hosts } | ConvertTo-Json -Depth 4
                    [IO.File]::WriteAllText($table, $json, (New-Object Text.UTF8Encoding $false))
                }
            } catch {}
        }
        if ($known.dayzavr.ContainsKey($num)) {
            $s = $known.dayzavr[$num]
            $info.map = $s.map
            $info.title = $s.title
        }
    }
}
if ($info.map) {
    # maps added by add_map.py are keyed by their world class name (deerisle, namalsk, ...)
    if ($worlds.ContainsKey($info.map)) { $info.key = $worlds[$info.map] } else { $info.key = $info.map }
}

$js = 'window.DZ_DETECTED = ' + ($info | ConvertTo-Json -Compress) + ';'
[IO.File]::WriteAllText($out, $js, (New-Object Text.UTF8Encoding $false))
