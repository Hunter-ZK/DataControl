@echo off
setlocal EnableExtensions DisableDelayedExpansion
chcp 65001 >nul
pushd "%~dp0" || exit /b 1
if exist "application\scripts\demo_runtime.py" cd application
if not exist "scripts\demo_runtime.py" goto unpack
if not exist "demo-requirements.lock" goto unpack
if not defined DC_DEMO_HOME set "DC_DEMO_HOME=%LOCALAPPDATA%\DataControl\NativeDemo"
set "runtime=%DC_DEMO_HOME%\runtime"
set "arch=%PROCESSOR_ARCHITECTURE%"
if defined PROCESSOR_ARCHITEW6432 set "arch=%PROCESSOR_ARCHITEW6432%"
if /i "%arch%"=="AMD64" goto x64
if /i "%arch%"=="ARM64" goto arm
echo 本启动器仅支持 64 位 Windows。
goto fail

:x64
set "wheel=c6/3b/0c1e2fe29bb0d87f6ba80b278c70f1d6b773646b548c56e8c99c5e48ac4c/uv-0.13.15-py3-none-win_amd64.whl"
set "sha=6183584b554ee33119f58fde4fb7b30bbabc31515a8b4f6bcc7933dc9810c97b"
set "binary=45c687af6312f73abf226c5ac9f5cb982511106ffd129e1116126db670feb607"
goto setup

:arm
set "wheel=ec/f1/c538715e3d99e2426567d5d5ad551b97f2aef2015f8365502c8c0ab5fbd5/uv-0.13.15-py3-none-win_arm64.whl"
set "sha=cc51dc81a84f4213d005ba6f81e024da00b7e9ef9730c7f839c357b65ab8f9f1"
set "binary=cae1bde71e56ddb730a27a992b1811cde67a6c7f39164b3129f8794d25240c69"

:setup
echo DataControl · 正在检查本机验收环境。首次安装需联网，请保留此窗口。
set "DC_DEMO_UV=%runtime%\uv-0.13.15-%arch%.exe"
rem Verify the wheel before extracting its single executable. No execution policy changes.
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -NonInteractive -Command ^
  "$ErrorActionPreference='Stop'; $ProgressPreference='SilentlyContinue';" ^
  "if(-not [IO.Path]::IsPathRooted($env:DC_DEMO_HOME)){throw 'Use an absolute DC_DEMO_HOME'};" ^
  "function Digest($file){(Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash};" ^
  "if([IO.File]::Exists($env:DC_DEMO_UV) -and (Digest $env:DC_DEMO_UV) -eq $env:binary){exit 0};" ^
  "$temp=[IO.Path]::Combine($env:runtime,[IO.Path]::GetRandomFileName());" ^
  "[void][IO.Directory]::CreateDirectory($temp); try {" ^
  "$file=Join-Path $temp 'uv.whl'; $exe=Join-Path $temp 'uv.exe';" ^
  "[Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12;" ^
  "Invoke-WebRequest -UseBasicParsing -TimeoutSec 240 -Uri ('https://files.pythonhosted.org/packages/'+$env:wheel) -OutFile $file;" ^
  "if((Digest $file) -ne $env:sha){throw 'Installer hash mismatch'};" ^
  "Add-Type -AssemblyName System.IO.Compression.FileSystem; $zip=[IO.Compression.ZipFile]::OpenRead($file);" ^
  "try {[IO.Compression.ZipFileExtensions]::ExtractToFile($zip.GetEntry('uv-0.13.15.data/scripts/uv.exe'),$exe)} finally {$zip.Dispose()};" ^
  "if((Digest $exe) -ne $env:binary){throw 'Executable hash mismatch'};" ^
  "Move-Item -LiteralPath $exe -Destination $env:DC_DEMO_UV -Force" ^
  "} finally {Remove-Item -LiteralPath $temp -Force -Recurse}"
if errorlevel 1 goto fail
for /f "tokens=1 delims==" %%v in ('set UV_ 2^>nul') do set "%%v="
set "VIRTUAL_ENV="
set "PYTHONPATH="
set "PYTHONHOME="
set "UV_PYTHON_INSTALL_DIR=%runtime%\python"
set "UV_CACHE_DIR=%runtime%\cache"
"%DC_DEMO_UV%" run --no-config --no-project --isolated --python cpython@3.13 --system-certs --quiet python -I -X utf8 -u scripts\demo_runtime.py %*
if errorlevel 1 goto fail
popd
exit /b 0

:unpack
echo 请先解压整个 DataControl 压缩包，再双击启动文件。
:fail
echo 启动未完成。请检查上方错误、解压目录和网络。首次安装需要访问 PyPI 和 GitHub。
if not defined CI if "%~1"=="" pause
if not defined CI if "%~1"=="--refresh" pause
popd
exit /b 1
