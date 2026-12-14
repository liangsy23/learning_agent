[CmdletBinding()]
param(
    [string]$ApiConfig,
    [string]$LanAddress,
    [switch]$CoreOnly,
    [switch]$Verify,
    [ValidatePattern('^[a-z0-9][a-z0-9_-]*$')]
    [string]$ProjectName = 'learning-foundation'
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$envFile = Join-Path $root '.env'
$apiFields = @('CLASS_MODEL_KEY', 'CLASS_MODEL_NAME', 'SPEECH_API_KEY', 'SPEECH_RESOURCE_ID')
$utf8 = [Text.UTF8Encoding]::new($false)

function Read-Settings([string]$Path) {
    $result = @{}
    if (Test-Path -LiteralPath $Path -PathType Leaf) {
        foreach ($line in [IO.File]::ReadAllLines($Path)) {
            if ($line -match '^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$') {
                $result[$Matches[1]] = $Matches[2].Trim([char[]]@('"', "'"))
            }
        }
    }
    return $result
}

function Save-Settings([hashtable]$Values) {
    $existing = @()
    if (Test-Path -LiteralPath $envFile) {
        $existing = [IO.File]::ReadAllLines($envFile)
    }
    $lines = @(foreach ($line in $existing) {
        if ($line -notmatch '^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=' -or !$Values.ContainsKey($Matches[1])) {
            $line
        }
    })
    foreach ($key in ($Values.Keys | Sort-Object)) {
        $lines += "$key=$($Values[$key])"
    }
    $temp = "$envFile.$PID.tmp"
    [IO.File]::WriteAllLines($temp, [string[]]$lines, $utf8)
    Move-Item -LiteralPath $temp -Destination $envFile -Force
}

function New-Secret {
    $bytes = New-Object byte[] 32
    $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
    return [BitConverter]::ToString($bytes).Replace('-', '').ToLowerInvariant()
}

function Read-Password([string]$Prompt) {
    $secure = Read-Host $Prompt -AsSecureString
    $pointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
    try { return [Runtime.InteropServices.Marshal]::PtrToStringBSTR($pointer) }
    finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($pointer) }
}

function Invoke-Compose([string[]]$Command) {
    & $docker @Command
    if ($LASTEXITCODE -ne 0) {
        throw "Docker Compose failed (exit $LASTEXITCODE). See the message above."
    }
}

function Start-Services([string[]]$Compose, [string[]]$Services) {
    $savedHttp = $env:HTTP_PROXY
    $savedHttps = $env:HTTPS_PROXY
    try {
        if ($settings.LEARNING_DOCKER_PROXY) {
            $env:HTTP_PROXY = $settings.LEARNING_DOCKER_PROXY
            $env:HTTPS_PROXY = $settings.LEARNING_DOCKER_PROXY
        }
        Invoke-Compose ($Compose + @('up', '-d', '--build', '--wait', '--wait-timeout', '180') + $Services)
    } finally {
        $env:HTTP_PROXY = $savedHttp
        $env:HTTPS_PROXY = $savedHttps
    }
}

function Invoke-Setup([string[]]$Compose, [string]$Service, [string]$Action, [hashtable]$Data) {
    $json = ConvertTo-Json -InputObject @($Action, $Data) -Compress -Depth 8
    $encoded = [Convert]::ToBase64String($utf8.GetBytes($json))
    $source = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'dev_setup.py'))
    # Both the source and the private payload travel on stdin, outside the process command line.
    $program = "import base64, io, sys`nsys.stdin = io.TextIOWrapper(io.BytesIO(base64.b64decode('$encoded')), encoding='utf-8')`n$source"
    $program | & $docker @Compose exec -T $Service python -
    if ($LASTEXITCODE -ne 0) { throw "Setup step failed: $Action ($Service)." }
}

