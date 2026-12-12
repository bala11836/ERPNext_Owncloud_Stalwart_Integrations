@echo off
rem Set up the thin client on this Windows PC (P195): runs install-thinclient.ps1 as administrator with this build's
rem fingerprint (the SHA-256 of SHA256SUMS), written in here when the bundle was built (owner, 8 December 2026).
rem Compare the fingerprint below with the one in the release record or the administrator's message.
set SUMS=@SUMS@
net session >nul 2>&1
if errorlevel 1 (
  echo Asking Windows for administrator rights...
  powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
  exit /b
)
echo Bundle fingerprint: %SUMS%
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install-thinclient.ps1" -SumsSha256 %SUMS%
echo.
pause
