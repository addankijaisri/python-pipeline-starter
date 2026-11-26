@echo off
echo Starting Python pipeline...

python pipeline.py

if errorlevel 1 exit /b 1

echo Pipeline completed successfully!