@echo off
rem ---------------------------------------------------------------------------------------------------------------
rem BANxOpen: the one place the folder settings live. Both deploy_local.bat and the NX launch .bat call this, so they
rem always agree on where the tools and the standards are.
rem
rem     call "%~dp0banxopen_env.bat"
rem
rem Values already set (e.g. by the launch .bat) are kept; only empty ones get the defaults below.
rem ---------------------------------------------------------------------------------------------------------------

if not defined ENV_LEVEL  set "ENV_LEVEL=DEV"
if not defined NX_Version set "NX_Version=2606"

rem The custom directory: application\, lib\, startup\, config\ (custom_dirs.dat lists this folder).
set "BANXOPEN_ROOT=%USERPROFILE%\%ENV_LEVEL%\Designcenter\%NX_Version%"

rem The file NX reads its custom directories from (written by deploy_local.bat).
set "UGII_CUSTOM_DIRECTORY_FILE=%BANXOPEN_ROOT%\config\custom_dirs.dat"

rem Optional: the site's own custom_dirs.dat. Its entries are copied into ours, because ours replaces it.
rem set "BANXOPEN_SITE_CUSTOM_DIRS=\\server\nx\%NX_Version%\custom_dirs.dat"

rem Standards: one root, a folder per module under it (%STANDARDS_DIR%\MATERIAL, %STANDARDS_DIR%\SHEETMETAL). The
rem variable and folder names are as lib\banxopen\foundation\standards.json names them. The tools read it through NX
rem (Session.GetEnvironmentVariableValue), so it only has to be set for the NX session.
rem Local testing keeps the standards under the root; point it at a share for a shared setup.
if not defined STANDARDS_DIR set "STANDARDS_DIR=%BANXOPEN_ROOT%\standards"
