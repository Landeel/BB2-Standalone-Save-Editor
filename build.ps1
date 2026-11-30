# Builds the standalone BB2Editor.exe into dist\
# Needs Python 3 and a PyInstaller whose bootloader was compiled locally (see tools\build_bootloader.ps1).
# The stock pip bootloader is shared with a lot of malware, which makes AI-based antivirus engines flag the exe.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$ver = (Select-String -Path src\updater.py -Pattern 'APP_VERSION = "([\d.]+)"').Matches[0].Groups[1].Value
$parts = @($ver.Split(".") | ForEach-Object { [int]$_ })
while ($parts.Count -lt 4) { $parts += 0 }
$tuple = ($parts -join ", ")

New-Item -ItemType Directory -Force build | Out-Null
@"
VSVersionInfo(
  ffi=FixedFileInfo(filevers=($tuple), prodvers=($tuple), mask=0x3f, flags=0x0, OS=0x40004,
                    fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('040904B0', [
      StringStruct('CompanyName', 'MRLN'),
      StringStruct('FileDescription', 'BB2 Editor - save editor for the Boundless Black 2 ROM hack'),
      StringStruct('FileVersion', '$ver'),
      StringStruct('InternalName', 'BB2Editor'),
      StringStruct('LegalCopyright', 'Created by MRLN - github.com/Landeel/BB2-Standalone-Save-Editor'),
      StringStruct('OriginalFilename', 'BB2Editor.exe'),
      StringStruct('ProductName', 'BB2 Editor'),
      StringStruct('ProductVersion', '$ver')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"@ | Out-File -Encoding utf8 build\version_info.txt

$py = Join-Path $PSScriptRoot ".venv-build\Scripts\python.exe"
if (-not (Test-Path $py)) { throw "Run tools\build_bootloader.ps1 first." }
$ErrorActionPreference = "Continue"   # PyInstaller logs to stderr
& $py -m PyInstaller --noconfirm --clean --onefile --windowed --noupx --name BB2Editor `
    --icon "$PSScriptRoot\assets\BB2Editor.ico" `
    --add-data "$PSScriptRoot\assets\BB2Editor.ico;." `
    --version-file "$PSScriptRoot\build\version_info.txt" `
    --distpath dist --workpath build --specpath build --paths src src\app.py
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }
