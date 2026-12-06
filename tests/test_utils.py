from decimal import Decimal

import pytest

from monitor_precos.utils import formatar_brl, normalizar_texto, parse_preco_br, pct


@pytest.mark.parametrize(
    "texto, esperado",
    [
        ("R$ 1.299,90", "1299.90"),
        ("R$ 89,00", "89.00"),
        ("por 1.299 à vista", "1299.00"),
        ("1299.9", "1299.90"),
        ("R$\xa012.450,00", "12450.00"),
        ("1,299.90", "1299.90"),
        (49.9, "49.90"),
    ],
)
def test_parse_preco_br(texto, esperado):
    assert parse_preco_br(texto) == Decimal(esperado)


@pytest.mark.parametrize("texto", [None, "", "indisponível", "R$ ,"])
def test_parse_preco_br_sem_numero(texto):
    assert parse_preco_br(texto) is None


def test_formatar_brl():
    assert formatar_brl(Decimal("1299.9")) == "R$ 1.299,90"
    assert formatar_brl(Decimal("-15")) == "-R$ 15,00"
    assert formatar_brl(None) == "-"


def test_normalizar_texto():
    assert normalizar_texto("  Cafeteira   ELÉTRICA ") == "cafeteira eletrica"


def test_pct():
    assert pct(16) == Decimal("0.16")
    assert pct("6,5%") == Decimal("0.065")
    assert pct(0.2) == Decimal("0.2")
