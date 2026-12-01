@echo off
chcp 65001 >nul
title Schulz Calibracao - Instalacao do ambiente
:: Cria o ambiente virtual (venv) na pasta do projeto e instala as dependencias. Executar uma unica vez.
cd /d "%~dp0"
python --version
if errorlevel 1 (
  echo Python nao encontrado. Instale o Python 3.10 ou superior e marque 'Add python.exe to PATH'.
  pause
  exit /b 1
)
if not exist "%~dp0venv\Scripts\python.exe" python -m venv venv
"%~dp0venv\Scripts\python.exe" -m pip install --upgrade pip
"%~dp0venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
  echo FALHA ao instalar as dependencias.
  pause
  exit /b 1
)
echo.
echo Ambiente pronto. Use Schulz_Calibracao.bat para abrir o sistema.
pause >nul
