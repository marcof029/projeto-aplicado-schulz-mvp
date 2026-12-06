"""09_testes_gerador.py - testes automatizados da Entrega 04 (ingestão, banco e emissão).
Executar:  python -m unittest 09_testes_gerador.py -v
"""
import importlib
import tempfile
import unittest
from datetime import datetime, time
from pathlib import Path

import openpyxl

ger = importlib.import_module("07_gerador_certificado")
cl = ger.cl


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.banco = self.dir / "t.db"
        self.ok = ger.gerar_exemplo(self.dir / "ok.xlsx")
        self.rep = ger.gerar_exemplo(self.dir / "rep.xlsx", com_reprovacao=True)

    def tearDown(self):
        self._tmp.cleanup()

    def processar(self, arquivo, **kw):
        return ger.processar_arquivo(arquivo, "Usinagem I", self.banco, self.dir / "saida", **kw)


class TestUtilitarios(unittest.TestCase):
    def test_chave_texto(self):
        self.assertEqual(ger.chave_texto("62P_DIÂMETRO 1"), "62P_DIAMETRO_1")
        self.assertEqual(ger.chave_texto("  posição   x "), "POSICAO_X")

    def test_data_serial_excel(self):  # ETL-03: 46247 -> 2026-08-13
        self.assertEqual(ger.converter_data_hora(46247, time(16, 16, 26)), "2026-08-13 16:16:26")

    def test_data_formatos_e_invalidas(self):
        self.assertEqual(ger.converter_data_hora("13/08/2026", "16:16:26"), "2026-08-13 16:16:26")
        self.assertEqual(ger.converter_data_hora(datetime(2026, 8, 13, 9, 5, 7), None), "2026-08-13 09:05:07")
        self.assertIsNone(ger.converter_data_hora("00/00/0000", None))
        self.assertIsNone(ger.converter_data_hora(None, None))

    def test_placeholders_e_erros_de_formula(self):  # ETL-11/12
        for v in (None, "", "---", "Não consta", "#VALUE!", "#DIV/0!"):
            self.assertIsNone(ger._numero_opcional(v, "x"))
        self.assertAlmostEqual(ger._numero_opcional("6,075", "x"), 6.075)


class TestLeitura(Base):
    def test_cabecalho_e_normalizacoes(self):
        r = ger.ler_relatorio_calypso(self.ok)
        self.assertEqual(r.tag, "703.1208")  # ETL-08
        self.assertEqual(r.mmc, "500011")  # ETL-10
        self.assertEqual(r.tecnico, "José Alcides Rosa Junior")  # ETL-09
        self.assertEqual(r.data_hora, "2026-08-13 16:16:26")
        self.assertEqual(len(r.caracteristicas), 4)
        self.assertEqual(r.caracteristicas[0].chave, "62P_DIAMETRO_1")  # ETL-07

    def test_arquivo_inexistente_e_formato(self):
        with self.assertRaises(cl.ErroValidacao):
            ger.ler_relatorio_calypso(self.dir / "nao_existe.xlsx")
        txt = self.dir / "a.txt"
        txt.write_text("x")
        with self.assertRaises(cl.ErroValidacao):
            ger.ler_relatorio_calypso(txt)

    def test_rodadas_diferentes_sao_rejeitadas(self):  # ETL-05
        wb = openpyxl.load_workbook(self.ok)
        ws = wb["Report"]
        ws["A19"] = "OUTRA_CARACTERISTICA"  # primeira linha da rodada 2
        wb.save(self.dir / "bad.xlsx")
        with self.assertRaises(cl.ErroValidacao):
            ger.ler_relatorio_calypso(self.dir / "bad.xlsx")

    def test_campo_obrigatorio_ausente(self):
        wb = openpyxl.load_workbook(self.ok)
        wb["Report"]["D14"] = "---"  # Upper Tol da primeira característica
        wb.save(self.dir / "bad.xlsx")
        with self.assertRaisesRegex(cl.ErroValidacao, "Upper Tol"):
            ger.ler_relatorio_calypso(self.dir / "bad.xlsx")

    def test_planilha_que_nao_e_calypso(self):
        wb = openpyxl.Workbook()
        wb.save(self.dir / "vazio.xlsx")
        with self.assertRaises(cl.ErroValidacao):
            ger.ler_relatorio_calypso(self.dir / "vazio.xlsx")

    def test_divergencia_de_deviation_gera_aviso(self):  # ETL-13
        wb = openpyxl.load_workbook(self.ok)
        wb["Report"]["F14"] = 0.5
        wb.save(self.dir / "div.xlsx")
        r = ger.ler_relatorio_calypso(self.dir / "div.xlsx")
        self.assertTrue(any("Deviation" in a for a in r.avisos))


class TestFluxoCompleto(Base):
    def test_aprovado_gera_pdf_txt_e_grava(self):
        s = self.processar(self.ok)
        self.assertEqual(s["parecer"], "APROVADO")
        self.assertEqual(len(s["linhas"]), 4)
        self.assertTrue(s["pdf"].read_bytes().startswith(b"%PDF"))
        self.assertIn("PARECER FINAL DO INSTRUMENTO: APROVADO", s["txt"].read_text(encoding="utf-8"))
        with ger.abrir_banco(self.banco) as con:
            self.assertEqual(len(cl.MedicaoDAO(con).listar()), 4)

    def test_reprovado_quando_um_parametro_falha(self):
        s = self.processar(self.rep)
        self.assertEqual(s["parecer"], "REPROVADO")
        status = {l["parametro_medido"]: l["status_resultado"] for l in s["linhas"]}
        self.assertEqual(status["62P_DIAMETRO_3_SIMULADO"], "REPROVADO")
        self.assertEqual(status["62P_DIAMETRO_1"], "APROVADO")

    def test_planicidade_usa_faixa_assimetrica(self):
        s = self.processar(self.ok)
        l = next(x for x in s["linhas"] if x["parametro_medido"] == "PLANICIDADE_REF")
        self.assertAlmostEqual(l["limite_min"], 0.0)
        self.assertAlmostEqual(l["limite_max"], 0.05)

    def test_reimportar_mesmo_arquivo_e_rejeitado_e_nada_e_gravado_a_mais(self):
        self.processar(self.ok)
        with self.assertRaises(cl.ErroValidacao):
            self.processar(self.ok)
        with ger.abrir_banco(self.banco) as con:
            self.assertEqual(len(cl.MedicaoDAO(con).listar()), 4)

    def test_atomicidade_falha_no_meio_nao_grava_nada(self):
        r = ger.ler_relatorio_calypso(self.ok)
        r.caracteristicas[-1].tol_min = 1.0  # tolerância inválida: Medicao recusa na última linha
        with ger.abrir_banco(self.banco) as con:
            with self.assertRaises(cl.ErroValidacao):
                ger.importar_relatorio(con, r, "Usinagem I")
            self.assertEqual(con.consultar("SELECT COUNT(*) FROM medicao")[0][0], 0)
            self.assertEqual(con.consultar("SELECT COUNT(*) FROM equipamento")[0][0], 0)

    def test_mmc_divergente_exige_confirmacao(self):  # ETL-14
        with self.assertRaises(cl.ErroValidacao):
            self.processar(self.ok, mmc_informada="500008")
        s = self.processar(self.ok, mmc_informada="500.008", confirmar_mmc=True)
        self.assertTrue(any("divergência confirmada" in a for a in s["resultado"].avisos))

    def test_mmc_igual_com_ponto_nao_diverge(self):
        self.assertEqual(self.processar(self.ok, mmc_informada="500.011")["parecer"], "APROVADO")

    def test_setor_obrigatorio(self):
        with self.assertRaises(cl.ErroValidacao):
            ger.processar_arquivo(self.ok, "  ", self.banco, self.dir / "s")

    def test_duas_planilhas_no_mesmo_banco(self):
        self.processar(self.ok)
        self.processar(self.rep)
        with ger.abrir_banco(self.banco) as con:
            self.assertEqual(len(cl.TecnicoDAO(con).listar()), 1)
            self.assertEqual(len(cl.EquipamentoDAO(con).listar()), 1)
            self.assertEqual(cl.MedicaoDAO(con).parecer_instrumento("703.1208"), "REPROVADO")


