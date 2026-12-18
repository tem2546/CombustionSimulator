@echo off
cd /d "%~dp0python"
python subaru_simulator.py --transient
if errorlevel 1 pause
