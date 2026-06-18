@echo off
setlocal
set "PIDFILE=%~dp0browser_to_discord.pid"
if not exist "%PIDFILE%" (
  echo PIDファイルが見つかりません。既に停止済みか未起動です。
  pause
  exit /b
)
for /f "usebackq tokens=* delims=" %%A in ("%PIDFILE%") do set PID=%%A
echo PID %PID% を停止します...
taskkill /PID %PID% /F
if %errorlevel% equ 0 (
  echo 停止しました。
  del "%PIDFILE%"
) else (
  echo 停止に失敗しました。既に終了している可能性があります。
)
endlocal
pause
