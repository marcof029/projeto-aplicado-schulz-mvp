# Projeto Aplicado I - Schulz S.A. - Sistema de Calibração
## Entrega 04 (AV04) - MVP Final: Ingestão de Planilhas, Emissão de Certificados e Executável

**Instituição:** UniSENAI EAD
**Curso:** Superior de Tecnologia em Análise e Desenvolvimento de Sistemas
**Professores:** Prof. MSc. Hugo Menezes Barra e Prof. Rodrigo Losina
**Disciplina:** Projeto Aplicado I
**Alunos:** Anderson Santos da Silva, Arilene de Fátima de Amorim Pacheco, Izaías Lopes Rocha de Sousa, Marco André Flexa Ramos e Josenaldo Santos
**Linguagem:** Python 3 (testado com Python 3.13; recomenda-se 3.10 ou superior). Versão local conferida com `python --version`.

### 1. Objetivo e Escopo

Esta entrega conclui o ciclo de desenvolvimento do MVP. Integra o banco SQLite (Entrega 02) e as classes de domínio e persistência (Entrega 03) com três novos recursos: (1) ingestão automática do relatório do Calypso com as regras de higienização da Entrega 01; (2) emissão do resultado de calibração (APROVADO ou REPROVADO) em PDF e TXT a partir de consulta relacional (`JOIN`); e (3) empacotamento em executável para Windows, de modo que o técnico não precise de terminal nem de IDE.

**Dentro do escopo:** importação de `.xlsx` no leiaute do Report do Calypso; saneamento (ETL); gravação atômica no SQLite; conferência de MMC; proteção contra importação duplicada; certificado em PDF com parecer; interface simples e modo terminal; build do executável.
**Fora do escopo desta versão:** cálculo da incerteza expandida (U e k), numeração oficial e assinatura do certificado, controle de usuários e perfis, e cadastro completo de MMCs com validade (dependem de definições da Schulz).

**Dados de teste.** A planilha do Calypso real da Schulz não faz parte do repositório. Os testes usam planilhas de exemplo geradas pelo próprio sistema (`--gerar-exemplo`: aprovado, reprovado e inconsistente) no mesmo leiaute do Report, com valores reais da Entrega 01 em `62P_DIÂMETRO 2` e `PLANICIDADE_REF` e valores simulados nos demais (identificados como `SIMULADO` ou usados apenas para exercitar os casos de teste).

### 2. Arquitetura Final Integrada

```mermaid
flowchart TD
    A["Planilha do Calypso<br/>(.xlsx, aba Report)"] --> B["Leitura e saneamento<br/>ETL-01 a 15"]
    B -->|"dados inválidos ou<br/>rodadas incoerentes"| X["Importação rejeitada<br/>(nada é gravado)"]
    B --> C["Importação atômica<br/>TecnicoDAO, EquipamentoDAO,<br/>MedicaoDAO"]
    C --> D[("SQLite<br/>tecnico, equipamento, medicao")]
    D --> E["Consulta JOIN<br/>faixa, desvio, erro, status"]
    E --> F["Certificado em PDF<br/>e resultado em TXT"]
    F --> G["Parecer final:<br/>APROVADO ou REPROVADO"]
    U["Técnico: interface ou terminal"] --> A
```

Imagem equivalente: `diagrama_fluxo.png`.

| Camada | Arquivo | Responsabilidade |
|---|---|---|
| Banco | `03_banco.sql` | Esquema SQLite (3 tabelas) com restrições `CHECK`, `UNIQUE` e chaves estrangeiras |
| Domínio e persistência | `04_classes.py` | `Tecnico`, `Equipamento`, `Medicao` (imutável), `ConexaoSQLite`, DAOs, log de atualizações e exceções (Entrega 03) |
| Ingestão, emissão e interface | `07_gerador_certificado.py` | Leitura do Calypso, ETL, importação atômica, consulta `JOIN`, PDF/TXT, interface e terminal |
| Testes | `07_testes.py` (33 testes) e `09_testes_gerador.py` (21 testes) | Domínio e persistência; ingestão, emissão e fluxo completo |
| Build | `build_exe.bat`, `build_exe.sh`, `requirements.txt` | Geração do executável |

O módulo novo reutiliza as classes da Entrega 03 sem alterá-las: a camada de ingestão é um cliente do domínio, e toda gravação passa pelos DAOs e pelas validações já existentes.

