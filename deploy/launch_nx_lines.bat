@echo off
rem ---------------------------------------------------------------------------------------------------------------
rem Lines to add to the custom NX launch .bat, BEFORE it starts NX (ugraf.exe). Not a launcher on its own.
rem
rem They set, for this NX session only:
rem   UGII_CUSTOM_DIRECTORY_FILE  %BANXOPEN_ROOT%\config\custom_dirs.dat (NX loads application\ and startup\ from it)
rem   STANDARDS_DIR               the standard files root, read by the tools through NX:
rem                                 MATERIAL\     the material libraries (*.xml)
rem                                 SHEETMETAL\   the sheet metal standards file, bead workbooks
rem
rem The config files are in %UGII_SITE_DIR%\Settings\ (MATERIAL\material-library-rules.json,
rem SHEETMETAL\sheetmetal-settings.json and bead-settings.json). UGII_SITE_DIR is the site's own, set as today; the
rem tools read it through NX too. Folder names are as lib\banxopen\foundation\standards.json names them.
rem ---------------------------------------------------------------------------------------------------------------

rem If the launch .bat already sets ENV_LEVEL and NX_Version, keep those lines above this call.
call "<path to>\banxopen_env.bat"

rem Optional while testing: reload the banxopen packages on every run of the tool, without restarting NX.
rem set "BANXOPEN_DEV=1"

rem ... the launch .bat then starts NX as it does today, e.g.
rem start "" "%UGII_BASE_DIR%\NXBIN\ugraf.exe"
