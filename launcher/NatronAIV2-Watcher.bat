@echo off
REM Natron AI V2 - headless watcher.
REM
REM   NatronAIV2-Watcher.bat                       use the saved queue folder
REM   NatronAIV2-Watcher.bat "D:\path\to\_queue"   watch this folder
REM   NatronAIV2-Watcher.bat "D:\..\_queue" --once drain the queue and exit
REM
REM Runs in this console so the log is visible; Ctrl+C stops it.
setlocal
set "HERE=%~dp0"
set "PATH=%HERE%bin;%PATH%"
set "OFX_PLUGIN_PATH=%HERE%Plugins\OFX\Natron"
set "NATRONAI_HOME=%HERE%Resources\NatronAI-V2"
set "NATRONAI_FONT_DIR=%HERE%Resources\Fonts"
if exist "%HERE%Resources\OpenColorIO-Configs\blender\config.ocio" (
    set "OCIO=%HERE%Resources\OpenColorIO-Configs\blender\config.ocio"
)

if not "%~1"=="" set "NATRONAI_QUEUE_DIR=%~1"
if /i "%~2"=="--once" set "NATRONAI_ONCE=1"

echo Natron AI V2 - autonomous watcher
if defined NATRONAI_QUEUE_DIR echo Queue: %NATRONAI_QUEUE_DIR%
"%HERE%bin\NatronRenderer.exe" -t "%HERE%Resources\NatronAI-V2\watcher_main.py"
endlocal
