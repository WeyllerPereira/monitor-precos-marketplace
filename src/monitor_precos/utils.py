"""Funções utilitárias de dinheiro e texto no formato brasileiro."""

from __future__ import annotations

import re
import unicodedata
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

CENTAVO = Decimal("0.01")

_RE_NUMERO = re.compile(r"[\d.,]+")


def parse_preco_br(texto: str | None) -> Decimal | None:
    """Converte textos como 'R$ 1.299,90', '1299.9' ou 'por 89,00 à vista' em Decimal.

    Retorna None quando não há número reconhecível.
    """
    if texto is None:
        return None
    if isinstance(texto, (int, float, Decimal)):
        return Decimal(str(texto)).quantize(CENTAVO, ROUND_HALF_UP)

    achado = _RE_NUMERO.search(str(texto).replace("\xa0", " "))
    if not achado:
        return None
    bruto = achado.group(0).strip(".,")
    if not bruto:
        return None

    # Decide qual é o separador decimal olhando o último separador que aparece.
    ultima_virgula = bruto.rfind(",")
    ultimo_ponto = bruto.rfind(".")
    if ultima_virgula > ultimo_ponto:
        normalizado = bruto.replace(".", "").replace(",", ".")
    elif ultimo_ponto > ultima_virgula:
        casas = len(bruto) - ultimo_ponto - 1
        # "1.299" é milhar no padrão brasileiro; "1299.90" é decimal.
        if casas == 3 and ultima_virgula == -1:
            normalizado = bruto.replace(".", "")
        else:
            normalizado = bruto.replace(",", "")
    else:
        normalizado = bruto

    try:
        return Decimal(normalizado).quantize(CENTAVO, ROUND_HALF_UP)
    except InvalidOperation:
        return None


def formatar_brl(valor: Decimal | float | None) -> str:
    """Formata um valor como 'R$ 1.299,90'."""
    if valor is None:
        return "-"
    valor = Decimal(str(valor)).quantize(CENTAVO, ROUND_HALF_UP)
    sinal = "-" if valor < 0 else ""
    inteiro, _, decimal = f"{abs(valor):.2f}".partition(".")
    grupos = []
    while len(inteiro) > 3:
        grupos.insert(0, inteiro[-3:])
        inteiro = inteiro[:-3]
    grupos.insert(0, inteiro)
    return f"{sinal}R$ {'.'.join(grupos)},{decimal}"


def normalizar_texto(texto: str) -> str:
    """Minúsculas, sem acento e sem espaços repetidos. Usado para comparar títulos."""
    sem_acento = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", sem_acento).strip().lower()


def pct(valor: Decimal | float | str) -> Decimal:
    """Aceita 16, '16%', 0.16 ou Decimal e devolve a fração (0.16)."""
    if isinstance(valor, str):
        valor = valor.replace("%", "").replace(",", ".").strip()
    d = Decimal(str(valor))
    return d / 100 if d > 1 else d
