# Schulz S.A. - Sistema de Calibração (MVP)
Projeto Aplicado I (AEx) - UniSENAI EAD (ADS/segurança cibernética). Sistema que importa o relatório do Calypso (MMC Zeiss), higieniza os dados, grava no SQLite e emite o certificado de calibração com o parecer APROVADO/REPROVADO.

**Alunos:** Anderson Santos da Silva, Arilene de Fátima de Amorim Pacheco, Izaías Lopes Rocha de Sousa, Marco André Flexa Ramos e Josenaldo Santos.
**Linguagem:** Python 3 (testado em 3.13; use 3.10 ou superior). **Dependências:** `openpyxl` e `reportlab` (`pip install -r requirements.txt`). O restante é biblioteca padrão (`sqlite3`).

## Entregas
| Entrega | Conteúdo | Onde |
|---|---|---|
| AV01 | Análise, requisitos, regras de negócio e ETL | `docs/av01_analise/` |
| AV02 | Modelo de banco de dados (3 tabelas SQLite) | `03_banco.sql`, `03b_dados_exemplo.sql`, `docs/av02_modelo_banco/` |
| AV03 | MVP parte 1: classes POO, DAOs e persistência | `04_classes.py`, `05_main.py`, `06_mvp_parte1.md`, `07_testes.py` |
| AV04 | MVP final: ingestão, certificado e executável | `07_gerador_certificado.py`, `08_mvp_final_manual.md`, `09_testes_gerador.py`, `build_exe.bat` |
| AV05 | Pitch técnico-comercial e vídeo demonstrativo | `av05_pitch/` (slides PDF/PPTX e ficha com roteiro e link do vídeo) |

## Como executar
```text
pip install -r requirements.txt
python 05_main.py                                   # demonstração da AV03 (recria schulz_calibracao.db)
python 07_gerador_certificado.py --gerar-exemplo    # cria planilhas de exemplo
python 07_gerador_certificado.py exemplo_Registro_MMC_aprovado.xlsx --setor "Usinagem I" --mmc 500011
python 07_gerador_certificado.py --listar           # lista as medições gravadas no banco
python 07_gerador_certificado.py                    # abre a interface gráfica
python -m unittest 07_testes.py 09_testes_gerador.py -v
```
O PDF e o TXT do certificado são gravados na pasta `certificados`. Exemplos já emitidos estão em `resultados_testes/`.

## Executável (Windows)
- **Lançador `.bat`** (Guia do Executável): `instalar_ambiente.bat` (uma vez: cria o `venv` e instala as dependências) e depois duplo clique em `Schulz_Calibracao.bat`. `Schulz_Demo.bat` roda os 3 exemplos e salva `evidencia_execucao.txt`.
- **`.exe` único (PyInstaller):** `build_exe.bat` gera `dist\Schulz_Calibracao.exe`.
Detalhes no `08_mvp_final_manual.md`.

## Segurança Cibernética e Conformidade Normativa (Hardening)
Camadas de proteção e rastreabilidade aplicadas ao motor de ingestão, banco relacional e emissão documental:
- **Prevenção contra SQL Injection (CWE-89):** consultas 100% parametrizadas (`?`), lista branca estrita de colunas no DAO e endurecimento da sessão SQLite (`PRAGMA trusted_schema = OFF`, `secure_delete = ON`, `cell_size_check = ON`).
- **Imutabilidade Metrológica no SGBD (`RN-08` / ABNT NBR ISO/IEC 17025 — item 7.11.3):** *triggers* `BEFORE UPDATE` e `BEFORE DELETE` em `medicao` bloqueiam adulteração ou exclusão de ensaios inclusive via acesso externo direto ao `.db`.
- **Defesa na Ingestão de Planilhas:** inspeção estrutural contra *Zip Bomb / XML Bomb* (`CWE-409`), bloqueio de *Formula/DDE Injection* (`CWE-1236`), contenção contra *Path Traversal* (`CWE-22`) e escape XML na renderização PDF.
- **Integridade Criptográfica e Auditoria (`ISO/IEC 27001 — A.8.15` & `ISO 9001 — 7.1.5.2`):** selo determinístico **SHA-256** + **QR Code vetorial** impressos no certificado, conferência automática da validade de calibração da MMC (`RN-06`) e trilha de auditoria encadeada por hash (`auditoria_iso27001.log`).

## Estrutura
```text
03_banco.sql          esquema SQLite            04_classes.py   domínio, DAOs, conexão, log
07_gerador_certificado.py  ingestão + emissão   05_main.py      demonstração da AV03
06_mvp_parte1.md / 08_mvp_final_manual.md        documentação técnica e manual
exemplos/  resultados_testes/  docs/             planilhas de exemplo, certificados emitidos, AV01 e AV02
```
Os dados de teste são exemplos no leiaute do Report do Calypso: valores reais da AV01 em `62P_DIÂMETRO 2` e `PLANICIDADE_REF`; os demais são simulados.
