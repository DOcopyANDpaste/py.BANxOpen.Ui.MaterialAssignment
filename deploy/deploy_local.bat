@echo off
rem ---------------------------------------------------------------------------------------------------------------
rem BANxOpen deploy: copies everything in this folder into TARGET: application\, startup\, lib\, config\ (with your
rem custom_dirs.dat), VERSION.txt, and anything else you put in the zip. Only this file itself is left out.
rem
rem Unzip, set TARGET below, close NX, then double-click this file.
rem ---------------------------------------------------------------------------------------------------------------
setlocal EnableExtensions

rem ---- Enter the folder to deploy to. ----
set "TARGET=%USERPROFILE%\DEV\Designcenter\2606"

set "SOURCE=%~dp0"
if "%SOURCE:~-1%"=="\" set "SOURCE=%SOURCE:~0,-1%"

if not exist "%SOURCE%\application\" (
    echo %SOURCE% has no application\ folder: run this from the unzipped build folder.
    goto :done
)

rem NX keeps loaded menus and Python modules until it restarts.
tasklist /FI "IMAGENAME eq ugraf.exe" 2>nul | find /I "ugraf.exe" >nul
if not errorlevel 1 (
    echo NX is running. Close NX, then deploy again.
    goto :done
)

echo Deploying %SOURCE%
echo       to %TARGET%

rem Files unzipped from a download carry Windows' "downloaded from the internet" mark and may be read-only, and
rem robocopy copies both along. Clear them on the unzipped files first, so what lands in TARGET are plain files that
rem take their permissions from TARGET. Nothing here sets or limits access.
attrib -R "%SOURCE%\*" /S /D >nul
powershell -NoProfile -ExecutionPolicy Bypass -Command "Get-ChildItem -LiteralPath '%SOURCE%' -Recurse -File | Unblock-File" >nul 2>&1

rem Everything, copied over; files already in TARGET that the zip does not have are kept.
robocopy "%SOURCE%" "%TARGET%" /E /XF "%~nx0" *.pyc /XD __pycache__ /NFL /NDL /NJH /NJS /NP >nul
if errorlevel 8 (echo Copying failed. & goto :done)

rem lib\banxopen\<package>: each mirrored, so a module removed from the build does not linger.
for /D %%P in ("%SOURCE%\lib\banxopen\*") do (
    robocopy "%%~fP" "%TARGET%\lib\banxopen\%%~nxP" /MIR /XD __pycache__ /XF *.pyc /NFL /NDL /NJH /NJS /NP >nul
    if errorlevel 8 (echo Copying lib\banxopen\%%~nxP failed. & goto :done)
)

echo Done.

:done
echo.
pause
endlocal
