param([switch]$Upload, [string]$Port, [string]$Project = $PSScriptRoot)
$ErrorActionPreference = "Stop"
$python = Join-Path $PSScriptRoot '..\.edge\Scripts\python.exe'
$tools = Join-Path $PSScriptRoot '..\.local\tools'
$bin = Join-Path $HOME '.platformio\packages\toolchain-xtensa-esp32\bin'
$oldPath=$env:Path
$oldCompiler=$env:COMPILER_PATH
try {
    if (!(Test-Path $bin)) {
        & $python -m platformio pkg install -d $Project
        if ($LASTEXITCODE) {throw 'PlatformIO package installation failed'}
    }
    New-Item -ItemType Directory -Force -Path $tools | Out-Null
    foreach ($tool in 'as','ld','objcopy','objdump','strip') {
        $file = Join-Path $bin "xtensa-esp32-elf-$tool.exe"
        if ($tool -eq 'ld' -and !(Test-Path $file)) {$file = Join-Path $bin 'xtensa-esp32-elf-ld.bfd.exe'}
        Copy-Item -LiteralPath $file -Destination "$tools\$tool.exe" -Force
    }
    Copy-Item -LiteralPath "$tools\ld.exe" -Destination "$tools\xtensa-esp32-elf-ld.exe" -Force
    $env:COMPILER_PATH=(Resolve-Path $tools).Path
    $env:Path="$env:COMPILER_PATH;$oldPath"
    $options=@()
    if ($Upload) {
        if (!(Test-Path "$Project\src\farm_config.h")) {throw 'Configure farm_config.h before upload'}
        $options=@('-t','upload')
        if ($Port) {
            if ($Port -notmatch '^COM[0-9]+$') {throw 'Invalid COM port'}
            $options+=@('--upload-port',$Port)
        }
    }
    & $python -m platformio run -j 3 -d $Project @options
    if ($LASTEXITCODE) {throw 'Firmware build failed'}
} finally {
    $env:Path=$oldPath
    $env:COMPILER_PATH=$oldCompiler
}
