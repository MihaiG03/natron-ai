@echo off
REM Natron AI V2 - GUI launcher (fallback when NatronAIV2.exe was not built).
REM Sits in the installation root, next to bin\ and Resources\.
setlocal
set "HERE=%~dp0"
set "PATH=%HERE%bin;%PATH%"
set "OFX_PLUGIN_PATH=%HERE%Plugins\OFX\Natron"
set "NATRONAI_HOME=%HERE%Resources\NatronAI-V2"
set "NATRON_PLUGIN_PATH=%HERE%Resources\NatronAI-V2"
set "NATRONAI_FONT_DIR=%HERE%Resources\Fonts"
if exist "%HERE%Resources\OpenColorIO-Configs\blender\config.ocio" (
    set "OCIO=%HERE%Resources\OpenColorIO-Configs\blender\config.ocio"
)
start "" "%HERE%bin\Natron.exe" %*
endlocal