function Get-Upstream([string]$Name, [string]$Url, [string]$Revision) {
    $path = Join-Path $upstreams $Name
    if (!(Test-Path -LiteralPath $path)) {
        $temp = "$path.$PID"
        & git init --quiet $temp
        if ($LASTEXITCODE -ne 0) { throw "Could not initialize $Name checkout." }
        & git -C $temp fetch --quiet --depth 1 $Url $Revision
        if ($LASTEXITCODE -ne 0) { throw "Could not download $Name. Check access to GitHub and retry." }
        & git -C $temp checkout --quiet --detach FETCH_HEAD
        if ($LASTEXITCODE -ne 0) { throw "Could not check out $Name." }
        Move-Item -LiteralPath $temp -Destination $path
    }
    $head = & git -C $path rev-parse HEAD
    if ($LASTEXITCODE -ne 0 -or $head -ne $Revision) {
        throw "$Name has a different revision at $path. See the manual setup in README.md."
    }
    $changes = & git -C $path status --porcelain
    if ($LASTEXITCODE -ne 0 -or $changes) { throw "Use a clean $Name checkout at $path." }
}

function Get-SyntheticSpeech {
    Add-Type -AssemblyName System.Speech
    $voice = [System.Speech.Synthesis.SpeechSynthesizer]::new()
    $audio = Join-Path ([IO.Path]::GetTempPath()) ("learning-agent-" + [Guid]::NewGuid() + '.wav')
    try {
        $format = [System.Speech.AudioFormat.SpeechAudioFormatInfo]::new(
            16000, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen,
            [System.Speech.AudioFormat.AudioChannel]::Mono
        )
        $voice.SetOutputToWaveFile($audio, $format)
        $voice.Speak('The velocity changes with time.')
        $voice.SetOutputToNull()
        return [Convert]::ToBase64String([IO.File]::ReadAllBytes($audio))
    } finally {
        $voice.Dispose()
        if (Test-Path -LiteralPath $audio -PathType Leaf) { Remove-Item -LiteralPath $audio }
    }
}

