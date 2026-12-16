@echo off
rem ---------------------------------------------------------------------------------------------------------------
rem BANxOpen: the folder settings for the NX launch .bat (see launch_nx_lines.bat), so it knows where the tools, the
rem settings and the standards are. deploy_local.bat does not use it: its TARGET is set in the file itself.
rem
rem     call "%~dp0banxopen_env.bat"
rem
rem Values already set (e.g. by the launch .bat) are kept; only empty ones get the defaults below.
rem ---------------------------------------------------------------------------------------------------------------

if not defined ENV_LEVEL  set "ENV_LEVEL=DEV"
if not defined NX_Version set "NX_Version=2606"

rem The custom directory: application\, lib\, startup\, config\ (custom_dirs.dat lists this folder).
set "BANXOPEN_ROOT=%USERPROFILE%\%ENV_LEVEL%\Designcenter\%NX_Version%"

rem The file NX reads its custom directories from (kept by hand; deploy\custom_dirs.dat.example is a template).
set "UGII_CUSTOM_DIRECTORY_FILE=%BANXOPEN_ROOT%\config\custom_dirs.dat"

rem Optional: the site's own custom_dirs.dat. Its entries are copied into ours, because ours replaces it.
rem set "BANXOPEN_SITE_CUSTOM_DIRS=\\server\nx\%NX_Version%\custom_dirs.dat"

rem Two locations, each a root with a folder per module under it. The variables and folder names are as
rem lib\banxopen\foundation\standards.json names them (its "settings" and "standards" sections; a module's folder may
rem be named differently in each). The tools read both variables through NX (Session.GetEnvironmentVariableValue), so
rem they only have to be set for the NX session.
rem
rem Settings (config files: material-library-rules.json, sheetmetal-settings.json, bead-settings.json):
rem   %UGII_SITE_DIR%\Settings\<module folder>. UGII_SITE_DIR is NX's own site folder and is NOT set here: it comes
rem   from the NX launch .bat as the site has it.
if defined UGII_SITE_DIR set "BANXOPEN_SETTINGS_DIR=%UGII_SITE_DIR%\Settings"
rem
rem Standards (standard files: material libraries, the sheet metal standards file, bead workbooks):
rem   %STANDARDS_DIR%\<module folder>. Local testing keeps them under the root; point it at a share for a shared setup.
if not defined STANDARDS_DIR set "STANDARDS_DIR=%BANXOPEN_ROOT%\standards"
