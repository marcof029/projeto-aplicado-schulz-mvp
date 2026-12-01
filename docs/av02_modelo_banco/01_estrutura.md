# Projeto Aplicado I - Schulz S.A.
## Entrega 02: Modelagem e Implementação de Banco de Dados (versão revisada)

**Empresa Parceira:** Schulz S.A. - Laboratório de Metrologia
**Tema 02:** Modelagem de Banco de Dados Relacional (SQLite)
**Professor:** Prof. MSc. Hugo Menezes Barra

### Contexto da Entrega 02

Na Entrega 01, o grupo mapeou os problemas do processo manual de emissão de certificados de calibração da Schulz S.A., que depende de planilhas Excel e de arquivos exportados pela MMC Carl Zeiss (padrão 500.011), em um volume de 600 a 700 certificados por mês. Essa leitura estática de arquivos causa perda de histórico, inconsistência de dados e falta de segurança. Nesta entrega, o grupo estrutura um banco de dados relacional em **SQLite** que substitui as planilhas, armazenando de forma organizada as informações de técnicos, equipamentos e medições.

### 1. Organização dos Dados

O banco foi dividido em três entidades principais, conforme o modelo conceitual simplificado proposto para esta etapa:

**Entidade 1: Técnico / Solicitante (tabela `tecnico`)**
Cadastra uma única vez cada técnico executor das medições (ex.: Jose Alcides Rosa Junior, setor Metrologia). O setor solicitante da calibração (ex.: Usinagem I) é registrado em cada medição, no atributo `setor_solicitante`, porque o solicitante é um dado do evento de calibração e não da pessoa que a executa: o mesmo equipamento pode ser solicitado por setores diferentes ao longo do tempo.

**Entidade 2: Equipamento (tabela `equipamento`)**
Registra os instrumentos calibrados pelo laboratório (ex.: TAG 703.1208, Dispositivo de controle). Guarda a TAG única, a denominação, o fabricante e o modelo, que aceitam valor nulo quando a planilha informa "Não consta". A MMC usada como padrão (ex.: 500.011, Carl Zeiss) não é o equipamento calibrado e, por isso, não fica nesta tabela: seu código é gravado em `medicao.codigo_mmc`.

**Entidade 3: Medição (tabela `medicao`)**
Registra o evento de calibração de um parâmetro de um equipamento. Recebe os dados do relatório da MMC (Characteristic, Nominal, Upper Tol, Lower Tol e Actual das duas rodadas de medição) e deriva o valor obtido (média das duas rodadas), o erro e o status APROVADO ou REPROVADO, associando cada registro ao equipamento e ao técnico responsáveis.

**Relacionamentos:** um técnico realiza várias medições (1:N) e um equipamento possui várias medições ao longo do tempo (1:N). A tabela `medicao` recebe as duas chaves estrangeiras.

```
tecnico (1) ----< medicao >---- (1) equipamento
```

### 2. Justificativa - Evitar Dados Duplicados

A separação em três entidades relacionadas por chave estrangeira (FK), em vez de uma única planilha que repete os mesmos dados a cada linha, resolve problemas já identificados na Entrega 01:

1. **Integridade referencial:** com `PRAGMA foreign_keys = ON`, o SQLite recusa a medição de um equipamento ou técnico inexistente. Isso bloqueia erros de digitação como as grafias divergentes de uma mesma MMC (ex.: "500.011", "500011" e "500008"), que na Entrega 01 foram classificadas como anomalia AQ-20.
2. **Histórico:** cada medição fica vinculada ao `id_equipamento` e ao `id_tecnico`, o que permite consultar todas as calibrações de um instrumento sem depender de arquivos soltos em diretório de rede.
3. **Produtividade:** nome do técnico e dados do equipamento são cadastrados uma única vez, eliminando a redigitação a cada certificado.
4. **Padronização de nomes:** a restrição `UNIQUE` em `tecnico.nome_tecnico` e em `equipamento.codigo_tag` impede cadastros repetidos. Variações como "José A. Rosa Jr" e "Jose Alcides Rosa Junior" são resolvidas na importação pela tabela de apelidos prevista na regra ETL-09 da Entrega 01, antes de a medição ser gravada.
5. **Ausência de redundância dentro da própria tabela:** o campo `codigo`, que repetia a TAG do equipamento em `medicao`, foi removido; a TAG é obtida pela junção (`JOIN`) com `equipamento`.

### 3. Decisões de Modelagem e Coerência com a Entrega 01

- **Duas rodadas de medição (RN-04):** `medida_1` e `medida_2` preservam o dado bruto de cada rodada e `valor_obtido` guarda a média.
- **Erro absoluto (RN-09):** `erro = |valor_obtido - valor_nominal|`. O Deviation do relatório da MMC não substitui o cálculo.
- **Status de conformidade:** APROVADO quando o valor obtido está entre `valor_nominal + tolerancia_min` e `valor_nominal + tolerancia_max`; caso contrário, REPROVADO.
- **Campos derivados protegidos:** restrições `CHECK` impedem gravar `valor_obtido`, `erro` ou `status_resultado` incoerentes com os dados de origem.
- **Valores nulos:** "Não consta" e "Não se aplica" são gravados como `NULL` (regra ETL-11).
- **Código da MMC:** gravado sem ponto (ex.: `500011`), conforme a regra ETL-10.

### 4. Conclusão

O modelo relacional proposto organiza os dados de calibração em três tabelas normalizadas, com integridade garantida pelo próprio banco. As correções desta versão eliminaram a redundância do campo `codigo`, corrigiram os dados de exemplo do equipamento, incluíram o solicitante e as duas rodadas de medição da Entrega 01 e tornaram obrigatório o status do resultado. O esquema serve de base para a implementação das classes de domínio e da camada de persistência da Entrega 03.
