param([Parameter(Mandatory=$true)][string]$OutputDirectory)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$folder = New-Item -ItemType Directory -Path $OutputDirectory -Force
$voice = New-Object System.Speech.Synthesis.SpeechSynthesizer
try {
    $voice.SelectVoice('Microsoft Zira Desktop')
    $lines = @{
        first = 'Yesterday my lab partner borrowed a meter from me.<break time="2200ms"/> I mean he gave me his meter for the afternoon and I returned it to him.'
        second = 'Yesterday my lab partner lent me his meter.<break time="1700ms"/> I used it for the afternoon and returned it to him.'
    }
    foreach ($step in $lines.Keys) {
        $target = Join-Path $folder.FullName ($step + '.wav')
        $voice.SetOutputToWaveFile($target)
        $voice.SpeakSsml('<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" xml:lang="en-US">' + $lines[$step] + '</speak>')
        $voice.SetOutputToNull()
    }
} finally {
    $voice.Dispose()
}