### 3. Módulo de Ingestão e Saneamento (ETL)

A planilha é lida por rótulo e não por posição fixa de célula (ETL-02): o sistema procura "Measurement Plan", "Date", "Time", "Metrologista", "MMC" e "Fornecedor" e lê o valor da célula abaixo. As características são lidas a partir do cabeçalho `Characteristic`, e as duas rodadas de medição são separadas pela linha em branco.

| Regra (Entrega 01) | Implementação |
|---|---|
| ETL-01 Descartar linhas vazias | Linhas sem nome de característica encerram o bloco ou são ignoradas |
| ETL-02 Localizar blocos por rótulo | `_localizar_rotulo`, `_ler_blocos` |
| ETL-03 e 04 Converter datas | `converter_data_hora`: serial do Excel, `datetime`, texto; `00/00/0000` vira nulo; saída `AAAA-MM-DD HH:MM:SS` |
| ETL-05 Separar rodadas | Bloco 1 = Medida 1 e bloco 2 = Medida 2; nomes e ordem devem coincidir, senão a importação é rejeitada |
| ETL-07 Normalizar nome | `62P_DIÂMETRO 1` vira `62P_DIAMETRO_1` (`chave_texto`) |
| ETL-08 Código do instrumento | Texto antes do `_` do plano (`703.1208_TESTE` vira `703.1208`) |
| ETL-09 Apelidos de técnicos | Tabela `APELIDOS_TECNICOS` (`José A. Rosa Jr` vira `José Alcides Rosa Junior`) |
| ETL-10 Código da MMC | `500.011` ou `500011` vira `500011` |
| ETL-11 e 12 Placeholders e erros de fórmula | `---`, `Não consta`, `#VALUE!`, `#DIV/0!` viram nulo; nulo em campo obrigatório rejeita a importação com mensagem |
| ETL-13 Recalcular e conferir | O desvio do Calypso é comparado com o recalculado (tolerância 1e-6, pois o relatório traz 7 casas); divergência gera aviso e prevalece o cálculo do sistema |
| ETL-14 Conferência da MMC | Se a MMC informada diferir da do arquivo, exige-se confirmação explícita |
| ETL-15 Limpar texto | Reaproveita `_limpar_texto` (Unicode NFC, espaços) |
| ETL-16 Três casas decimais | Exibição com 3 casas; o banco guarda o valor integral |

**Gravação segura.** A importação roda em uma única transação (`ConexaoSQLite.transacao()`): se qualquer característica for inválida, nada é gravado, nem técnico, nem equipamento. A reimportação da mesma planilha é rejeitada (mesmo equipamento, parâmetro e data/hora), o que evita duplicidade. Técnico e equipamento ausentes são cadastrados automaticamente, e o equipamento novo recebe o nome padrão "Dispositivo de controle" com aviso.

### 4. Motor de Emissão de Certificados

A consulta de emissão une `medicao`, `equipamento` e `tecnico` por `JOIN` e calcula faixa, desvio e erro na própria consulta. As regras de aprovação são as da Entrega 03: valor obtido é a média das duas rodadas; erro é o módulo da diferença para o nominal (RN-09); o parâmetro é APROVADO quando o valor obtido está dentro de `[nominal + tolerância inferior ; nominal + tolerância superior]`, com limites inclusivos e margem de 1e-7; o parecer do instrumento é APROVADO somente se todos os parâmetros forem aprovados. A comparação por faixa é a que funciona também para tolerâncias assimétricas, como a de `PLANICIDADE_REF` (0 e +0,05).

O sistema emite dois arquivos por importação: `certificado_<TAG>-<AAAAMMDD>-<id>.pdf` (documento formal) e `.txt` (resultado em texto). O PDF traz identificação do equipamento, técnico, setor solicitante, MMC, data da medição, tabela de resultados com status em cor e texto, parecer final em destaque e nota com o critério de aprovação.

![Exemplo de certificado emitido (caso REPROVADO)](ilustra_certificado.png)

### 5. Distribuição Executável: Lançador .BAT e Build do .EXE

**Opção A: lançador `.bat` (conforme o Guia do Executável dos professores).** O arquivo `Schulz_Calibracao.bat` é um lançador nativo do Windows: com duplo clique ele entra na pasta do projeto (`cd /d "%~dp0"`, caminho dinâmico, portátil), usa o Python do ambiente virtual `venv` (ou o Python global, se não houver `venv`), executa o `07_gerador_certificado.py`, ativa UTF-8 (`chcp 65001`) e mantém a janela aberta (`pause`) para leitura das mensagens. Arquivos:

| Arquivo | Função |
|---|---|
| `instalar_ambiente.bat` | Executar uma vez: cria o `venv` e instala `openpyxl` e `reportlab` |
| `Schulz_Calibracao.bat` | Uso diário: duplo clique abre a interface; com argumentos usa o terminal |
| `Schulz_Demo.bat` | Gera as planilhas de exemplo, importa as três e grava a saída em `evidencia_execucao.txt` |

Passos: (1) instale o Python 3.10 ou superior marcando "Add python.exe to PATH"; (2) dê dois cliques em `instalar_ambiente.bat`; (3) dê dois cliques em `Schulz_Calibracao.bat`. Para criar atalho na Área de Trabalho, use botão direito no `.bat` e "Enviar para > Área de trabalho (criar atalho)"; não mova o `.bat` original, pois ele usa caminho dinâmico.

**Opção B: executável `.exe` único (PyInstaller).** Indicado para quem não tem Python instalado.


**Requisitos da Opção B:** Windows 10 ou 11 e Python 3.10+ instalado com a opção "Add python.exe to PATH". O executável é gerado no Windows, porque o PyInstaller não faz compilação cruzada.

1. Baixe ou clone o repositório e abra a pasta do projeto.
2. Dê dois cliques em `build_exe.bat` (ou rode `build_exe.bat` no Prompt de Comando dentro da pasta).
3. O script instala as dependências (`requirements.txt`: `openpyxl` e `reportlab`) e o PyInstaller, e executa:
   ```text
   python -m PyInstaller --noconfirm --clean --onefile --name Schulz_Calibracao ^
     --paths . --hidden-import 04_classes --add-data "03_banco.sql;." 07_gerador_certificado.py
   ```
4. O resultado é `dist\Schulz_Calibracao.exe` e a pasta `dist\exemplos` com as planilhas de exemplo.

Notas técnicas: `--onefile` gera um único `.exe` com as dependências embutidas; `--hidden-import 04_classes` é necessário porque o módulo é importado dinamicamente (nome iniciado por dígito); `--add-data` embute o `03_banco.sql`, usado para criar o banco na primeira execução. O banco `schulz_calibracao.db` e a pasta `certificados` são criados ao lado do executável.

**Evidência de build.** O mesmo comando de empacotamento foi executado e validado em ambiente Linux (`build_exe.sh`, binário nativo `Schulz_Calibracao`): o binário abriu sozinho, criou o banco a partir do script embutido, importou a planilha de exemplo e emitiu PDF e TXT, sem Python nem dependências instaladas na execução. O `Schulz_Calibracao.exe` deve ser gerado e testado no Windows com o `build_exe.bat`; o lançador `.bat` pode ser testado no Windows com `Schulz_Demo.bat`, que grava `evidencia_execucao.txt` (inclui `python --version`), anexado à pasta de evidências.

### 6. Manual do Usuário (Técnico de Metrologia)

**Antes de usar:** com o `.exe`, nada precisa ser instalado (com o lançador `.bat`, execute antes `instalar_ambiente.bat`, uma única vez). Copie `Schulz_Calibracao.exe` ou a pasta do projeto para uma pasta de sua escolha (por exemplo, `C:\Schulz\Calibracao`); o banco e os certificados serão criados nessa mesma pasta.

**Emitindo um certificado (interface):**
1. Dê dois cliques em `Schulz_Calibracao.exe` (ou em `Schulz_Calibracao.bat`). A janela "Emissão de Certificados de Calibração" é aberta.
2. Em "Planilha do Calypso", clique em **Selecionar...** e escolha o `.xlsx` exportado (aba Report).
3. Informe o **setor solicitante** (obrigatório).
4. Se desejar conferir a MMC, digite o código utilizado (opcional). Se for diferente do arquivo, o sistema pergunta se deseja prosseguir.
5. Clique em **Importar e emitir certificado**. A área de texto mostra cada parâmetro com faixa, valor obtido, desvio e status, o **parecer final** e o caminho do PDF.
6. Abra o PDF na pasta `certificados`.

**Emitindo pelo terminal (alternativa):**
```text
Schulz_Calibracao.exe planilha.xlsx --setor "Usinagem I" [--mmc 500011]
```

**Mensagens que o técnico pode ver:**

| Mensagem | Significado | O que fazer |
|---|---|---|
| Medição já importada (...) | A planilha já foi importada | Nada; o certificado anterior continua válido na pasta `certificados` |
| A MMC do arquivo (...) difere da informada (...) | Conferência de MMC falhou | Confirmar a MMC correta; se o arquivo estiver certo, confirmar a divergência |
| Característica '...': campo(s) ausente(s) ou inválido(s) | Planilha com célula vazia ou com erro de fórmula | Corrigir a planilha de origem e importar de novo |
| As duas rodadas não têm as mesmas características na mesma ordem | Medição incompleta | Refazer a exportação do Calypso |
| Cabeçalho 'Characteristic' não encontrado | O arquivo não é um relatório do Calypso | Selecionar o arquivo correto |
| Informe o setor solicitante | Campo obrigatório vazio | Preencher o setor |

Os avisos exibidos ao fim da emissão (por exemplo, equipamento criado com nome padrão ou técnico fora da tabela de apelidos) não impedem a emissão, mas devem ser revisados.

### 7. Plano de Testes Realizados

**Casos de teste funcionais** (execução real do sistema):

| Caso | Entrada | Resultado esperado | Resultado obtido |
|---|---|---|---|
| CT-01 Aprovado | `exemplo_Registro_MMC_aprovado.xlsx`, MMC 500011 | 4 parâmetros APROVADO; parecer APROVADO; PDF e TXT emitidos | Conforme |
| CT-02 Reimportação | Mesmo arquivo de CT-01 | Rejeitada por duplicidade; nada gravado a mais | Conforme |
| CT-03 MMC divergente | Reprovado, `--mmc 500008` | Recusado até confirmação explícita | Conforme |
| CT-04 Reprovado | Reprovado, `--confirmar-mmc` | `62P_DIAMETRO_3_SIMULADO` REPROVADO (6,095 fora de [6,065 ; 6,085]); parecer REPROVADO | Conforme |
| CT-06 Dados inconsistentes | `exemplo_Registro_MMC_inconsistente.xlsx` (nome abreviado, MMC `500.011`, vírgulas, `---`, `#VALUE!`, data `00/00/0000`) | Dados saneados e gravados; parecer APROVADO; aviso sobre a data | Conforme |
| CT-05 Tolerância assimétrica | `PLANICIDADE_REF` (0 e +0,05) | Faixa [0,000 ; 0,050]; aprovado com valor 0,002 | Conforme |

```saida
$ python 07_gerador_certificado.py exemplos/exemplo_Registro_MMC_aprovado.xlsx --setor "Usinagem I" --mmc 500011
Arquivo: exemplo_Registro_MMC_aprovado.xlsx | Equipamento: 703.1208 | Técnico: José Alcides Rosa Junior | MMC: 500011 | Setor: Usinagem I

  62P_DIAMETRO_1                 [6.065 ; 6.085]  obtido 6.079  desvio +0.004  -> APROVADO
  62P_DIAMETRO_2                 [6.065 ; 6.085]  obtido 6.078  desvio +0.003  -> APROVADO
  PLANICIDADE_REF                [0.000 ; 0.050]  obtido 0.002  desvio +0.002  -> APROVADO
  62P_POSICAO_1_SIMULADO         [-0.050 ; 0.050]  obtido 0.013  desvio +0.013  -> APROVADO

PARECER FINAL: APROVADO
PDF: certificado_703.1208-20260813-0001.pdf
TXT: certificado_703.1208-20260813-0001.txt

Avisos:
  - Equipamento 703.1208 não estava cadastrado: criado com nome padrão.

$ (mesmo arquivo de novo -> rejeitado por duplicidade)
ERRO: Medição já importada (62P_DIAMETRO_1 em 2026-08-13 16:16:26); importação rejeitada para evitar duplicidade.

$ ... exemplo_Registro_MMC_reprovado.xlsx --mmc 500008 (MMC divergente)
ERRO: A MMC do arquivo (500011) difere da informada (500008). Confirme explicitamente para prosseguir.

$ ... exemplo_Registro_MMC_reprovado.xlsx --setor "Usinagem I" --mmc 500008 --confirmar-mmc
Arquivo: exemplo_Registro_MMC_reprovado.xlsx | Equipamento: 703.1208 | Técnico: José Alcides Rosa Junior | MMC: 500011 | Setor: Usinagem I

  62P_DIAMETRO_1                 [6.065 ; 6.085]  obtido 6.079  desvio +0.004  -> APROVADO
  62P_DIAMETRO_2                 [6.065 ; 6.085]  obtido 6.078  desvio +0.003  -> APROVADO
  PLANICIDADE_REF                [0.000 ; 0.050]  obtido 0.002  desvio +0.002  -> APROVADO
  62P_POSICAO_1_SIMULADO         [-0.050 ; 0.050]  obtido 0.013  desvio +0.013  -> APROVADO
  62P_DIAMETRO_3_SIMULADO        [6.065 ; 6.085]  obtido 6.095  desvio +0.020  -> REPROVADO

PARECER FINAL: REPROVADO
PDF: certificado_703.1208-20260813-0005.pdf
TXT: certificado_703.1208-20260813-0005.txt

Avisos:
  - MMC do arquivo (500011) difere da informada (500008); divergência confirmada.
```

