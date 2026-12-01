@echo off
chcp 65001 >nul
title Schulz Calibracao - Emissao de Certificados
:: Lancador do sistema (duplo clique). Sem argumentos abre a interface; com argumentos usa o terminal.
:: Exemplo: Schulz_Calibracao.bat planilha.xlsx --setor "Usinagem I"
:: 1. Entra na pasta do projeto (caminho dinamico, o projeto pode ser movido)
cd /d "%~dp0"
:: 2. Usa o Python do ambiente virtual; se nao existir, usa o Python global
set "PY=%~dp0venv\Scripts\python.exe"
if not exist "%PY%" set "PY=python"
"%PY%" "%~dp007_gerador_certificado.py" %*
:: 3. Mantem a janela aberta para leitura de mensagens
echo.
echo Processo finalizado. Pressione qualquer tecla para fechar...
pause >nul