class TestPlanilhaInconsistente(Base):
    def test_saneamento_de_dados_sujos(self):
        arq = ger.gerar_exemplo(self.dir / "sujo.xlsx", inconsistente=True)
        s = self.processar(arq)
        r = s["resultado"]
        self.assertEqual(r.relatorio.tag, "703.1208")
        self.assertEqual(r.tecnico.nome_tecnico, "José Alcides Rosa Junior")
        self.assertEqual(r.relatorio.mmc, "500011")
        self.assertIsNone(r.relatorio.data_hora)  # 00/00/0000 -> nulo
        self.assertEqual(s["parecer"], "APROVADO")
        self.assertEqual({l["parametro_medido"] for l in s["linhas"]},
                         {"62P_DIAMETRO_1", "62P_DIAMETRO_2", "PLANICIDADE_REF", "62P_POSICAO_1_SIMULADO"})
        self.assertAlmostEqual(s["linhas"][0]["medida_1"], 6.0787295)


class TestCLI(Base):
    def test_cli_codigos_de_saida(self):
        args = ["--banco", str(self.banco), "--saida", str(self.dir / "o")]
        self.assertEqual(ger.main([str(self.ok), "--setor", "Usinagem I", *args]), 0)
        self.assertEqual(ger.main([str(self.ok), "--setor", "Usinagem I", *args]), 1)  # duplicada
        self.assertEqual(ger.main([str(self.ok), *args]), 2)  # sem setor
        self.assertEqual(ger.main(["--listar", "--banco", str(self.banco)]), 0)


class TestSegurancaEConformidadeISO(Base):
    def test_trigger_bloqueia_update_e_delete_direto_na_medicao(self):
        self.processar(self.ok)
        with ger.abrir_banco(self.banco) as con:
            with self.assertRaises(cl.ErroIntegridade):
                con.executar("UPDATE medicao SET medida_1=6.075, medida_2=6.075, valor_obtido=6.075, "
                             "erro=0.0, status_resultado='APROVADO' WHERE id_medicao=1")
            with self.assertRaises(cl.ErroIntegridade):
                con.executar("DELETE FROM medicao WHERE id_medicao=1")

    def test_bloqueio_path_traversal_na_tag(self):
        with self.assertRaises(cl.ErroValidacao):
            cl.Equipamento("../../etc/passwd", "Invalido")

    def test_bloqueio_formula_injection_dde(self):
        with self.assertRaises(cl.ErroValidacao):
            cl.Tecnico("=CMD|' /C calc'!A0", "Metrologia")

    def test_bloqueio_arquivo_falso_ou_corrompido_xlsx(self):
        falso = self.dir / "falso.xlsx"
        falso.write_bytes(b"nao e um zip valido")
        with self.assertRaises(cl.ErroValidacao):
            ger.ler_relatorio_calypso(falso)

    def test_selo_sha256_deterministico_e_trilha_iso27001(self):
        s = self.processar(self.ok)
        txt = s["txt"].read_text(encoding="utf-8")
        self.assertIn("SELO DE INTEGRIDADE SHA-256 (ISO/IEC 27001):", txt)
        self.assertIn("João Carlos Gomes de Oliveira", txt)
        log_iso = self.dir / "saida" / "auditoria_iso27001.log"
        self.assertTrue(log_iso.exists())
        self.assertIn("EMISSAO_CERTIFICADO", log_iso.read_text(encoding="utf-8"))

    def test_alerta_rn06_quando_medicao_posterior_a_validade_mmc(self):
        wb = openpyxl.load_workbook(self.ok)
        wb["Report"]["D5"] = "15/09/2026"  # após 2026-08-31 (validade da MMC 500011)
        pos_venc = self.dir / "pos_venc.xlsx"
        wb.save(pos_venc)
        s = self.processar(pos_venc)
        self.assertTrue(any("RN-06" in a for a in s["resultado"].avisos))

    def test_interface_grafica_inicializa_sem_tcl_error(self):
        import os
        antigo = os.environ.get("SCHULZ_SELFTEST_GUI")
        os.environ["SCHULZ_SELFTEST_GUI"] = "1"
        try:
            rc = ger.executar_interface(self.banco, self.dir / "saida_gui")
            self.assertEqual(rc, 0)
        finally:
            if antigo is None:
                os.environ.pop("SCHULZ_SELFTEST_GUI", None)
            else:
                os.environ["SCHULZ_SELFTEST_GUI"] = antigo


if __name__ == "__main__":
    unittest.main()
