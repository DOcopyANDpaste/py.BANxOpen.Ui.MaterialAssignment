@echo off
rem ---------------------------------------------------------------------------------------------------------------
rem BANxOpen local test deployment: copies a built folder into %BANXOPEN_ROOT%, its settings into
rem %UGII_SITE_DIR%\Settings and its standards into %STANDARDS_DIR%, and writes config\custom_dirs.dat.
rem
rem     deploy_local.bat "<built folder>"
rem
rem <built folder> is what scripts\build_test_folder.py creates (dist\BANxOpen-MaterialAssignment-<date>-<time>):
rem application\, lib\, startup\, settings\ and standards\ (each optional), VERSION.txt.
rem
rem application\, lib\ and startup\ are mirrored (robocopy /MIR): files removed from the build are removed here too,
rem so no stale module or __pycache__ is left behind. Each module folder in settings\ and standards\ is copied only
rem where the target has none yet, so edits to the config and standard files are never overwritten. The build named
rem those folders from lib\banxopen\foundation\standards.json, so this script needs no folder names of its own.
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
if exist "%SOURCE%\settings\" if not defined UGII_SITE_DIR (
    echo UGII_SITE_DIR is not set, so the settings have nowhere to go. Set it as the NX launch .bat does, then deploy again.
    exit /b 1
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

call :copy_new_folders "%SOURCE%\settings" "%BANXOPEN_SETTINGS_DIR%" || exit /b 1
call :copy_new_folders "%SOURCE%\standards" "%STANDARDS_DIR%" || exit /b 1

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
echo Settings (config files) in %BANXOPEN_SETTINGS_DIR%:
if exist "%BANXOPEN_SETTINGS_DIR%\" (dir /B /S "%BANXOPEN_SETTINGS_DIR%\*.json" 2>nul) else (echo   none: the tools stop at start-up until they are added)
echo Standards (standard files) in %STANDARDS_DIR%:
if exist "%STANDARDS_DIR%\" (dir /B /AD "%STANDARDS_DIR%" 2>nul) else (echo   none: the tools stop at start-up until they are added)
endlocal
exit /b 0

rem ---------------------------------------------------------------------------------------------------------------
rem copy_new_folders <from> <to>: each folder in <from> into <to>, only where <to> has no folder of that name yet.
:copy_new_folders
if not exist "%~1\" exit /b 0
for /D %%M in ("%~1\*") do (
    if exist "%~2\%%~nxM\" (
        echo   kept the existing %~2\%%~nxM
    ) else (
        robocopy "%%~fM" "%~2\%%~nxM" /E /NFL /NDL /NJH /NJS /NP >nul
        if errorlevel 8 (
            echo Copying %%~fM failed.
            exit /b 1
        )
        echo   added %~2\%%~nxM
    )
)
exit /b 0
