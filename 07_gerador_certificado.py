"""
07_gerador_certificado.py - Projeto Aplicado I - Schulz S.A. - Entrega 04 (MVP final)

Módulo integrado de ingestão (ETL) e gerador de certificados:
  1. lê o relatório do Calypso (.xlsx, aba Report) e aplica as regras de higienização da Entrega 01
     (ETL-01, 02, 03, 05, 07, 08, 09, 10, 11, 12, 13, 14, 15);
  2. grava técnico, equipamento e medições no SQLite usando as classes da Entrega 03 (04_classes.py),
     de forma atômica (tudo ou nada);
  3. consulta os ensaios por JOIN e emite o resultado de calibração (APROVADO/REPROVADO) em PDF e TXT.

Uso (terminal):
    python 07_gerador_certificado.py RELATORIO.xlsx --setor "Usinagem I" [--mmc 500011] [--saida pasta]
    python 07_gerador_certificado.py --gerar-exemplo          (cria planilhas de exemplo)
    python 07_gerador_certificado.py                          (abre a interface gráfica, se disponível)
"""
from __future__ import annotations

import argparse
import importlib
import re
import sqlite3  # noqa: F401  (declarado para o empacotador incluir o módulo)
import sys
import unicodedata
import warnings
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Optional

warnings.filterwarnings("ignore", module="openpyxl")  # avisos internos de validação de dados do Excel
try:
    import openpyxl
except ImportError:  # mensagem clara em vez de traceback para o usuário final
    sys.exit("Dependência ausente: instale com  pip install openpyxl reportlab")

cl = importlib.import_module("04_classes")

ErroValidacao = cl.ErroValidacao
ErroSistema = cl.ErroSistema

# Tolerância para comparar o Deviation do Calypso com o valor recalculado (7 casas decimais no relatório).
TOLERANCIA_DEVIATION = 1e-6
SETOR_TECNICO_PADRAO = "Metrologia"
NOME_EQUIPAMENTO_PADRAO = "Dispositivo de controle"
PLACEHOLDERS = {"", "-", "--", "---", "-----", "nao consta", "nao se aplica", "n/a", "na"}

# ETL-09: apelidos do Report -> nome completo cadastrado (chave = texto sem acento, minúsculo, sem pontuação)
APELIDOS_TECNICOS = {
    "jose a rosa jr": "José Alcides Rosa Junior",
    "jose alcides rosa junior": "José Alcides Rosa Junior",
    "cleocir": "Cleocir de Souza",
    "cleocir de souza": "Cleocir de Souza",
}


