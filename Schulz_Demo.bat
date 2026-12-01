@echo off
chcp 65001 >nul
title Schulz Calibracao - Demonstracao com planilhas de exemplo
:: Gera as planilhas de exemplo, importa as tres e salva a saida em evidencia_execucao.txt
cd /d "%~dp0"
set "PY=%~dp0venv\Scripts\python.exe"
if not exist "%PY%" set "PY=python"
if exist schulz_calibracao.db del schulz_calibracao.db
"%PY%" --version > evidencia_execucao.txt 2>&1
"%PY%" 07_gerador_certificado.py --gerar-exemplo >> evidencia_execucao.txt 2>&1
for %%F in (inconsistente aprovado reprovado) do (
  echo. >> evidencia_execucao.txt
  echo === exemplo_Registro_MMC_%%F.xlsx === >> evidencia_execucao.txt
  "%PY%" 07_gerador_certificado.py exemplo_Registro_MMC_%%F.xlsx --setor "Usinagem I" >> evidencia_execucao.txt 2>&1
)
echo. >> evidencia_execucao.txt
echo === Medicoes gravadas no SQLite === >> evidencia_execucao.txt
"%PY%" 07_gerador_certificado.py --listar >> evidencia_execucao.txt 2>&1
type evidencia_execucao.txt
echo.
echo Certificados na pasta 'certificados'. Evidencia salva em evidencia_execucao.txt
pause >nul
