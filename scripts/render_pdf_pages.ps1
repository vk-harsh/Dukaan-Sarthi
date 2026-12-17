param(
    [string]$PdfPath = "docs\Dukaan_Sarthi_Project_Dossier.pdf",
    [string]$OutDir = "results\pdf_pages"
)

$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType=WindowsRuntime]
$null = [Windows.Data.Pdf.PdfDocument, Windows.Data.Pdf, ContentType=WindowsRuntime]
$null = [Windows.Storage.Streams.InMemoryRandomAccessStream, Windows.Storage.Streams, ContentType=WindowsRuntime]

$RepoRoot = Split-Path -Parent $PSScriptRoot
$AbsPdf = Join-Path $RepoRoot $PdfPath
$AbsOut = Join-Path $RepoRoot $OutDir
New-Item -ItemType Directory -Force -Path $AbsOut | Out-Null
Get-ChildItem $AbsOut -Filter "page_*.png" | Remove-Item -Force -ErrorAction SilentlyContinue

function AwaitOp($WinRtTask, $ResultType) {
    $asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -like 'IAsyncOperation*' })[0].MakeGenericMethod($ResultType)
    $task = $asTask.Invoke($null, @($WinRtTask))
    $task.Wait()
    return $task.Result
}

function AwaitAction($WinRtTask) {
    $asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncAction' })[0]
    $task = $asTask.Invoke($null, @($WinRtTask))
    $task.Wait()
}

$file = AwaitOp ([Windows.Storage.StorageFile]::GetFileFromPathAsync($AbsPdf)) ([Windows.Storage.StorageFile])
$pdfDoc = AwaitOp ([Windows.Data.Pdf.PdfDocument]::LoadFromFileAsync($file)) ([Windows.Data.Pdf.PdfDocument])

Write-Host "PDF Page Count: $($pdfDoc.PageCount)"
for ($i = 0; $i -lt $pdfDoc.PageCount; $i++) {
    $page = $pdfDoc.GetPage([uint32]$i)
    $stream = New-Object Windows.Storage.Streams.InMemoryRandomAccessStream
    AwaitAction ($page.RenderToStreamAsync($stream))
    $reader = New-Object Windows.Storage.Streams.DataReader($stream.GetInputStreamAt(0))
    $len = [uint32]$stream.Size
    $null = AwaitOp ($reader.LoadAsync($len)) ([uint32])
    $bytes = New-Object byte[] $len
    $reader.ReadBytes($bytes)
    $outPng = Join-Path $AbsOut ("page_{0:D2}.png" -f ($i + 1))
    [System.IO.File]::WriteAllBytes($outPng, $bytes)
    Write-Host "Rendered $outPng ($($bytes.Length) bytes)"
    $reader.Dispose()
    $stream.Dispose()
    $page.Dispose()
}
