from decimal import Decimal as D

import pytest

from monitor_precos.modelos import Decisao, Oferta, Produto
from monitor_precos.precificacao import (
    RegrasCanal,
    analisar,
    comissao_para_empatar,
    lucro_no_preco,
    margem_no_preco,
    preco_minimo,
)

REGRAS = RegrasCanal(
    nome="Teste",
    comissao=D("0.16"),
    imposto=D("0.06"),
    taxa_fixa=D("5"),
    margem_minima=D("0.04"),
    passo_abaixo=D("0.10"),
    comissao_minima_negociavel=D("0.09"),
)


def produto(custo="100"):
    return Produto("X1", "Produto X", D(custo), "pagina.html", estoque=10)


def test_lucro_e_margem():
    # 200 * (1 - 0.16 - 0.06) - 5 - 100 = 51
    assert lucro_no_preco(D("200"), D("100"), REGRAS) == D("51.00")
    assert margem_no_preco(D("200"), D("100"), REGRAS) == D("0.2550")


def test_preco_minimo_entrega_a_margem_minima():
    piso = preco_minimo(D("100"), REGRAS)
    assert margem_no_preco(piso, D("100"), REGRAS) >= REGRAS.margem_minima
    assert margem_no_preco(piso - D("0.05"), D("100"), REGRAS) < REGRAS.margem_minima


def test_preco_minimo_impossivel():
    regras = RegrasCanal("caro", comissao=D("0.6"), imposto=D("0.3"), margem_minima=D("0.2"))
    with pytest.raises(ValueError):
        preco_minimo(D("10"), regras)


def test_comissao_para_empatar_fecha_a_conta():
    c = comissao_para_empatar(D("150"), D("100"), REGRAS)
    assert margem_no_preco(D("150"), D("100"), REGRAS, comissao=c) == pytest.approx(REGRAS.margem_minima, abs=D("0.001"))


def test_cobrir_quando_ha_margem():
    a = analisar(produto(), [Oferta("A", "Produto X", D("199.90")), Oferta("B", "Produto X", D("210"))], REGRAS)
    assert a.decisao is Decisao.COBRIR
    assert a.preco_sugerido == D("199.80")
    assert a.menor_concorrente.loja == "A"


def test_negociar_comissao():
    # piso com 16% é ~143,10; concorrente em 140 só fecha com comissão menor
    a = analisar(produto(), [Oferta("A", "Produto X", D("140"))], REGRAS)
    assert a.decisao is Decisao.NEGOCIAR_COMISSAO
    assert REGRAS.comissao_minima_negociavel <= a.comissao_necessaria < REGRAS.comissao


def test_nao_cobrir_quando_nem_negociando_fecha():
    a = analisar(produto(), [Oferta("A", "Produto X", D("115"))], REGRAS)
    assert a.decisao is Decisao.NAO_COBRIR
    assert a.preco_sugerido == a.preco_minimo_viavel


def test_ja_sou_o_menor_e_sobe_ate_o_limite():
    ofertas = [Oferta("Minha", "Produto X", D("180")), Oferta("A", "Produto X", D("199.90"))]
    a = analisar(produto(), ofertas, REGRAS, minha_loja="minha")
    assert a.decisao is Decisao.JA_SOU_O_MENOR
    assert a.preco_sugerido == D("199.80")


def test_sem_concorrente():
    a = analisar(produto(), [Oferta("Minha", "Produto X", D("180"))], REGRAS, minha_loja="Minha")
    assert a.decisao is Decisao.SEM_CONCORRENTE
    assert a.preco_sugerido == D("180")
