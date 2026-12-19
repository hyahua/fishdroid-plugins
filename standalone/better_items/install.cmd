@echo off
setlocal
chcp 65001 >nul
set "PYTHONUTF8=1"
set "root=%~1"
if not defined root set "root=%~dp0.."
if not exist "%root%\app\plugins_530.py" (
  echo 请将包含 app、web、runtime 的 FishMeow 主程序文件夹拖到 install.cmd 上。
  pause
  exit /b 1
)
if not exist "%root%\runtime\python\python.exe" (
  echo 未找到程序自带的 Python，请核对目标目录。
  pause
  exit /b 1
)
set "PYTHONPATH=%root%\runtime\site-packages"
set "script=%~dp0setup\install.py"
if not exist "%script%" set "script=%~dp0install.py"
"%root%\runtime\python\python.exe" -B "%script%" "%root%"
pause

