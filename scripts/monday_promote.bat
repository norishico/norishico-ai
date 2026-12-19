@echo off
REM ======================================================================
REM  ??? ??fetch + ???? (Windows Task Scheduler)
REM  ???????JVLink?????????MON 06:30?????prod??
REM  fetch_and_build.py (no --skip-fetch, no --parallel) = JV-Link??+swap
REM ======================================================================
setlocal
set ROOT=C:\Users\westr\norishiko_ai
set LOGDIR=%ROOT%\logs
if not exist "%LOGDIR%" mkdir "%LOGDIR%"

set STAMP=%date:~0,4%%date:~5,2%%date:~8,2%_%time:~0,2%%time:~3,2%%time:~6,2%
set STAMP=%STAMP: =0%
set LOGFILE=%LOGDIR%\monday_promote_%STAMP%.log

cd /d "%ROOT%"
echo [%date% %time%] monday promote start >> "%LOGFILE%"
py -X utf8 "%ROOT%\fetch_and_build.py" --lookback-days 14 >> "%LOGFILE%" 2>&1
set RC=%ERRORLEVEL%
echo [%date% %time%] fetch_and_build rc=%RC% >> "%LOGFILE%"

REM -- race_name NULL fill (netkeiba scrape for JVLink-promoted dates) --
echo [%date% %time%] fetch_race_names start >> "%LOGFILE%"
py -X utf8 "%ROOT%\scripts\fetch_race_names.py" >> "%LOGFILE%" 2>&1
echo [%date% %time%] fetch_race_names rc=%ERRORLEVEL% >> "%LOGFILE%"

REM -- ??Web??: JVLink HR ????????? sp.netkeiba ???? --
echo [%date% %time%] fetch_dividends_web start >> "%LOGFILE%"
py -X utf8 "%ROOT%\scripts\fetch_dividends_web.py" >> "%LOGFILE%" 2>&1
echo [%date% %time%] fetch_dividends_web rc=%ERRORLEVEL% >> "%LOGFILE%"

REM -- ???????? --
echo [%date% %time%] build_launcher start >> "%LOGFILE%"
py -X utf8 "%ROOT%\build_launcher.py" >> "%LOGFILE%" 2>&1
echo [%date% %time%] build_launcher rc=%ERRORLEVEL% >> "%LOGFILE%"

py -X utf8 "%ROOT%\data_health_check.py" >> "%LOGFILE%" 2>&1
echo [%date% %time%] data_health_check rc=%ERRORLEVEL% >> "%LOGFILE%"

REM -- dashboard ???? --
echo [%date% %time%] build_dashboard start >> "%LOGFILE%"
py -X utf8 "%ROOT%\build_dashboard.py" >> "%LOGFILE%" 2>&1
echo [%date% %time%] build_dashboard rc=%ERRORLEVEL% >> "%LOGFILE%"

echo [%date% %time%] monday promote done >> "%LOGFILE%"
endlocal & exit /b %RC%
