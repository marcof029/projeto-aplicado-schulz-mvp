#!/usr/bin/env bash
# Build de verificacao em Linux/macOS (gera binario nativo, nao .exe). O .exe e gerado com build_exe.bat no Windows.
set -e
python3 -m pip install -r requirements.txt pyinstaller
python3 -m PyInstaller --noconfirm --clean --onefile --name Schulz_Calibracao --paths . \
  --hidden-import 04_classes --add-data "03_banco.sql:." 07_gerador_certificado.py
