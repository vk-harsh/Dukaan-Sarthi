param(
    [string]$ReportPdf = "docs\Dukaan_Sarthi_Full_Report.pdf",
    [string]$ReportOut = "results\full_report_pages",
    [string]$SlidesPptx = "docs\Dukaan_Sarthi_Viva_Slides.pptx",
    [string]$SlidesOut = "results\slide_pages"
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot

# 1. Render Full Report PDF pages to PNG using WinRT
& "$PSScriptRoot\render_pdf_pages.ps1" -PdfPath $ReportPdf -OutDir $ReportOut

# 2. Export PowerPoint Slides to PNG using Windows PowerPoint COM
$AbsPptx = Join-Path $RepoRoot $SlidesPptx
$AbsSlideOut = Join-Path $RepoRoot $SlidesOut
New-Item -ItemType Directory -Force -Path $AbsSlideOut | Out-Null
Get-ChildItem $AbsSlideOut -Filter "*.png" | Remove-Item -Force -ErrorAction SilentlyContinue

$ppt = New-Object -ComObject PowerPoint.Application
try {
    $pres = $ppt.Presentations.Open($AbsPptx, $true, $false, $false)
    $pres.Export($AbsSlideOut, "PNG", 1280, 720)
    $slideCount = $pres.Slides.Count
    $pres.Close()
    Write-Host "PPTX Slide Count: $slideCount"
} finally {
    $ppt.Quit()
    [System.Runtime.InteropServices.Marshal]::ReleaseComObject($ppt) | Out-Null
}

Get-ChildItem $AbsSlideOut -Filter "*.png" | Sort-Object Name | ForEach-Object {
    Write-Host "Rendered $($_.FullName) ($($_.Length) bytes)"
}
