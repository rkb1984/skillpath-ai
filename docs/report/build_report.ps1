# Build docs/report/SkillPath_AI_Report.pdf from report.md.
# Needs pandoc and Chrome or Edge (headless print-to-PDF). Run from anywhere:
#   powershell -ExecutionPolicy Bypass -File docs\report\build_report.ps1
$ErrorActionPreference = "Stop"
$here = $PSScriptRoot
$html = Join-Path $here "report.html"
$pdf = Join-Path $here "SkillPath_AI_Report.pdf"
$printProfile = Join-Path $env:TEMP "skillpath-report-print"

Push-Location $here
try {
    pandoc report.md --standalone --css report.css --embed-resources -o report.html
} finally {
    Pop-Location
}

$browser = @(
    "C:\Program Files\Google\Chrome\Application\chrome.exe",
    "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
) | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $browser) { Write-Error "Chrome or Edge not found"; exit 1 }

New-Item -ItemType Directory -Force $printProfile | Out-Null
if (Test-Path $pdf) { Remove-Item $pdf -Force }
$uri = ([System.Uri]$html).AbsoluteUri
# Start-Process -Wait: launching the browser from other shells sometimes
# returned before the PDF was written.
$p = Start-Process -FilePath $browser -PassThru -Wait -WindowStyle Hidden -ArgumentList @(
    "--headless=new", "--disable-gpu", "--no-first-run", "--user-data-dir=`"$printProfile`"",
    "--no-pdf-header-footer", "--virtual-time-budget=10000", "--print-to-pdf=`"$pdf`"", $uri)

Remove-Item $html -Force
if (Test-Path $pdf) {
    "PDF written: $pdf ($([math]::Round((Get-Item $pdf).Length / 1KB)) KB)"
} else {
    Write-Error "PDF not produced (exit $($p.ExitCode))"; exit 1
}
