@echo off
rem Um unico comando: sem argumentos abre o painel interativo.
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File "%~dp0scripts\aray-vexa.ps1" %*