**Testes automatizados.** `09_testes_gerador.py` (21 testes) cobre conversões de data e texto, placeholders e erros de fórmula, leitura e normalização do cabeçalho, rodadas incoerentes, campo obrigatório ausente, planilha inválida, divergência de desvio, fluxo completo aprovado e reprovado, faixa assimétrica, duplicidade, atomicidade (falha na última característica não grava nada), conferência de MMC, setor obrigatório e códigos de saída do terminal. `07_testes.py` (33 testes, Entrega 03) segue passando, o que confirma que a integração não alterou o domínio.

```saida
test_cli_codigos_de_saida (09_testes_gerador.TestCLI.test_cli_codigos_de_saida) ... Arquivo: ok.xlsx | Equipamento: 703.1208 | Técnico: José Alcides Rosa Junior | MMC: 500011 | Setor: Usinagem I

  62P_DIAMETRO_1                 [6.065 ; 6.085]  obtido 6.079  desvio +0.004  -> APROVADO
  62P_DIAMETRO_2                 [6.065 ; 6.085]  obtido 6.078  desvio +0.003  -> APROVADO
  PLANICIDADE_REF                [0.000 ; 0.050]  obtido 0.002  desvio +0.002  -> APROVADO
  62P_POSICAO_1_SIMULADO         [-0.050 ; 0.050]  obtido 0.013  desvio +0.013  -> APROVADO

PARECER FINAL: APROVADO
PDF: /tmp/tmpyf3yeqgj/o/certificado_703.1208-20260813-0001.pdf
TXT: /tmp/tmpyf3yeqgj/o/certificado_703.1208-20260813-0001.txt

Avisos:
  - Equipamento 703.1208 não estava cadastrado: criado com nome padrão.
ERRO: Medição já importada (62P_DIAMETRO_1 em 2026-08-13 16:16:26); importação rejeitada para evitar duplicidade.
ERRO: informe o setor solicitante com --setor "Nome do setor".
  1 | 703.1208 | José Alcides Rosa Junior | MMC 500011 | 62P_DIAMETRO_1               | obtido 6.0786795 | APROVADO | 2026-08-13 16:16:26
  2 | 703.1208 | José Alcides Rosa Junior | MMC 500011 | 62P_DIAMETRO_2               | obtido 6.0780814 | APROVADO | 2026-08-13 16:16:26
  3 | 703.1208 | José Alcides Rosa Junior | MMC 500011 | PLANICIDADE_REF              | obtido 0.0022170 | APROVADO | 2026-08-13 16:16:26
  4 | 703.1208 | José Alcides Rosa Junior | MMC 500011 | 62P_POSICAO_1_SIMULADO       | obtido 0.0130000 | APROVADO | 2026-08-13 16:16:26
4 medição(ões) no banco.
ok
test_aprovado_gera_pdf_txt_e_grava (09_testes_gerador.TestFluxoCompleto.test_aprovado_gera_pdf_txt_e_grava) ... ok
test_atomicidade_falha_no_meio_nao_grava_nada (09_testes_gerador.TestFluxoCompleto.test_atomicidade_falha_no_meio_nao_grava_nada) ... ok
test_duas_planilhas_no_mesmo_banco (09_testes_gerador.TestFluxoCompleto.test_duas_planilhas_no_mesmo_banco) ... ok
test_mmc_divergente_exige_confirmacao (09_testes_gerador.TestFluxoCompleto.test_mmc_divergente_exige_confirmacao) ... ok
test_mmc_igual_com_ponto_nao_diverge (09_testes_gerador.TestFluxoCompleto.test_mmc_igual_com_ponto_nao_diverge) ... ok
test_planicidade_usa_faixa_assimetrica (09_testes_gerador.TestFluxoCompleto.test_planicidade_usa_faixa_assimetrica) ... ok
test_reimportar_mesmo_arquivo_e_rejeitado_e_nada_e_gravado_a_mais (09_testes_gerador.TestFluxoCompleto.test_reimportar_mesmo_arquivo_e_rejeitado_e_nada_e_gravado_a_mais) ... ok
test_reprovado_quando_um_parametro_falha (09_testes_gerador.TestFluxoCompleto.test_reprovado_quando_um_parametro_falha) ... ok
test_setor_obrigatorio (09_testes_gerador.TestFluxoCompleto.test_setor_obrigatorio) ... ok
test_arquivo_inexistente_e_formato (09_testes_gerador.TestLeitura.test_arquivo_inexistente_e_formato) ... ok
test_cabecalho_e_normalizacoes (09_testes_gerador.TestLeitura.test_cabecalho_e_normalizacoes) ... ok
test_campo_obrigatorio_ausente (09_testes_gerador.TestLeitura.test_campo_obrigatorio_ausente) ... ok
test_divergencia_de_deviation_gera_aviso (09_testes_gerador.TestLeitura.test_divergencia_de_deviation_gera_aviso) ... ok
test_planilha_que_nao_e_calypso (09_testes_gerador.TestLeitura.test_planilha_que_nao_e_calypso) ... ok
test_rodadas_diferentes_sao_rejeitadas (09_testes_gerador.TestLeitura.test_rodadas_diferentes_sao_rejeitadas) ... ok
test_saneamento_de_dados_sujos (09_testes_gerador.TestPlanilhaInconsistente.test_saneamento_de_dados_sujos) ... ok
test_chave_texto (09_testes_gerador.TestUtilitarios.test_chave_texto) ... ok
test_data_formatos_e_invalidas (09_testes_gerador.TestUtilitarios.test_data_formatos_e_invalidas) ... ok
test_data_serial_excel (09_testes_gerador.TestUtilitarios.test_data_serial_excel) ... ok
test_placeholders_e_erros_de_formula (09_testes_gerador.TestUtilitarios.test_placeholders_e_erros_de_formula) ... ok

----------------------------------------------------------------------
Ran 21 tests in 0.305s

OK
```

