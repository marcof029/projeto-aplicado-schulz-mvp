# 02_dicionario.md - Dicionário de Dados (versão revisada)

Tipos utilizados: INTEGER (inteiro), TEXT (texto) e REAL (número real).

### Tabela: tecnico

| Campo | Tipo | Restrição | Descrição |
|---|---|---|---|
| id_tecnico | INTEGER | PK AUTOINCREMENT | ID único do técnico |
| nome_tecnico | TEXT | NOT NULL, UNIQUE | Nome completo. Ex.: Jose Alcides Rosa Junior |
| setor | TEXT | NOT NULL | Setor do técnico. Ex.: Metrologia |

### Tabela: equipamento

| Campo | Tipo | Restrição | Descrição |
|---|---|---|---|
| id_equipamento | INTEGER | PK AUTOINCREMENT | ID único do equipamento |
| codigo_tag | TEXT | NOT NULL, UNIQUE | TAG do instrumento. Ex.: 703.1208 |
| nome_equipamento | TEXT | NOT NULL | Denominação. Ex.: Dispositivo de controle |
| fabricante | TEXT | NULL permitido | Fabricante do instrumento; nulo quando "Não consta" |
| modelo | TEXT | NULL permitido | Modelo do instrumento; nulo quando "Não consta" |

### Tabela: medicao

| Campo | Tipo | Restrição | Descrição |
|---|---|---|---|
| id_medicao | INTEGER | PK AUTOINCREMENT | ID único da medição |
| id_equipamento | INTEGER | NOT NULL, FK | Vínculo com `equipamento` |
| id_tecnico | INTEGER | NOT NULL, FK | Vínculo com `tecnico` |
| setor_solicitante | TEXT | NOT NULL | Setor que solicitou a calibração. Ex.: Usinagem I |
| codigo_mmc | TEXT | NOT NULL | MMC padrão usada, sem ponto. Ex.: 500011 |
| parametro_medido | TEXT | NOT NULL | Característica medida (Characteristic). Ex.: 62P_DIAMETRO_2 |
| valor_nominal | REAL | NOT NULL | Valor nominal (Nominal). Ex.: 6.075 |
| tolerancia_min | REAL | NOT NULL | Tol - (Lower Tol), desvio menor ou igual a zero (CHECK). Ex.: -0.01 |
| tolerancia_max | REAL | NOT NULL | Tol + (Upper Tol), desvio maior ou igual a zero (CHECK). Ex.: 0.01 |
| medida_1 | REAL | NOT NULL | Valor medido na rodada 1 (Actual) |
| medida_2 | REAL | NOT NULL | Valor medido na rodada 2 (Actual) |
| valor_obtido | REAL | NOT NULL, CHECK | Média de `medida_1` e `medida_2`. Ex.: 6.0780814 |
| erro | REAL | NOT NULL, CHECK | Calculado pelo sistema: \|valor_obtido − valor_nominal\|. Não é o Deviation bruto da MMC |
| status_resultado | TEXT | NOT NULL, CHECK | APROVADO ou REPROVADO, conforme a tolerância |
| data_medicao | TEXT | NOT NULL, DEFAULT CURRENT_TIMESTAMP | Data e hora da medição |

Restrições de tabela em `medicao`: `tolerancia_min <= 0 <= tolerancia_max`; `valor_obtido` igual à média das duas medidas; `erro` igual ao módulo da diferença entre obtido e nominal; `status_resultado` coerente com os limites de tolerância (margem de 1e-7 contra erro de ponto flutuante); chaves estrangeiras com `ON DELETE RESTRICT` e `ON UPDATE RESTRICT`.

**Total de campos mapeados:** 23 (3 em `tecnico` + 5 em `equipamento` + 15 em `medicao`), acima do mínimo de 12 exigido pelo roteiro.