# ----------------------------------------------------------------------------------------
# Utilitários
# ----------------------------------------------------------------------------------------
def pasta_base() -> Path:
    """Pasta onde ficam banco e saídas: ao lado do executável (build) ou do script."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def caminho_recurso(nome: str) -> Path:
    """Localiza um arquivo empacotado (03_banco.sql) tanto no código-fonte quanto no executável."""
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", pasta_base())) / nome
    return Path(__file__).resolve().parent / nome


def _sem_acento(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn")


def chave_texto(texto: str) -> str:
    """ETL-07: maiúsculas, sem acento, espaços -> '_' (62P_DIÂMETRO 1 -> 62P_DIAMETRO_1)."""
    return re.sub(r"\s+", "_", _sem_acento(cl._limpar_texto(texto)).strip().upper())


def _chave_nome(texto: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", _sem_acento(cl._limpar_texto(texto)).lower())).strip()


def _eh_placeholder(valor: object) -> bool:
    if valor is None:
        return True
    texto = _sem_acento(cl._limpar_texto(valor)).lower()
    return texto in PLACEHOLDERS or texto.startswith("#")  # '#VALUE!', '#NAME?'... (ETL-12)


def _numero_opcional(valor: object, campo: str) -> Optional[float]:
    """ETL-11/12: placeholders e erros de fórmula viram None; o restante é convertido para número."""
    if _eh_placeholder(valor):
        return None
    return cl._numero(valor, campo)


def converter_data_hora(data: object, hora: object) -> Optional[str]:
    """ETL-03/04: aceita serial do Excel, datetime, date ou texto; devolve 'AAAA-MM-DD HH:MM:SS' ou None."""
    d: Optional[date] = None
    if isinstance(data, datetime):
        d = data.date()
        if hora is None and (data.hour or data.minute or data.second):
            hora = data.time()
    elif isinstance(data, date):
        d = data
    elif isinstance(data, (int, float)) and not isinstance(data, bool) and data > 0:
        d = (datetime(1899, 12, 30) + timedelta(days=float(data))).date()
    elif isinstance(data, str) and not _eh_placeholder(data):
        texto = cl._limpar_texto(data)[:19]
        for formato in ("%d/%m/%Y", "%Y-%m-%d", "%Y-%m-%d %H:%M:%S", "%d/%m/%Y %H:%M:%S"):
            try:
                momento = datetime.strptime(texto, formato)
                d = momento.date()
                if hora is None and "H" in formato:
                    hora = momento.time()
                break
            except ValueError:
                continue
    if d is None or d.year < 1990:  # "00/00/0000" e afins
        return None
    t = time(0, 0, 0)
    if isinstance(hora, datetime):
        t = hora.time()
    elif isinstance(hora, time):
        t = hora
    elif isinstance(hora, (int, float)) and not isinstance(hora, bool) and 0 <= hora < 1:
        segundos = round(hora * 86400)
        t = time(segundos // 3600, (segundos % 3600) // 60, segundos % 60)
    elif isinstance(hora, str):
        for formato in ("%H:%M:%S", "%H:%M"):
            try:
                t = datetime.strptime(cl._limpar_texto(hora)[:8], formato).time()
                break
            except ValueError:
                continue
    return datetime.combine(d, t.replace(microsecond=0)).strftime(cl.FORMATO_DATA)


# ----------------------------------------------------------------------------------------
# Leitura do relatório do Calypso (ETL)
# ----------------------------------------------------------------------------------------
@dataclass
class Caracteristica:
    nome_original: str
    chave: str
    nominal: float
    tol_max: float
    tol_min: float
    medida_1: float
    medida_2: float


@dataclass
class RelatorioCalypso:
    arquivo: str
    plano: str
    tag: str
    data_hora: Optional[str]
    tecnico: str
    mmc: str
    fornecedor: Optional[str]
    caracteristicas: list[Caracteristica]
    avisos: list[str] = field(default_factory=list)


def _localizar_rotulo(planilha, rotulo: str):
    """ETL-02: acha o rótulo em qualquer célula e devolve o valor da célula abaixo (ou à direita)."""
    alvo = rotulo.lower()
    for linha in planilha.iter_rows():
        for celula in linha:
            if isinstance(celula.value, str) and cl._limpar_texto(celula.value).lower() == alvo:
                abaixo = planilha.cell(row=celula.row + 1, column=celula.column).value
                if abaixo is not None and not (isinstance(abaixo, str) and not abaixo.strip()):
                    return abaixo
                return planilha.cell(row=celula.row, column=celula.column + 1).value
    return None


def _ler_blocos(planilha) -> list[list[tuple]]:
    """ETL-01/05: lê as linhas abaixo do cabeçalho 'Characteristic' e separa as rodadas por linha vazia."""
    cabecalho = None
    for linha in planilha.iter_rows():
        for celula in linha:
            if isinstance(celula.value, str) and cl._limpar_texto(celula.value).lower() == "characteristic":
                cabecalho = celula
                break
        if cabecalho:
            break
    if cabecalho is None:
        raise ErroValidacao("Cabeçalho 'Characteristic' não encontrado: o arquivo não parece ser um relatório do Calypso.")
    blocos: list[list[tuple]] = []
    atual: list[tuple] = []
    for r in range(cabecalho.row + 1, planilha.max_row + 1):
        valores = tuple(planilha.cell(row=r, column=cabecalho.column + i).value for i in range(6))
        if valores[0] is None or not cl._limpar_texto(valores[0]):
            if atual:
                blocos.append(atual)
                atual = []
            continue
        atual.append(valores)
    if atual:
        blocos.append(atual)
    return blocos


def ler_relatorio_calypso(caminho: str | Path) -> RelatorioCalypso:
    caminho = Path(caminho)
    if not caminho.is_file():
        raise ErroValidacao(f"Arquivo não encontrado: {caminho}")
    if caminho.suffix.lower() not in (".xlsx", ".xlsm"):
        raise ErroValidacao("Formato não suportado: use um arquivo .xlsx exportado do Calypso.")
    try:
        livro = openpyxl.load_workbook(caminho, data_only=True, read_only=False)
    except Exception as e:  # arquivo corrompido, aberto em outro programa, etc.
        raise ErroValidacao(f"Não foi possível abrir a planilha: {e}") from None
    planilha = livro["Report"] if "Report" in livro.sheetnames else livro.worksheets[0]
    avisos: list[str] = []

    plano = cl._texto_obrigatorio(_localizar_rotulo(planilha, "Measurement Plan"), "Measurement Plan")
    tag = cl._limpar_texto(plano.split("_")[0]).upper()  # ETL-08
    if not tag:
        raise ErroValidacao(f"Não foi possível extrair o código do instrumento do plano {plano!r}.")
    data_hora = converter_data_hora(_localizar_rotulo(planilha, "Date"), _localizar_rotulo(planilha, "Time"))
    if data_hora is None:
        avisos.append("Data da medição ausente ou inválida; será usada a data/hora da importação.")
    tecnico_bruto = cl._limpar_texto(_localizar_rotulo(planilha, "Metrologista") or "")
    if not tecnico_bruto:
        raise ErroValidacao("Relatório incompleto: o campo 'Metrologista' está vazio (arquivo de amostra ou exportação incompleta).")
    tecnico = APELIDOS_TECNICOS.get(_chave_nome(tecnico_bruto))  # ETL-09
    if tecnico is None:
        tecnico = tecnico_bruto
        avisos.append(f"Técnico '{tecnico_bruto}' fora da tabela de apelidos: cadastrado com o nome informado.")
    mmc = cl._normalizar_mmc(_localizar_rotulo(planilha, "MMC"))  # ETL-10
    fornecedor = cl._texto_opcional(_localizar_rotulo(planilha, "Fornecedor"))  # ETL-11

    blocos = _ler_blocos(planilha)
    if len(blocos) < 2:
        raise ErroValidacao("O relatório deve conter duas rodadas de medição separadas por linha em branco.")
    if len(blocos) > 2:
        avisos.append(f"{len(blocos) - 2} bloco(s) além das duas rodadas foram ignorados.")
    r1, r2 = blocos[0], blocos[1]
    if [chave_texto(l[0]) for l in r1] != [chave_texto(l[0]) for l in r2]:  # ETL-05
        raise ErroValidacao("As duas rodadas não têm as mesmas características na mesma ordem; importação rejeitada.")

    caracteristicas: list[Caracteristica] = []
    for a, b in zip(r1, r2):
        nome = cl._limpar_texto(a[0])
        chave = chave_texto(nome)
        nominal = _numero_opcional(a[2], f"Nominal de {nome}")
        tol_max = _numero_opcional(a[3], f"Upper Tol de {nome}")
        tol_min = _numero_opcional(a[4], f"Lower Tol de {nome}")
        m1 = _numero_opcional(a[1], f"Actual (rodada 1) de {nome}")
        m2 = _numero_opcional(b[1], f"Actual (rodada 2) de {nome}")
        faltando = [rot for rot, v in (("Nominal", nominal), ("Upper Tol", tol_max), ("Lower Tol", tol_min),
                                       ("Actual da rodada 1", m1), ("Actual da rodada 2", m2)) if v is None]
        if faltando:
            raise ErroValidacao(f"Característica {nome!r}: campo(s) ausente(s) ou inválido(s): {', '.join(faltando)}.")
        n2 = _numero_opcional(b[2], "Nominal")
        if n2 is not None and abs(n2 - nominal) > 1e-9:
            avisos.append(f"{nome}: nominal difere entre as rodadas ({nominal} x {n2}); usado o da rodada 1.")
        for rodada, linha, medida in (("1", a, m1), ("2", b, m2)):  # ETL-13
            dev = _numero_opcional(linha[5], "Deviation")
            if dev is not None and abs(dev - (medida - nominal)) > TOLERANCIA_DEVIATION:
                avisos.append(f"{nome} (rodada {rodada}): Deviation do Calypso ({dev:.7f}) difere do recalculado "
                              f"({medida - nominal:.7f}); prevaleceu o cálculo do sistema.")
        caracteristicas.append(Caracteristica(nome, chave, nominal, tol_max, tol_min, m1, m2))
    return RelatorioCalypso(caminho.name, plano, tag, data_hora, tecnico, mmc, fornecedor, caracteristicas, avisos)


# ----------------------------------------------------------------------------------------
# Gravação no SQLite
# ----------------------------------------------------------------------------------------
@dataclass
class ResultadoImportacao:
    relatorio: RelatorioCalypso
    setor: str
    equipamento: object
    tecnico: object
    medicoes: list
    avisos: list[str]

    @property
    def parecer(self) -> str:
        return cl.STATUS_APROVADO if all(m.esta_aprovada() for m in self.medicoes) else cl.STATUS_REPROVADO


def abrir_banco(caminho: str | Path) -> "cl.ConexaoSQLite":
    """Abre (e cria, se necessário) o banco SQLite com chaves estrangeiras ativas."""
    con = cl.ConexaoSQLite(caminho).conectar()
    existe = con.consultar("SELECT name FROM sqlite_master WHERE type='table' AND name='medicao'")
    if not existe:
        con.criar_esquema(caminho_recurso("03_banco.sql"))
    return con


def importar_relatorio(con, relatorio: RelatorioCalypso, setor_solicitante: str,
                       mmc_informada: Optional[str] = None, confirmar_divergencia_mmc: bool = False) -> ResultadoImportacao:
    """Grava o relatório no banco em uma única transação (falhou em qualquer ponto -> nada é gravado)."""
    setor = cl._texto_obrigatorio(setor_solicitante, "setor solicitante")
    avisos = list(relatorio.avisos)
    if mmc_informada is not None and cl._normalizar_mmc(mmc_informada) != relatorio.mmc:  # ETL-14 / RN-11
        if not confirmar_divergencia_mmc:
            raise ErroValidacao(f"A MMC do arquivo ({relatorio.mmc}) difere da informada ({mmc_informada}). "
                                "Confirme explicitamente para prosseguir.")
        avisos.append(f"MMC do arquivo ({relatorio.mmc}) difere da informada ({mmc_informada}); divergência confirmada.")

    tec_dao, eq_dao, med_dao = cl.TecnicoDAO(con), cl.EquipamentoDAO(con), cl.MedicaoDAO(con)
    with con.transacao():
        tecnico = tec_dao.buscar_por_nome(relatorio.tecnico)
        if tecnico is None:
            tecnico = tec_dao.inserir(cl.Tecnico(relatorio.tecnico, SETOR_TECNICO_PADRAO))
        equipamento = eq_dao.buscar_por_tag(relatorio.tag)
        if equipamento is None:
            equipamento = eq_dao.inserir(cl.Equipamento(relatorio.tag, NOME_EQUIPAMENTO_PADRAO))
            avisos.append(f"Equipamento {relatorio.tag} não estava cadastrado: criado com nome padrão.")
        if relatorio.data_hora:
            for c in relatorio.caracteristicas:
                repetida = con.consultar(
                    "SELECT 1 FROM medicao WHERE id_equipamento=? AND parametro_medido=? AND data_medicao=?",
                    (equipamento.id_equipamento, c.chave, relatorio.data_hora))
                if repetida:
                    raise ErroValidacao(f"Medição já importada ({c.chave} em {relatorio.data_hora}); "
                                        "importação rejeitada para evitar duplicidade.")
        medicoes = []
        for c in relatorio.caracteristicas:
            m = cl.Medicao(equipamento.id_equipamento, tecnico.id_tecnico, setor, relatorio.mmc, c.chave,
                           c.nominal, c.tol_min, c.tol_max, c.medida_1, c.medida_2, relatorio.data_hora)
            medicoes.append(med_dao.inserir(m))
    return ResultadoImportacao(relatorio, setor, equipamento, tecnico, medicoes, avisos)


# ----------------------------------------------------------------------------------------
# Emissão do resultado de calibração (JOIN -> PDF e TXT)
# ----------------------------------------------------------------------------------------
SQL_CERTIFICADO = """
    SELECT m.id_medicao, e.codigo_tag, e.nome_equipamento, e.fabricante, t.nome_tecnico, t.setor AS setor_tecnico,
           m.setor_solicitante, m.codigo_mmc, m.parametro_medido, m.valor_nominal,
           m.valor_nominal + m.tolerancia_min AS limite_min, m.valor_nominal + m.tolerancia_max AS limite_max,
           m.medida_1, m.medida_2, m.valor_obtido, m.valor_obtido - m.valor_nominal AS desvio,
           m.erro, m.status_resultado, m.data_medicao
    FROM medicao m
    JOIN equipamento e ON e.id_equipamento = m.id_equipamento
    JOIN tecnico t ON t.id_tecnico = m.id_tecnico
    WHERE m.id_medicao IN ({marcadores})
    ORDER BY m.id_medicao"""


def consultar_certificado(con, ids_medicoes: list[int]) -> list[sqlite3.Row]:
    if not ids_medicoes:
        raise ErroValidacao("Nenhuma medição para emitir.")
    sql = SQL_CERTIFICADO.format(marcadores=", ".join("?" * len(ids_medicoes)))
    return con.consultar(sql, tuple(ids_medicoes))


def parecer_das_linhas(linhas) -> str:
    return cl.STATUS_APROVADO if all(l["status_resultado"] == cl.STATUS_APROVADO for l in linhas) else cl.STATUS_REPROVADO


def _identificacao(linhas) -> str:
    primeira = linhas[0]
    data = (primeira["data_medicao"] or "")[:10].replace("-", "")
    return f"{primeira['codigo_tag']}-{data}-{primeira['id_medicao']:04d}"


def gerar_resultado_txt(linhas, caminho: Path) -> Path:
    p = linhas[0]
    sai = [f"RESULTADO DE CALIBRACAO - {_identificacao(linhas)}",
           f"Equipamento: {p['codigo_tag']} - {p['nome_equipamento']}",
           f"Tecnico: {p['nome_tecnico']} | Setor solicitante: {p['setor_solicitante']} | MMC: {p['codigo_mmc']}",
           f"Data da medicao: {p['data_medicao']}", ""]
    for l in linhas:
        sai.append(f"{l['parametro_medido']:<32} faixa [{l['limite_min']:.3f} ; {l['limite_max']:.3f}]  "
                   f"obtido {l['valor_obtido']:.3f}  desvio {l['desvio']:+.3f}  erro {l['erro']:.3f}  -> {l['status_resultado']}")
    sai += ["", f"PARECER FINAL DO INSTRUMENTO: {parecer_das_linhas(linhas)}"]
    caminho.write_text("\n".join(sai) + "\n", encoding="utf-8")
    return caminho


def gerar_certificado_pdf(linhas, caminho: Path) -> Path:
    """Gera o PDF do resultado de calibração (ReportLab). Valores exibidos com 3 casas (ETL-16)."""
    try:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4, landscape
        from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
        from reportlab.lib.units import mm
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    except ImportError:
        raise ErroSistema("Dependência ausente para gerar PDF: instale com  pip install reportlab") from None

    p = linhas[0]
    parecer = parecer_das_linhas(linhas)
    cor_parecer = colors.HexColor("#1b7a3a" if parecer == cl.STATUS_APROVADO else "#b3261e")
    estilos = getSampleStyleSheet()
    titulo = ParagraphStyle("t", parent=estilos["Title"], fontSize=17, spaceAfter=2)
    normal = ParagraphStyle("n", parent=estilos["Normal"], fontSize=9.5, leading=13)
    pequeno = ParagraphStyle("p", parent=estilos["Normal"], fontSize=8, leading=10, textColor=colors.HexColor("#444444"))
    doc = SimpleDocTemplate(str(caminho), pagesize=landscape(A4), leftMargin=15 * mm, rightMargin=15 * mm,
                            topMargin=14 * mm, bottomMargin=14 * mm,
                            title=f"Resultado de calibração {_identificacao(linhas)}", author="Schulz S.A. - MVP")
    cab = [["Equipamento (TAG)", f"{p['codigo_tag']} - {p['nome_equipamento']}", "Identificação", _identificacao(linhas)],
           ["Fabricante", p["fabricante"] or "Não consta", "Data da medição", p["data_medicao"]],
           ["Técnico responsável", p["nome_tecnico"], "Setor solicitante", p["setor_solicitante"]],
           ["MMC utilizada", p["codigo_mmc"], "Padrão", "Carl Zeiss Contura G2 (MMC)"]]
    t_cab = Table(cab, colWidths=[38 * mm, 90 * mm, 34 * mm, 90 * mm])
    t_cab.setStyle(TableStyle([("FONTSIZE", (0, 0), (-1, -1), 9), ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
                               ("FONTNAME", (2, 0), (2, -1), "Helvetica-Bold"),
                               ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#999999")),
                               ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#eef1f6")),
                               ("BACKGROUND", (2, 0), (2, -1), colors.HexColor("#eef1f6"))]))
    dados = [["Parâmetro", "Nominal", "Faixa aceitável", "Medida 1", "Medida 2", "Obtido", "Desvio", "Erro", "Status"]]
    for l in linhas:
        dados.append([l["parametro_medido"], f"{l['valor_nominal']:.3f}", f"[{l['limite_min']:.3f} ; {l['limite_max']:.3f}]",
                      f"{l['medida_1']:.3f}", f"{l['medida_2']:.3f}", f"{l['valor_obtido']:.3f}",
                      f"{l['desvio']:+.3f}", f"{l['erro']:.3f}", l["status_resultado"]])
    t = Table(dados, repeatRows=1, colWidths=[62 * mm, 22 * mm, 40 * mm, 24 * mm, 24 * mm, 24 * mm, 22 * mm, 20 * mm, 28 * mm])
    estilo = [("FONTSIZE", (0, 0), (-1, -1), 9), ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1f3864")),
              ("TEXTCOLOR", (0, 0), (-1, 0), colors.white), ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
              ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#999999")), ("ALIGN", (1, 0), (-1, -1), "CENTER"),
              ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f5f7fb")])]
    for i, l in enumerate(linhas, start=1):
        ok = l["status_resultado"] == cl.STATUS_APROVADO
        estilo += [("TEXTCOLOR", (8, i), (8, i), colors.HexColor("#1b7a3a" if ok else "#b3261e")),
                   ("FONTNAME", (8, i), (8, i), "Helvetica-Bold")]
    t.setStyle(TableStyle(estilo))
    final = Table([[f"PARECER FINAL DO INSTRUMENTO: {parecer}"]], colWidths=[266 * mm])
    final.setStyle(TableStyle([("FONTSIZE", (0, 0), (-1, -1), 14), ("FONTNAME", (0, 0), (-1, -1), "Helvetica-Bold"),
                               ("TEXTCOLOR", (0, 0), (-1, -1), colors.white), ("BACKGROUND", (0, 0), (-1, -1), cor_parecer),
                               ("ALIGN", (0, 0), (-1, -1), "CENTER"), ("TOPPADDING", (0, 0), (-1, -1), 7),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), 7)]))
    nota = ("Critério: o valor obtido é a média das duas rodadas de medição; o parâmetro é APROVADO quando o valor obtido "
            "está dentro da faixa [nominal + tolerância inferior ; nominal + tolerância superior] (limites inclusivos). "
            "O parecer do instrumento é APROVADO somente se todos os parâmetros forem aprovados. "
            "Documento gerado pelo MVP do sistema de calibração: a incerteza de medição e a numeração oficial do certificado "
            "não fazem parte desta versão, e a decisão final de conformidade cabe ao signatário da Schulz S.A.")
    doc.build([Paragraph("Certificado de Calibração - Resultado de Conformidade", titulo),
               Paragraph("Schulz S.A. - Metrologia | Dispositivo de controle dimensional", normal), Spacer(1, 5 * mm),
               t_cab, Spacer(1, 6 * mm), t, Spacer(1, 6 * mm), final, Spacer(1, 5 * mm), Paragraph(nota, pequeno)])
    return caminho


def emitir(con, resultado: ResultadoImportacao, pasta_saida: str | Path) -> tuple[Path, Path, str]:
    pasta = Path(pasta_saida)
    pasta.mkdir(parents=True, exist_ok=True)
    linhas = consultar_certificado(con, [m.id_medicao for m in resultado.medicoes])
    base = f"certificado_{_identificacao(linhas)}"
    pdf = gerar_certificado_pdf(linhas, pasta / f"{base}.pdf")
    txt = gerar_resultado_txt(linhas, pasta / f"{base}.txt")
    return pdf, txt, parecer_das_linhas(linhas)


def processar_arquivo(arquivo: str | Path, setor: str, banco: str | Path, pasta_saida: str | Path,
                      mmc_informada: Optional[str] = None, confirmar_mmc: bool = False) -> dict:
    """Fluxo completo: ler -> sanear -> gravar -> consultar (JOIN) -> emitir. Usado pelo CLI e pela interface."""
    relatorio = ler_relatorio_calypso(arquivo)
    with abrir_banco(banco) as con:
        resultado = importar_relatorio(con, relatorio, setor, mmc_informada, confirmar_mmc)
        pdf, txt, parecer = emitir(con, resultado, pasta_saida)
        linhas = consultar_certificado(con, [m.id_medicao for m in resultado.medicoes])
    return {"resultado": resultado, "linhas": linhas, "pdf": pdf, "txt": txt, "parecer": parecer}


def resumo_texto(saida: dict) -> str:
    r = saida["resultado"]
    partes = [f"Arquivo: {r.relatorio.arquivo} | Equipamento: {r.equipamento.codigo_tag} | Técnico: {r.tecnico.nome_tecnico} "
              f"| MMC: {r.relatorio.mmc} | Setor: {r.setor}", ""]
    for l in saida["linhas"]:
        partes.append(f"  {l['parametro_medido']:<30} [{l['limite_min']:.3f} ; {l['limite_max']:.3f}]  "
                      f"obtido {l['valor_obtido']:.3f}  desvio {l['desvio']:+.3f}  -> {l['status_resultado']}")
    partes += ["", f"PARECER FINAL: {saida['parecer']}", f"PDF: {saida['pdf']}", f"TXT: {saida['txt']}"]
    if r.avisos:
        partes += ["", "Avisos:"] + [f"  - {a}" for a in r.avisos]
    return "\n".join(partes)


# ----------------------------------------------------------------------------------------
# Planilhas de exemplo (modelo do Report do Calypso; valores marcados como simulados)
# ----------------------------------------------------------------------------------------
def gerar_exemplo(caminho: str | Path, com_reprovacao: bool = False, inconsistente: bool = False) -> Path:
    """Cria um .xlsx no mesmo leiaute do Report (Entrega 01). Os dois primeiros parâmetros usam valores reais;
    os demais são simulados (SIMULADO no nome ou valores de teste)."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Report"
    for celula, valor in {"B4": "Measurement Plan", "D4": "Date", "F4": "Order", "B7": "Drawing No.", "D7": "Time",
                          "F7": "Part No.", "B10": "Metrologista", "D10": "MMC", "F10": "Fornecedor",
                          "B5": "703.1208_TESTE", "D5": 46247, "F8": 27, "B11": "José A. Rosa Jr", "D11": 500011,
                          "F11": "CDM", "D8": time(16, 40, 10) if com_reprovacao else time(16, 16, 26)}.items():
        ws[celula] = valor
    ws["D5"].number_format = "DD/MM/YYYY"
    if inconsistente:  # dados "sujos" para demonstrar o saneamento (ETL-03, 07, 08, 09, 10, 11, 12, 15)
        ws["B5"], ws["D5"], ws["F5"] = "703.1208_teste ", "00/00/0000", "-----"
        ws["B11"], ws["D11"], ws["F11"], ws["D8"] = "  José A.  Rosa Jr ", "500.011", "---", None
    for i, rotulo in enumerate(["Characteristic", "Actual", "Nominal", "Upper Tol", "Lower Tol", "Deviation"]):
        ws.cell(row=13, column=1 + i, value=rotulo)
    # (nome, nominal, tol_sup, tol_inf, rodada1, rodada2)
    parametros = [("62P_DIÂMETRO 1", 6.075, 0.01, -0.01, 6.0787295, 6.0786295),
                  ("62P_DIÂMETRO 2", 6.075, 0.01, -0.01, 6.0781314, 6.0780314),
                  ("PLANICIDADE_REF", 0.0, 0.05, 0.0, 0.002167, 0.002267),
                  ("62P_POSIÇÃO 1 SIMULADO", 0.0, 0.05, -0.05, 0.012, 0.014)]
    if com_reprovacao:
        parametros.append(("62P_DIÂMETRO 3 SIMULADO", 6.075, 0.01, -0.01, 6.0951, 6.0953))
    for rodada, linha_inicial in ((0, 14), (1, 14 + len(parametros) + 1)):
        for i, (nome, nom, sup, inf, m1, m2) in enumerate(parametros):
            medida = (m1, m2)[rodada]
            valores = [nome, medida, nom, sup, inf, round(medida - nom, 7)]
            if inconsistente:
                texto = lambda x: f"{x:.7f}".replace(".", ",")
                valores = ["  " + nome.lower().replace(" ", "  ") + " ", texto(medida), texto(nom), texto(sup), texto(inf),
                           "#VALUE!" if i == 0 else texto(medida - nom)]
            for j, v in enumerate(valores):
                ws.cell(row=linha_inicial + i, column=1 + j, value=v)
    caminho = Path(caminho)
    wb.save(caminho)
    return caminho


