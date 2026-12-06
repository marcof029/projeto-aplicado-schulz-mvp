@echo off
REM Build do executavel Schulz_Calibracao.exe (rodar no WINDOWS, na pasta do projeto)
REM Requisitos: Python 3.10+ instalado e no PATH (marcar "Add python.exe to PATH" na instalacao)
python --version
python -m pip install --upgrade pip
python -m pip install -r requirements.txt pyinstaller
python -m PyInstaller --noconfirm --clean --onefile --noconsole --noupx --name Schulz_Calibracao ^
  --paths . --hidden-import 04_classes --collect-submodules reportlab.graphics.barcode --add-data "03_banco.sql;." 07_gerador_certificado.py
if errorlevel 1 (echo FALHA NO BUILD & exit /b 1)
if not exist dist\exemplos mkdir dist\exemplos
python 07_gerador_certificado.py --gerar-exemplo
move /y exemplo_Registro_MMC_*.xlsx dist\exemplos\ >nul
echo.
echo Build concluido: dist\Schulz_Calibracao.exe
echo Teste:  dist\Schulz_Calibracao.exe dist\exemplos\exemplo_Registro_MMC_aprovado.xlsx --setor "Usinagem I"
