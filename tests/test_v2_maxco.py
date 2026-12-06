"""Versão 2: o fluxo como era na operação (desconto por faixa, calculadora de custo, relatório do Compras)."""

from decimal import Decimal as D
from pathlib import Path

import pandas as pd
import pytest

from monitor_precos.compras import (
    LIBERAR, MARGEM_BAIXA, SEGURAR, SEM_DADO, VENDER, RegrasCompras, ranking_concorrentes, sugerir, tabela_compras,
)
from monitor_precos.custos import CalculadoraSheets, TabelaCustos, aplicar_custos
from monitor_precos.modelos import Decisao, Oferta, Produto
from monitor_precos.pipeline import carregar_produtos
from monitor_precos.precificacao import (
    FaixaDesconto, RegrasCanal, analisar, desconto_para, separar_suspeitas, validar_faixas,
)

RAIZ = Path(__file__).resolve().parents[1]
REGRAS = RegrasCanal(nome="Comparador", comissao=D("0.16"), imposto=D("0.06"), taxa_fixa=D("5"), margem_minima=D("0.04"))


def produto(custo="100", estoque=10, dias=None, sku="X1"):
    return Produto(sku, "Produto X", D(custo), "pagina.html", estoque=estoque, dias_em_estoque=dias)


def ofertas(*precos, lojas=None):
    lojas = lojas or [f"Loja {i}" for i in range(len(precos))]
    return [Oferta(l, "Produto X", D(p)) for l, p in zip(lojas, precos)]


# ---------- desconto por faixa ----------

@pytest.mark.parametrize("preco, esperado", [
    ("99.99", "1.50"),    # teto da 1ª faixa
    ("99.50", "1.50"),    # caía no buraco da regra original (entre 99 e 100)
    ("100.00", "3.00"),
    ("399.99", "3.00"),
    ("400.00", "5.00"),   # a regra original tinha duas faixas aqui
    ("499.00", "5.00"),
    ("3879.42", "5.00"),
])
def test_cada_preco_cai_em_exatamente_uma_faixa(preco, esperado):
    assert desconto_para(D(preco), REGRAS) == D(esperado)


def test_desconto_limitado_a_5_por_cento_do_preco():
    assert desconto_para(D("24.90"), REGRAS) == D("1.24")    # 1,50 seria 6%
    assert desconto_para(D("0.10"), REGRAS) == D("0.01")     # nunca zero


@pytest.mark.parametrize("faixas", [
    (FaixaDesconto(D("99.99"), D("1.5")),),                                         # última com teto
    (FaixaDesconto(D("399.99"), D("3")), FaixaDesconto(D("99.99"), D("1.5")), FaixaDesconto(None, D("5"))),  # fora de ordem
    (FaixaDesconto(None, D("3")), FaixaDesconto(None, D("5"))),                      # duas sem teto
])
def test_faixas_com_furo_sao_recusadas(faixas):
    with pytest.raises(ValueError):
        validar_faixas(faixas)


def test_faixas_lidas_do_config():
    r = RegrasCanal.de_dict("Zoom", {
        "comissao": 16, "imposto": 6,
        "desconto_por_faixa": [{"ate": 99.99, "abaixo": 1.5}, {"ate": 399.99, "abaixo": 3}, {"abaixo": 5}],
        "desconto_maximo": 5,
    })
    assert [f.abaixo for f in r.tabela_faixas] == [D("1.5"), D("3"), D("5")]
    assert r.desconto_maximo == D("0.05")


def test_passo_fixo_da_versao_1_continua_valendo():
    r = RegrasCanal(nome="v1", comissao=D("0.16"), imposto=D("0.06"), passo_abaixo=D("0.10"))
    assert desconto_para(D("500"), r) == D("0.10")


# ---------- ofertas suspeitas ----------

def test_oferta_muito_abaixo_da_mediana_e_ignorada():
    normais, suspeitas = separar_suspeitas(ofertas("27.90", "24.90", "26.50", "9.90"), D("0.30"))
    assert [o.preco for o in suspeitas] == [D("9.90")]
    assert len(normais) == 3


def test_com_poucas_ofertas_nao_ha_suspeita():
    assert separar_suspeitas(ofertas("100", "10"), D("0.30"))[1] == []


def test_analise_cobre_a_oferta_valida_e_avisa_da_suspeita():
    a = analisar(produto("10"), ofertas("27.90", "24.90", "26.50", "9.90"), REGRAS)
    assert a.menor_concorrente.preco == D("24.90")
    assert a.preco_para_cobrir == D("23.66")
    assert "Conferir à mão" in " ".join(a.observacoes)


def test_preco_para_cobrir_existe_mesmo_quando_nao_cobre():
    a = analisar(produto("1000"), ofertas("900", "950", "980"), REGRAS)
    assert a.decisao == Decisao.NAO_COBRIR
    assert a.preco_para_cobrir == D("895.00")
    assert a.lucro_para_cobrir < 0


