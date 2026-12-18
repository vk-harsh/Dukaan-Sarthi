<#
.SYNOPSIS
Opt-in 100% offline Windows local wake-word listener ("Hey Sarthi" / "Hello Sarthi")
using System.Speech.Recognition. Sends an authenticated loopback POST to 127.0.0.1
to play a chime and start Faster-Whisper listening in Dukaan Sarthi + Assistant.

.EXAMPLE
powershell -ExecutionPolicy Bypass -File scripts/wake_sarthi.ps1 -Port 8765 -Token "<launch_token>"
#>
param(
    [int]$Port = 8000,
    [string]$Token = $env:DUKAAN_LAUNCH_TOKEN,
    [float]$MinConfidence = 0.45
)

$ErrorActionPreference = "Stop"

if ([string]::IsNullOrWhiteSpace($Token)) {
    Write-Error "DUKAAN_LAUNCH_TOKEN or -Token is required so only the local Dukaan Sarthi app accepts triggers."
    exit 1
}

try {
    Add-Type -AssemblyName System.Speech
} catch {
    Write-Error "System.Speech assembly is unavailable on this Windows build."
    exit 1
}

$installed = [System.Speech.Recognition.SpeechRecognitionEngine]::InstalledRecognizers()
if (-not $installed -or $installed.Count -eq 0) {
    Write-Error "No Windows Speech Recognition language pack is installed."
    exit 1
}

$preferred = $installed | Where-Object { $_.Culture.Name -eq "en-IN" } | Select-Object -First 1
if (-not $preferred) {
    $preferred = $installed | Where-Object { $_.Culture.Name -like "en-*" } | Select-Object -First 1
}
if (-not $preferred) {
    $preferred = $installed | Select-Object -First 1
}

$recognizer = New-Object System.Speech.Recognition.SpeechRecognitionEngine($preferred.Culture)

$choices = New-Object System.Speech.Recognition.Choices
$choices.Add(@("Sarthi", "Saarthi", "Sarti", "Saathi", "Hey Sarthi", "Hello Sarthi"))
$gb = New-Object System.Speech.Recognition.GrammarBuilder
$gb.Culture = $preferred.Culture
$gb.Append($choices)
$grammar = New-Object System.Speech.Recognition.Grammar($gb)
$recognizer.LoadGrammar($grammar)

try {
    $recognizer.SetInputToDefaultAudioDevice()
} catch {
    Write-Error "No default microphone device detected for local wake word."
    exit 1
}

$endpoint = "http://127.0.0.1:$Port/api/asistent/wake"
$headers = @{
    "X-Dukaan-Token" = $Token
    "Content-Type"   = "application/json"
}

Write-Host "[Sarthi Wake Word] Listening offline ($($preferred.Culture.Name)) for 'Hey Sarthi' -> $endpoint"

$lastTrigger = [DateTime]::MinValue

while ($true) {
    $result = $recognizer.Recognize([TimeSpan]::FromSeconds(2))
    if ($null -ne $result -and $result.Confidence -ge $MinConfidence) {
        $now = Get-Date
        if (($now - $lastTrigger).TotalSeconds -lt 7) {
            continue
        }
        $lastTrigger = $now
        $phrase = $result.Text
        $body = (@{ phrase = $phrase } | ConvertTo-Json -Compress)
        try {
            $resp = Invoke-RestMethod -Uri $endpoint -Method Post -Headers $headers -Body $body -TimeoutSec 3
            if ($resp.triggered) {
                Write-Host "[Sarthi Wake Word] Triggered ($phrase, conf=$([math]::Round($result.Confidence, 2)))"
            }
        } catch {
            Write-Warning "[Sarthi Wake Word] Trigger skipped or disabled in Settings: $($_.Exception.Message)"
            Start-Sleep -Seconds 2
        }
    }
}
