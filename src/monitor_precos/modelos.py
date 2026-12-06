"""Estruturas de dados usadas em todo o pipeline."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from enum import Enum


@dataclass(frozen=True)
class Produto:
    """Produto em estoque que eu quero manter com o menor preço."""

    sku: str
    nome: str
    custo: Decimal
    url_busca: str
    estoque: int = 0
    termos_obrigatorios: tuple[str, ...] = ()


@dataclass(frozen=True)
class Oferta:
    """Uma oferta encontrada no comparador ou marketplace."""

    loja: str
    titulo: str
    preco: Decimal
    url: str = ""


class Decisao(str, Enum):
    COBRIR = "cobrir"  # dá para bater o menor preço mantendo a margem mínima
    JA_SOU_O_MENOR = "ja_sou_o_menor"
    NEGOCIAR_COMISSAO = "negociar_comissao"  # só cobre com comissão menor
    NAO_COBRIR = "nao_cobrir"  # nem com comissão zero fecha a conta
    SEM_CONCORRENTE = "sem_concorrente"


@dataclass
class Analise:
    """Resultado da precificação de um produto."""

    produto: Produto
    menor_concorrente: Oferta | None
    meu_preco_atual: Decimal | None
    preco_sugerido: Decimal | None
    lucro_no_sugerido: Decimal | None
    margem_no_sugerido: Decimal | None
    preco_minimo_viavel: Decimal
    comissao_necessaria: Decimal | None
    decisao: Decisao
    ofertas_consideradas: int = 0
    observacoes: list[str] = field(default_factory=list)
