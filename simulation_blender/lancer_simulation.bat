@echo off
rem Ouvre Blender avec la simulation. Definir BLENDER si Blender est installe ailleurs.
if not defined BLENDER for /d %%D in ("C:\Program Files\Blender Foundation\Blender *") do set "BLENDER=%%D\blender.exe"
start "" "%BLENDER%" --python "%~dp0main.py"
