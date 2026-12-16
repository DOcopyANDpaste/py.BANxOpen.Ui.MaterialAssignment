@echo off
rem ---------------------------------------------------------------------------------------------------------------
rem BANxOpen deploy: copies this folder's application\, startup\ and lib\ into TARGET. Nothing else: no settings,
rem no standards, no custom_dirs.dat, no environment variables.
rem
rem Unzip the build, then double-click this file (it sits in the build folder). Set TARGET below first.
rem ---------------------------------------------------------------------------------------------------------------
setlocal EnableExtensions

rem ---- Enter the folder to deploy to (the one your custom_dirs.dat lists). ----
set "TARGET=%USERPROFILE%\DEV\Designcenter\2606"

set "SOURCE=%~dp0"
if "%SOURCE:~-1%"=="\" set "SOURCE=%SOURCE:~0,-1%"

for %%F in (application startup lib) do (
    if not exist "%SOURCE%\%%F\" (
        echo %SOURCE% has no %%F\ folder: run this from the unzipped build folder.
        goto :done
    )
)

rem NX keeps loaded menus and Python modules until it restarts.
tasklist /FI "IMAGENAME eq ugraf.exe" 2>nul | find /I "ugraf.exe" >nul
if not errorlevel 1 (
    echo NX is running. Close NX, then deploy again.
    goto :done
)

echo Deploying %SOURCE%
echo       to %TARGET%

rem application\ and startup\: copied over; other tools' files there are kept.
for %%F in (application startup) do (
    robocopy "%SOURCE%\%%F" "%TARGET%\%%F" /E /XD __pycache__ /XF *.pyc /NFL /NDL /NJH /NJS /NP >nul
    if errorlevel 8 (echo Copying %%F\ failed. & goto :done)
)

rem lib\banxopen\<package>: each mirrored, so a module removed from the build does not linger.
for /D %%P in ("%SOURCE%\lib\banxopen\*") do (
    robocopy "%%~fP" "%TARGET%\lib\banxopen\%%~nxP" /MIR /XD __pycache__ /XF *.pyc /NFL /NDL /NJH /NJS /NP >nul
    if errorlevel 8 (echo Copying lib\banxopen\%%~nxP failed. & goto :done)
)

if exist "%SOURCE%\VERSION.txt" copy /Y "%SOURCE%\VERSION.txt" "%TARGET%\VERSION.txt" >nul
echo Done.

:done
echo.
pause
endlocal
