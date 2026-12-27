@echo off
REM ======================================================================
REM  JRA cushion value fetch (Task Scheduler): weekly, Monday 07:30
REM  scripts/fetch_cushion_jra.py --apply  -> keiba.db cushion_value
REM  INSERT OR IGNORE only (existing rows are never overwritten).
REM  The JRA current-week page keeps only ~4 weeks, so run at least twice
REM  a month. Archive PDFs (published after each meeting) back-fill gaps.
REM  2026-12-27: created (cushion_value had no writer, stopped 2026-03-29).
REM  Plain-ASCII comments only (see feedback_task_scheduler_ascii).
REM ======================================================================
setlocal
set PROJ=C:\Users\westr\norishiko_ai
set PYEXE=py
set PYTHONIOENCODING=utf-8
set PYTHONUTF8=1
set LOGDIR=%PROJ%\logs

if not exist "%LOGDIR%" mkdir "%LOGDIR%"

for /f "usebackq" %%i in (`%PYEXE% -c "import datetime; print(datetime.datetime.now().strftime('%%Y%%m%%d_%%H%%M%%S'))"`) do set STAMP=%%i
set LOGFILE=%LOGDIR%\cushion_fetch_%STAMP%.log

cd /d "%PROJ%"
echo [%date% %time%] cushion fetch start >> "%LOGFILE%"
"%PYEXE%" -X utf8 scripts\fetch_cushion_jra.py --apply >> "%LOGFILE%" 2>&1
set RC=%ERRORLEVEL%
echo [%date% %time%] cushion fetch rc=%RC% >> "%LOGFILE%"

endlocal & exit /b %RC%