Push-Location -LiteralPath $root
try {
    $dockerCommand = Get-Command docker.exe -ErrorAction SilentlyContinue
    $docker = $dockerCommand.Source
    if (!$docker) {
        $candidates = @(
            "$env:LOCALAPPDATA\Programs\DockerDesktop\resources\bin\docker.exe",
            "$env:USERPROFILE\AppData\Local\Programs\DockerDesktop\resources\bin\docker.exe",
            "$env:ProgramFiles\Docker\Docker\resources\bin\docker.exe"
        )
        foreach ($candidate in $candidates) {
            if (Test-Path -LiteralPath $candidate -PathType Leaf) { $docker = $candidate; break }
        }
    }
    if (!$docker) {
        throw 'Install Docker Desktop with its WSL 2 Linux backend, start it, then run this again. https://docs.docker.com/desktop/setup/install/windows-install/'
    }
    $engine = & $docker info --format '{{.OSType}}'
    if ($LASTEXITCODE -ne 0 -or $engine -ne 'linux') {
        throw 'Open Docker Desktop and wait for its Linux engine to start, then run this again.'
    }

    $first = !(Test-Path -LiteralPath $envFile)
    $settings = Read-Settings $envFile
    if ($first -and !$ApiConfig -and !$CoreOnly) {
        $ApiConfig = Read-Host 'Path to the private team API configuration, or Enter for core features only'
        $ApiConfig = $ApiConfig.Trim().Trim('"')
    }
    $updates = @{}
    if ($ApiConfig) {
        if ($CoreOnly) { throw 'Choose either -ApiConfig or -CoreOnly for this run.' }
        if (!(Test-Path -LiteralPath $ApiConfig -PathType Leaf)) { throw 'API configuration file was not found.' }
        $incoming = Read-Settings $ApiConfig
        if (!$incoming.CLASS_MODEL_KEY -and !$incoming.SPEECH_API_KEY) {
            throw 'The API configuration needs at least one provider key.'
        }
        foreach ($key in $apiFields) {
            if ($incoming[$key]) {
                if ($incoming[$key] -cnotmatch '^[A-Za-z0-9._~-]+$') { throw "Invalid value for $key." }
                $updates[$key] = $incoming[$key]
            }
        }
    }
    if (!$settings.POSTGRES_PASSWORD) {
        $volumes = & $docker volume ls --format '{{.Name}}'
        if ($LASTEXITCODE -ne 0) { throw 'Could not inspect the Docker volumes.' }
        if ($volumes -contains "${ProjectName}_database") {
            throw 'An existing database volume needs its original POSTGRES_PASSWORD in .env.'
        }
        $updates.POSTGRES_PASSWORD = New-Secret
    }
    if (!$settings.COOKIE_SECURE) { $updates.COOKIE_SECURE = 'false' }
    if (!$CoreOnly -and ($settings.CLASS_MODEL_KEY -or $updates.CLASS_MODEL_KEY) -and
        !$settings.DEEPTUTOR_BRIDGE_KEY -and !$env:DEEPTUTOR_BRIDGE_KEY) {
        $updates.DEEPTUTOR_BRIDGE_KEY = New-Secret
    }
    if (!$settings.CLASS_MODEL_NAME -and !$updates.CLASS_MODEL_NAME) { $updates.CLASS_MODEL_NAME = 'deepseek-chat' }
    if (!$settings.SPEECH_RESOURCE_ID -and !$updates.SPEECH_RESOURCE_ID) { $updates.SPEECH_RESOURCE_ID = 'volc.seedasr.sauc.duration' }
    if ($PSBoundParameters.ContainsKey('LanAddress')) {
        if ($LanAddress) {
            $ip = $null
            if (![Net.IPAddress]::TryParse($LanAddress, [ref]$ip) -or
                $ip.AddressFamily -ne [Net.Sockets.AddressFamily]::InterNetwork -or
                [Net.IPAddress]::IsLoopback($ip) -or $LanAddress -ne $ip.IPAddressToString -or
                !(Get-NetIPAddress -AddressFamily IPv4 -IPAddress $LanAddress -ErrorAction SilentlyContinue)) {
                throw 'Use the current LAN IPv4 of this computer, as shown by ipconfig.'
            }
        }
        $updates.LAN_WEB_BIND_ADDRESS = $LanAddress
    }
    if ($updates.Count) {
        Save-Settings $updates
        $settings = Read-Settings $envFile
    }

    $env:BIND_ADDRESS = '127.0.0.1'
    $env:COOKIE_SECURE = 'false'
    $compose = @('compose', '-p', $ProjectName, '--env-file', $envFile, '-f', 'compose.yaml')
    if ($settings.LAN_WEB_BIND_ADDRESS) { $compose += @('-f', 'deploy/lan.compose.yaml') }
    if ($settings.BUILD_CA_FILE) { $compose += @('-f', 'deploy/build-ca.compose.yaml') }
    $modelEnabled = !$CoreOnly -and [bool]$settings.CLASS_MODEL_KEY
    $speechEnabled = $modelEnabled -and [bool]$settings.SPEECH_API_KEY
    foreach ($key in @('POSTGRES_PASSWORD', 'WEB_PORT', 'LAN_WEB_BIND_ADDRESS', 'BUILD_CA_FILE') + $apiFields) {
        if ($settings[$key]) { Set-Item -Path "Env:$key" -Value $settings[$key] }
    }
    Invoke-Compose ($compose + @('config', '--quiet'))
    Start-Services $compose @('db', 'backend', 'advice-worker', 'web')
    Invoke-Setup $compose backend health @{}
    $port = if ($env:WEB_PORT) { $env:WEB_PORT } else { '8080' }
    Write-Host "Web: http://127.0.0.1:$port"
    if ($settings.LAN_WEB_BIND_ADDRESS) {
        Write-Host "Android (Wi-Fi): http://$($settings.LAN_WEB_BIND_ADDRESS):$port"
    }

    $name = $null
    if (!$settings.LEARNING_SUBJECT) {
        $name = (Read-Host 'Local account name [dev]').Trim()
        if (!$name) { $name = 'dev' }
        if ($name -notmatch '^[A-Za-z0-9_.@-]{1,80}$') {
            throw 'Use letters, digits, dot, underscore, @ or hyphen for the local account name.'
        }
    }
    $identity = @{name = $name; owner = $settings.LEARNING_SUBJECT}
    $user = Invoke-Setup $compose backend account $identity | ConvertFrom-Json
    if (!$user) {
        $identity.password = Read-Password 'Choose an account password (10 characters or more)'
        $user = Invoke-Setup $compose backend account $identity | ConvertFrom-Json
    }
    Save-Settings @{LEARNING_SUBJECT = $user.id}
    $identity = @{name = $user.name; owner = $user.id}
    Write-Host "Local account: $($user.name)"

    if ($modelEnabled) {
        $upstreams = if ($settings.UPSTREAM_DIR) { $settings.UPSTREAM_DIR } else { Join-Path $root '.local\dev-upstreams' }
        if (!(Get-Command git -ErrorAction SilentlyContinue)) { throw 'Install Git to retrieve the upstream repositories.' }
        New-Item -Path $upstreams -ItemType Directory -Force | Out-Null
        Get-Upstream 'DeepTutor' 'https://github.com/HKUDS/DeepTutor.git' '122cd9846e692fe8e5637815a626e906d4f7dc9c'
        Get-Upstream 'QwenPaw' 'https://github.com/agentscope-ai/QwenPaw.git' '0853f0cad2ad76e7b96bb87ec9afe4e2a77e727b'
        $identity.ticket = if ($settings.TOOL_TICKET) { $settings.TOOL_TICKET } else { New-Secret }
        Save-Settings @{TOOL_TICKET = $identity.ticket}
        $env:TOOL_TICKET = $identity.ticket
        $env:LEARNING_SUBJECT = $user.id
        $env:UPSTREAM_DIR = (Resolve-Path -LiteralPath $upstreams).Path.Replace('\', '/')
        $env:DEPLOY_DIR = $PSScriptRoot.Replace('\', '/')
        $stack = $compose + @('-f', 'deploy/upstreams.compose.yaml')
        if ($settings.BUILD_CA_FILE) { $stack += @('-f', 'deploy/upstreams-ca.compose.yaml') }
        Start-Services $stack @('qwenpaw', 'deeptutor')
        $provider = @{key = $settings.CLASS_MODEL_KEY; model = $settings.CLASS_MODEL_NAME}
        Invoke-Setup $stack qwenpaw qwenpaw $provider
        Invoke-Setup $stack deeptutor deeptutor $provider
        Invoke-Setup $compose backend account $identity | Out-Null
    } else {
        Write-Host 'Core mode: login, timetable and files are available. Use -ApiConfig to enable model integrations.'
    }
    # Chat and local text extraction share the worker. Start it after plugin
    # installation and account binding, even when speech is disabled.
    Start-Services $compose @('agent-worker')
    if ($speechEnabled) {
        Start-Services $compose @('classroom-worker')
    } else {
        Write-Host 'Classroom processing needs both DeepSeek and Volcengine credentials.'
    }
    if ($Verify -and $speechEnabled) {
        Invoke-Setup $compose classroom-worker providers @{wav = Get-SyntheticSpeech}
    }
    if ($Verify -and $modelEnabled) {
        $verification = @{
            name = $user.name
            password = Read-Password "Enter the password for $($user.name) to verify login and integrations"
            source = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'verify_deployment.py'))
        }
        Invoke-Setup $stack backend verify $verification
    }
} catch {
    Write-Host $_.Exception.Message -ForegroundColor Red
    exit 1
} finally {
    Pop-Location
}
