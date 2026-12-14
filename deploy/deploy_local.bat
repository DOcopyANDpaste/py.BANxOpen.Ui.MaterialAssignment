@echo off
rem ---------------------------------------------------------------------------------------------------------------
rem BANxOpen local test deployment: copies a built folder into %BANXOPEN_ROOT% and writes config\custom_dirs.dat.
rem
rem     deploy_local.bat "<built folder>"
rem
rem <built folder> is what scripts\build_test_folder.py creates (dist\BANxOpen-MaterialAssignment-<date>-<time>):
rem application\, lib\, startup\, standards\ (optional), VERSION.txt.
rem
rem application\, lib\ and startup\ are mirrored (robocopy /MIR): files removed from the build are removed here too,
rem so no stale module or __pycache__ is left behind. standards\ is copied only where the root has none yet, so
rem local edits to the standards are never overwritten.
rem ---------------------------------------------------------------------------------------------------------------
setlocal EnableExtensions

call "%~dp0banxopen_env.bat"

set "SOURCE=%~1"
if "%SOURCE%"=="" (
    echo Usage: %~nx0 "<built folder>"
    exit /b 1
)
for %%F in (application lib startup) do (
    if not exist "%SOURCE%\%%F\" (
        echo %SOURCE% has no %%F\ folder: is it a built folder?
        exit /b 1
    )
)

rem NX keeps loaded menus and Python modules until it restarts: deploy with NX closed.
tasklist /FI "IMAGENAME eq ugraf.exe" 2>nul | find /I "ugraf.exe" >nul
if not errorlevel 1 (
    echo NX is running. Close NX, then deploy again.
    exit /b 1
)

echo Deploying %SOURCE%
echo       to %BANXOPEN_ROOT%

for %%F in (application lib startup) do (
    robocopy "%SOURCE%\%%F" "%BANXOPEN_ROOT%\%%F" /MIR /XD __pycache__ /XF *.pyc /NFL /NDL /NJH /NJS /NP >nul
    if errorlevel 8 (
        echo Copying %%F\ failed.
        exit /b 1
    )
)

if exist "%SOURCE%\standards\" (
    rem The module folders, as lib\banxopen\foundation\standards.json names them.
    for %%M in (MATERIAL SHEETMETAL) do (
        if exist "%SOURCE%\standards\%%M\" if not exist "%BANXOPEN_ROOT%\standards\%%M\" (
            robocopy "%SOURCE%\standards\%%M" "%BANXOPEN_ROOT%\standards\%%M" /E /NFL /NDL /NJH /NJS /NP >nul
            if errorlevel 8 (
                echo Copying standards\%%M\ failed.
                exit /b 1
            )
        )
    )
)

if exist "%SOURCE%\VERSION.txt" copy /Y "%SOURCE%\VERSION.txt" "%BANXOPEN_ROOT%\VERSION.txt" >nul

rem custom_dirs.dat: the site's entries first (ours replaces the site's file), then this root, fully expanded.
rem No comment lines: whether NX accepts them is not verified yet.
if not exist "%BANXOPEN_ROOT%\config\" mkdir "%BANXOPEN_ROOT%\config"
type nul > "%UGII_CUSTOM_DIRECTORY_FILE%"
if defined BANXOPEN_SITE_CUSTOM_DIRS (
    if exist "%BANXOPEN_SITE_CUSTOM_DIRS%" (
        findstr /V /B /C:"#" "%BANXOPEN_SITE_CUSTOM_DIRS%" >> "%UGII_CUSTOM_DIRECTORY_FILE%"
    ) else (
        echo Warning: BANXOPEN_SITE_CUSTOM_DIRS not found: %BANXOPEN_SITE_CUSTOM_DIRS%
    )
)
>> "%UGII_CUSTOM_DIRECTORY_FILE%" echo %BANXOPEN_ROOT%

echo.
echo Done. %UGII_CUSTOM_DIRECTORY_FILE%:
type "%UGII_CUSTOM_DIRECTORY_FILE%"
echo.
for %%M in (MATERIAL SHEETMETAL) do (
    if not exist "%STANDARDS_DIR%\%%M\" echo Warning: no %%M standards folder: %STANDARDS_DIR%\%%M
)
endlocal
exit /b 0