# ----------------------------------------------------------------------------------------
# Interface (tkinter, opcional) e linha de comando
# ----------------------------------------------------------------------------------------
def executar_interface(banco: Path, pasta_saida: Path) -> int:
    try:
        import tkinter as tk
        from tkinter import filedialog, messagebox, ttk
    except ImportError:
        print("Interface gráfica indisponível neste Python. Use o modo terminal (veja --ajuda).")
        return 2
    janela = tk.Tk()
    janela.title("Schulz - Emissão de Certificados de Calibração")
    janela.geometry("820x520")
    arquivo = tk.StringVar()
    setor = tk.StringVar(value="Usinagem I")
    mmc = tk.StringVar()
    quadro = ttk.Frame(janela, padding=10)
    quadro.pack(fill="both", expand=True)
    ttk.Label(quadro, text="1. Planilha do Calypso (.xlsx):").grid(row=0, column=0, sticky="w")
    ttk.Entry(quadro, textvariable=arquivo, width=70).grid(row=1, column=0, sticky="we")
    ttk.Button(quadro, text="Selecionar...", command=lambda: arquivo.set(
        filedialog.askopenfilename(filetypes=[("Planilha Excel", "*.xlsx *.xlsm")]) or arquivo.get())).grid(row=1, column=1, padx=6)
    ttk.Label(quadro, text="2. Setor solicitante:").grid(row=2, column=0, sticky="w", pady=(10, 0))
    ttk.Entry(quadro, textvariable=setor, width=40).grid(row=3, column=0, sticky="w")
    ttk.Label(quadro, text="3. MMC utilizada (opcional, para conferência):").grid(row=4, column=0, sticky="w", pady=(10, 0))
    ttk.Entry(quadro, textvariable=mmc, width=20).grid(row=5, column=0, sticky="w")
    saida = tk.Text(quadro, height=16, font=("Consolas", 9))
    saida.grid(row=8, column=0, columnspan=2, sticky="nsew", pady=(10, 0))
    quadro.rowconfigure(8, weight=1)
    quadro.columnconfigure(0, weight=1)

    def escrever(texto: str) -> None:
        saida.delete("1.0", "end")
        saida.insert("end", texto)

    def emitir_clique() -> None:
        if not arquivo.get():
            messagebox.showwarning("Atenção", "Selecione a planilha do Calypso.")
            return
        informada = mmc.get().strip() or None
        confirmar = False
        try:
            try:
                dados = processar_arquivo(arquivo.get(), setor.get(), banco, pasta_saida, informada, False)
            except ErroValidacao as e:
                if "difere da informada" in str(e) and messagebox.askyesno("MMC divergente", f"{e}\n\nDeseja prosseguir?"):
                    confirmar = True
                    dados = processar_arquivo(arquivo.get(), setor.get(), banco, pasta_saida, informada, confirmar)
                else:
                    raise
            escrever(resumo_texto(dados))
        except ErroSistema as e:
            escrever(f"ERRO: {e}")
            messagebox.showerror("Não foi possível emitir", str(e))

    ttk.Button(quadro, text="Importar e emitir certificado", command=emitir_clique).grid(row=6, column=0, sticky="w", pady=(12, 0))
    janela.mainloop()
    return 0


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Ingestão do relatório Calypso e emissão do certificado de calibração (Schulz S.A.)")
    ap.add_argument("arquivo", nargs="?", help="planilha .xlsx exportada do Calypso")
    ap.add_argument("--setor", help="setor solicitante (obrigatório no modo terminal)")
    ap.add_argument("--mmc", help="MMC informada pelo técnico, para conferência (ETL-14)")
    ap.add_argument("--confirmar-mmc", action="store_true", help="prossegue mesmo se a MMC do arquivo divergir da informada")
    ap.add_argument("--banco", default=str(pasta_base() / "schulz_calibracao.db"), help="caminho do banco SQLite")
    ap.add_argument("--saida", default=str(pasta_base() / "certificados"), help="pasta de saída dos certificados")
    ap.add_argument("--listar", action="store_true", help="lista as medições gravadas no banco (JOIN) e sai")
    ap.add_argument("--gerar-exemplo", action="store_true", help="cria planilhas de exemplo na pasta atual e sai")
    args = ap.parse_args(argv)

    if args.gerar_exemplo:
        a = gerar_exemplo(Path.cwd() / "exemplo_Registro_MMC_aprovado.xlsx")
        b = gerar_exemplo(Path.cwd() / "exemplo_Registro_MMC_reprovado.xlsx", com_reprovacao=True)
        c = gerar_exemplo(Path.cwd() / "exemplo_Registro_MMC_inconsistente.xlsx", inconsistente=True)
        print(f"Exemplos criados:\n  {a}\n  {b}\n  {c}")
        return 0
    if args.listar:
        with abrir_banco(args.banco) as con:
            linhas = cl.MedicaoDAO(con).relatorio_calibracao()
        for l in linhas:
            print(f"{l['id_medicao']:>3} | {l['codigo_tag']} | {l['nome_tecnico']} | MMC {l['codigo_mmc']} | {l['parametro_medido']:<28} "
                  f"| obtido {l['valor_obtido']:.7f} | {l['status_resultado']} | {l['data_medicao']}")
        print(f"{len(linhas)} medição(ões) no banco.")
        return 0
    if not args.arquivo:
        return executar_interface(Path(args.banco), Path(args.saida))
    if not args.setor:
        print("ERRO: informe o setor solicitante com --setor \"Nome do setor\".", file=sys.stderr)
        return 2
    try:
        saida = processar_arquivo(args.arquivo, args.setor, args.banco, args.saida, args.mmc, args.confirmar_mmc)
    except ErroSistema as e:
        print(f"ERRO: {e}", file=sys.stderr)
        return 1
    print(resumo_texto(saida))
    return 0


if __name__ == "__main__":
    sys.exit(main())