### 8. Limitações Conhecidas

- O leiaute esperado é o do Report do Calypso descrito na Entrega 01; a importação deve ser validada com uma planilha real da Schulz, e o mapeamento de rótulos (`_localizar_rotulo`) é o ponto de ajuste caso o arquivo real traga variações.
- Sem incerteza expandida, numeração oficial e assinatura do certificado; o PDF informa essa limitação e que a decisão final de conformidade cabe ao signatário.
- Equipamentos novos recebem nome genérico; o cadastro completo (descrição, fabricante) fica para evolução.
- A validade da MMC e do padrão não é verificada porque o esquema atual não tem tabela de MMC.
- A interface gráfica usa `tkinter` e foi escrita para o Windows; os testes automatizados cobrem a lógica e o terminal, e a janela deve ser validada manualmente no computador da Schulz.

### 9. Conclusão do Entregável

O MVP agora cobre o fluxo ponta a ponta: o técnico seleciona a planilha do Calypso, o sistema higieniza os dados com as regras da Entrega 01, grava no SQLite de forma atômica, consulta os ensaios por `JOIN` e emite o certificado com o parecer APROVADO ou REPROVADO, sem terminal nem IDE quando empacotado. A integração reaproveitou o domínio da Entrega 03 sem alterá-lo, e a fidelidade metrológica (média, erro em módulo, faixa de tolerância e parecer do instrumento) é verificada por 54 testes automatizados. Os próximos passos são validar com planilhas reais, incluir incerteza e numeração do certificado, e cadastrar MMCs e padrões com validade.
