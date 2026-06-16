@echo off
setlocal
set "PIDFILE=%~dp0browser_to_discord.pid"
if not exist "%PIDFILE%" (
  echo PIDファイルが見つかりません。既に停止済みか未起動です。
  pause
  exit /b
)
set /p PID=<"%PIDFILE%"
echo PID %PID% を停止します...
taskkill /PID %PID% /F
endlocal
