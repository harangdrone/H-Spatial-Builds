@echo off
rem Build hs-media for Windows. Run in a Visual Studio x64 command prompt.  Usage: media\build-windows.cmd <output folder>
setlocal
set OUT=%~1
if not exist "%OUT%\hs-media" mkdir "%OUT%\hs-media"
cl /nologo /O2 /EHsc /W3 /std:c++17 /MT /DUNICODE /D_UNICODE "%~dp0hs-media.cpp" /Fo"%OUT%\hs-media\\" /Fe"%OUT%\hs-media\hs-media.exe" ^
  /link mfplat.lib mfreadwrite.lib mfuuid.lib ole32.lib windowscodecs.lib propsys.lib d3d11.lib dxgi.lib || exit /b 1
del "%OUT%\hs-media\*.obj"
copy /y "%~dp0..\LICENSE" "%OUT%\hs-media\LICENSE.txt" >nul