# ---------- custo ----------

def test_tabela_de_custos_compoe_o_custo(tmp_path):
    arq = tmp_path / "custos.csv"
    arq.write_text("sku;custo_compra;ipi;frete_entrada;outros\nnb-1;2500,00;5%;25,00;\nCB-1;8,40;0;0,60;1,00\n", encoding="utf-8")
    t = TabelaCustos.de_arquivo(arq)
    assert t.custo("NB-1") == D("2650.00")    # 2500 × 1,05 + 25
    assert t.custo("cb-1") == D("10.00")
    assert t.custo("NAO-EXISTE") is None


class AbaFalsa:
    """Imita a calculadora no Sheets: o custo é o dobro do número do SKU."""

    def __init__(self):
        self.celulas, self.escritas = {}, 0

    def update_acell(self, celula, valor):
        self.escritas += 1
        self.celulas[celula] = valor
        self.celulas["B10"] = "#N/A" if valor == "SEM" else int(valor.split("-")[1]) * 2

    def acell(self, celula, value_render_option=None):
        return type("Celula", (), {"value": self.celulas.get(celula)})()


def test_calculadora_sheets_escreve_sku_le_custo_e_guarda_cache():
    aba = AbaFalsa()
    calc = CalculadoraSheets(aba)
    assert calc.custo("SKU-50") == D("100.00")
    assert calc.custo("SKU-50") == D("100.00")
    assert aba.escritas == 1
    assert calc.custo("SEM") is None


def test_produto_sem_custo_fica_fora_da_analise():
    sem = Produto("SEM", "Sem custo", D("0"), "p.html", estoque=3)
    ok = Produto("SKU-7", "Com custo da calculadora", D("0"), "p.html", estoque=3)
    prontos, pendentes = aplicar_custos([sem, ok], CalculadoraSheets(AbaFalsa()))
    assert [p.custo for p in prontos] == [D("14.00")]
    assert pendentes == [sem]


def test_estoque_em_excel_sem_coluna_de_custo():
    produtos = carregar_produtos(RAIZ / "exemplo/estoque.xlsx")
    assert len(produtos) == 12 and all(p.custo == 0 for p in produtos)
    assert {p.sku: p.dias_em_estoque for p in produtos}["AR-006"] == 210


# ---------- relatório do Compras ----------

COMPRAS = RegrasCompras(margem_minima=D("0.04"), custo_parado_mensal=D("0.03"), meses_sem_vender=3, dias_parado_limite=120)


def caso(custo, concorrente, dias=None):
    return analisar(produto(custo, dias=dias), ofertas(concorrente, str(D(concorrente) + 20), str(D(concorrente) + 40)), REGRAS)


def test_sugestoes_para_o_compras():
    assert sugerir(caso("100", "200"), COMPRAS)[0] == VENDER
    # alvo 197: lucro 197 × 0,78 − 5 − 145 = 3,66 -> sem prejuízo, mas margem de 1,9%
    assert sugerir(caso("145", "200"), COMPRAS)[0] == MARGEM_BAIXA
    # alvo 207: prejuízo 3,54 < custo de segurar 160 × 3% × 3 meses = 14,40
    assert sugerir(caso("160", "210"), COMPRAS)[0] == LIBERAR
    # alvo 1045: prejuízo 139,90 > custo de segurar 950 × 9% = 85,50
    assert sugerir(caso("950", "1050"), COMPRAS)[0] == SEGURAR
    assert sugerir(caso("950", "1050", dias=150), COMPRAS)[0] == LIBERAR   # parado demais: libera mesmo assim
    assert sugerir(analisar(produto(), [], REGRAS), COMPRAS)[0] == SEM_DADO


def test_tabela_compras_ordena_pelo_capital_parado():
    df = tabela_compras([caso("100", "200"), analisar(produto("500", estoque=30), [], REGRAS)], COMPRAS)
    assert list(df["Capital parado"]) == [15000.0, 1000.0]
    assert list(df["Liberado? (Compras)"]) == ["", ""]


def test_ranking_mostra_quem_mais_me_bate():
    a1 = analisar(produto(estoque=10, sku="A"), ofertas("200", "210", "250", lojas=["Rival", "Outra", "Minha"]), REGRAS, "Minha")
    a2 = analisar(produto(estoque=5, sku="B"), ofertas("300", "320", lojas=["Rival", "Outra"]), REGRAS)
    a3 = analisar(produto(estoque=7, sku="C"), ofertas("150", "140", lojas=["Rival", "Outra"]), REGRAS)
    r = ranking_concorrentes([a1, a2, a3])
    topo = r.iloc[0]
    assert topo["Loja"] == "Rival" and topo["Produtos em que é a mais barata"] == 2
    assert topo["Meu estoque nesses produtos"] == 15
    assert topo["Quanto está abaixo de mim (média)"] == pytest.approx(0.2)   # 200 contra meus 250
