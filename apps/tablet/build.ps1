# Build the dependency-free Android host plus its prepared local Web assets.
# Run with PowerShell 7. Supply -FetchTools once on a new Windows x64 host.
[CmdletBinding()]
param(
    [string] $WorkRoot,
    [string] $SourceDir,
    [string] $OutputApk,
    [switch] $FetchTools
)
$ErrorActionPreference = 'Stop'
$repository = (Resolve-Path -LiteralPath "$PSScriptRoot\..\..").Path
if (!$WorkRoot) { $WorkRoot = [IO.Path]::GetFullPath("$repository\..\..\work") }
if (!$SourceDir) { $SourceDir = "$PSScriptRoot\src\main" }
if (!$OutputApk) { $OutputApk = Join-Path $WorkRoot 'alan-tablet.apk' }
$SourceDir = (Resolve-Path -LiteralPath $SourceDir).Path
$tools = Join-Path $WorkRoot 'android-tools'
$bin = Join-Path $tools 'jdk\bin'
$platform = Join-Path $tools 'android.jar'
$signing = Join-Path $repository '.local\tablet-signing'
$stage = Join-Path $WorkRoot ('tablet-build\' + [guid]::NewGuid().ToString('N'))

function Invoke-TabletTool([string] $Binary, [string[]] $Arguments) {
    & $Binary @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Failed: $([IO.Path]::GetFileName($Binary)) (exit $LASTEXITCODE)" }
}
function Get-TabletTool([string] $Name, [string] $Url, [string] $Expected) {
    $path = Join-Path $tools $Name
    if (!(Test-Path -LiteralPath $path)) {
        if (!$FetchTools) { throw "Missing $Name. Run build.ps1 -FetchTools first." }
        $part = Join-Path $stage $Name
        Invoke-TabletTool 'curl.exe' @('-fsSL','--proto','=https','--retry','2','--output',$part,$Url)
        if ($Name -eq 'android.jar') {
            [IO.File]::WriteAllBytes($part, [Convert]::FromBase64String([IO.File]::ReadAllText($part)))
        }
        if ((Get-FileHash -LiteralPath $part).Hash -ne $Expected) { throw "Download checksum mismatch for $Name" }
        [IO.File]::Move($part, $path)
    }
    if ((Get-FileHash -LiteralPath $path).Hash -ne $Expected) { throw "Installed checksum mismatch for $Name" }
}

foreach ($folder in @($tools, "$stage\gen", "$stage\classes", "$stage\signer", "$stage\dex")) {
    [IO.Directory]::CreateDirectory($folder) | Out-Null
}
if (!(Test-Path -LiteralPath "$bin\javac.exe")) {
    Get-TabletTool 'jdk.zip' 'https://github.com/adoptium/temurin17-binaries/releases/download/jdk-17.0.21.1%2B2/OpenJDK17U-jdk_x64_windows_hotspot_17.0.21.1_2.zip' 'EAFBA0944F777ABDC74D5AAD16049C9B5A1275B6CE99E2939BA9F7F3E6F08C87'
    [IO.Directory]::CreateDirectory("$tools\jdk") | Out-Null
    Invoke-TabletTool 'tar.exe' @('-xf',"$tools\jdk.zip",'-C',"$tools\jdk",'--strip-components','1')
}
$maven = 'https://dl.google.com/dl/android/maven2/com/android/tools'
Get-TabletTool 'aapt2.jar' "$maven/build/aapt2/8.7.3-12006047/aapt2-8.7.3-12006047-windows.jar" '9406AF8E4742DA01E4CE65773E23BDA40ED5F599917B38CACC261C9BA0952331'
Get-TabletTool 'r8.jar' "$maven/r8/8.7.18/r8-8.7.18.jar" '58366F77067207C39A17D469DE7B05701D2877212A9C55201BCB0AF43E59E903'
Get-TabletTool 'apksig.jar' "$maven/build/apksig/8.7.3/apksig-8.7.3.jar" 'C070ED1394629D74641AA0906F60B2FFA1EE77E6366A1F93437F59717B1AEB89'
Get-TabletTool 'android.jar' 'https://android.googlesource.com/platform/prebuilts/sdk/+/refs/heads/main/35/public/android.jar?format=TEXT' 'EE568219AA3754977207A8FD849FDBF3A299658DD26DD0907D39CA830587F8AA'
$aapt = Join-Path $tools 'aapt2.exe'
if (!(Test-Path -LiteralPath $aapt)) {
    Push-Location -LiteralPath $tools
    try { Invoke-TabletTool "$bin\jar.exe" @('xf','aapt2.jar','aapt2.exe','NOTICE') }
    finally { Pop-Location }
}
if ((Get-FileHash -LiteralPath $aapt).Hash -ne 'F50F50225413B5CBEF6CD0E662C91B0023EB9E0063656C9970FF8F63FE4100E7') {
    throw 'Unexpected AAPT2 binary.'
}
if (!(Test-Path -LiteralPath "$SourceDir\assets\index.html")) { throw 'Prepare src/main/assets/index.html first.' }
$index = Get-Content -LiteralPath "$SourceDir\assets\index.html" -Raw -Encoding UTF8
foreach ($ref in [regex]::Matches($index, '(?:src|href)="([^"#?]+)"')) {
    $asset = $ref.Groups[1].Value
    if (!(Test-Path -LiteralPath "$SourceDir\assets\$asset" -PathType Leaf)) { throw "Missing bundled asset: $asset" }
}
Invoke-TabletTool $aapt @('compile','--dir',"$SourceDir\res",'-o',"$stage\res.zip")
Invoke-TabletTool $aapt @('link','--manifest',"$SourceDir\AndroidManifest.xml",'-I',$platform,
    '--min-sdk-version','26','--target-sdk-version','35','--java',"$stage\gen",
    '-o',"$stage\unsigned.apk","$stage\res.zip")
$sources = @(Get-ChildItem -LiteralPath "$SourceDir\java","$stage\gen" -File -Recurse -Filter '*.java' | ForEach-Object FullName)
Invoke-TabletTool "$bin\javac.exe" (@('-J-Duser.language=en','--release','8','-encoding','UTF-8','-proc:none','-g:none',
    '-classpath',$platform,'-d',"$stage\classes") + $sources)
Invoke-TabletTool "$bin\jar.exe" @('cf',"$stage\classes.jar",'-C',"$stage\classes",'.')
Invoke-TabletTool "$bin\java.exe" @('-cp',"$tools\r8.jar",'com.android.tools.r8.D8','--release','--min-api','26',
    '--lib',$platform,'--output',"$stage\dex","$stage\classes.jar")
# Windows AAPT2 may write embedded '\' in nested assets. AssetManager only
# resolves '/' paths. Build explicit entries and verify the raw names at signing.
$addFiles = @('uf',"$stage\unsigned.apk",'-C',"$stage\dex",'classes.dex')
foreach ($file in Get-ChildItem -LiteralPath "$SourceDir\assets" -File -Recurse | Sort-Object FullName) {
    $relative = [IO.Path]::GetRelativePath($SourceDir,$file.FullName).Replace('\','/')
    $addFiles += @('-C',$SourceDir,$relative)
}
Invoke-TabletTool "$bin\jar.exe" $addFiles
Invoke-TabletTool "$bin\javac.exe" @('-encoding','UTF-8','-cp',"$tools\apksig.jar",'-d',"$stage\signer",
    "$PSScriptRoot\build-tools\SignApk.java")

# Keep this key for updates. Do not replace a partial or mismatched key pair.
$store = Join-Path $signing 'alan-tablet.p12'
$pass = Join-Path $signing 'store.pass'
if (!(Test-Path -LiteralPath $signing)) {
    [IO.Directory]::CreateDirectory($signing) | Out-Null
    $sid = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
    Invoke-TabletTool 'icacls.exe' @($signing,'/inheritance:r','/grant:r',("*"+$sid+':(OI)(CI)F'),'/Q') | Out-Null
    [IO.File]::WriteAllText($pass,[Convert]::ToBase64String([Security.Cryptography.RandomNumberGenerator]::GetBytes(36)),[Text.Encoding]::ASCII)
    Invoke-TabletTool "$bin\keytool.exe" @('-genkeypair','-keystore',$store,'-storetype','PKCS12','-alias','tablet',
        '-storepass:file',$pass,'-keypass:file',$pass,'-keyalg','RSA','-keysize','3072','-validity','11000',
        '-dname','CN=Alan Homework Local')
}
if (!(Test-Path -LiteralPath $store) -or !(Test-Path -LiteralPath $pass)) { throw 'Local signing pair is incomplete. Restore from backup.' }
Invoke-TabletTool "$bin\java.exe" @('-cp',"$tools\apksig.jar;$stage\signer",'SignApk',
    "$stage\unsigned.apk","$stage\signed.apk",$signing)
$badging = Invoke-TabletTool $aapt @('dump','badging',"$stage\signed.apk")
if (!($badging -match "^package: name='dev\.learning\.alan\.homework'") -or !($badging -match "^(minSdkVersion|sdkVersion):'26'") -or
    !($badging -match "^targetSdkVersion:'35'") -or !($badging -match "^launchable-activity:")) { throw 'Unexpected APK manifest' }
$badging | Where-Object { $_ -match '^(package|minSdkVersion|sdkVersion|targetSdkVersion|launchable-activity|uses-permission):' }
[IO.File]::Copy("$stage\signed.apk", $OutputApk, $true)
Get-FileHash -LiteralPath $OutputApk | Format-List Algorithm, Hash, Path
