@echo off
chcp 65001 >nul
title Atualizador Saimo TV - LG 2017 (webOS 3.5)
cd /d "%~dp0"
python "%~dp0atualizar_saimo_lg2017.py" %*
echo.
pause
