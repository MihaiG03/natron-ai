@echo off
REM Natron AI V2 - standalone watcher diagnostic.
REM
REM   test_watcher.bat --queue "C:/NatronAI/_queue" --verbose
REM   test_watcher.bat --queue "..." --wait        keep watching, do not exit
REM
REM Runs test_watcher.py inside Natron's interpreter, which is where the node
REM graph lives. Point NATRON_DIR at the installation if it is not the default.
setlocal EnableDelayedExpansion

if "%NATRON_DIR%"=="" set "NATRON_DIR=C:\Program Files\Natron"
if not exist "%NATRON_DIR%\bin\NatronRenderer.exe" (
    echo [FATAL] NatronRenderer.exe not found under "%NATRON_DIR%".
    echo         Set NATRON_DIR to the folder that contains bin\.
    exit /b 3
)

set "HERE=%~dp0"
set "PATH=%NATRON_DIR%\bin;%PATH%"
set "OFX_PLUGIN_PATH=%NATRON_DIR%\Plugins\OFX\Natron"
set "NATRONAI_FONT_DIR=%NATRON_DIR%\Resources\Fonts"
if exist "%NATRON_DIR%\Resources\NatronAI-V2\natronai" (
    set "NATRONAI_HOME=%NATRON_DIR%\Resources\NatronAI-V2"
) else (
    set "NATRONAI_HOME=%HERE%..\src"
)
if exist "%NATRON_DIR%\Resources\OpenColorIO-Configs\blender\config.ocio" (
    set "OCIO=%NATRON_DIR%\Resources\OpenColorIO-Configs\blender\config.ocio"
)

REM NatronRenderer parses its own command line, so pass ours through the
REM environment instead.
set "NATRONAI_TEST_ARGS=%*"

"%NATRON_DIR%\bin\NatronRenderer.exe" -t "%HERE%test_watcher.py"
exit /b %ERRORLEVEL%
