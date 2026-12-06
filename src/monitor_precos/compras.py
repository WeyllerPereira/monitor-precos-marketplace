"""Relatório para o setor de Compras: vale vender abaixo do custo para girar o estoque?

Produto parado não é dinheiro guardado: é custo. Capital empatado, espaço no depósito e
o risco de o produto ficar velho (lançamento de modelo novo, queda de preço do fabricante).
Por isso, às vezes, vender com prejuízo pequeno agora sai mais barato do que segurar.

Regra usada, simples de explicar numa reunião:
    custo de segurar = custo do produto × custo mensal de estoque parado × meses que ele
                       ainda deve ficar parado se eu não baixar o preço
    prejuízo menor que o custo de segurar   -> sugerir liberar
    parado há mais dias que o limite         -> sugerir liberar
    nos outros casos                         -> segurar
A decisão final é do Compras: a planilha traz uma coluna vazia "Liberado?" para isso.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

import pandas as pd

from .modelos import Analise, Decisao
from .utils import CENTAVO, formatar_brl, pct


@dataclass(frozen=True)
class RegrasCompras:
    margem_minima: Decimal = Decimal("0.04")
    custo_parado_mensal: Decimal = Decimal("0.03")   # capital + armazenagem + obsolescência, ao mês
    meses_sem_vender: int = 3                         # quanto tempo o produto fica parado se eu não cobrir
    dias_parado_limite: int = 120

    @classmethod
    def de_dict(cls, d: dict, margem_minima: Decimal) -> "RegrasCompras":
        return cls(
            margem_minima=margem_minima,
            custo_parado_mensal=pct(d.get("custo_parado_mensal", 3)),
            meses_sem_vender=int(d.get("meses_sem_vender", 3)),
            dias_parado_limite=int(d.get("dias_parado_limite", 120)),
        )


VENDER, MARGEM_BAIXA, LIBERAR, SEGURAR, SEM_DADO = (
    "Vender", "Cobrir com margem baixa", "Liberar com prejuízo", "Segurar", "Sem concorrente",
)


def sugerir(analise: Analise, regras: RegrasCompras) -> tuple[str, str, Decimal | None]:
    """Devolve (sugestão, motivo, custo de segurar por unidade)."""
    p = analise.produto
    custo_segurar = (p.custo * regras.custo_parado_mensal * regras.meses_sem_vender).quantize(CENTAVO, ROUND_HALF_UP)

    if analise.decisao == Decisao.SEM_CONCORRENTE or analise.lucro_para_cobrir is None:
        return SEM_DADO, "Nenhum concorrente válido para comparar.", None
    if analise.decisao == Decisao.JA_SOU_O_MENOR or analise.margem_para_cobrir >= regras.margem_minima:
        return VENDER, "Cobre o menor preço com a margem mínima.", None

    lucro = analise.lucro_para_cobrir
    if lucro >= 0:
        return MARGEM_BAIXA, "Cobre sem prejuízo, mas abaixo da margem mínima.", custo_segurar

    prejuizo = -lucro
    if p.dias_em_estoque is not None and p.dias_em_estoque >= regras.dias_parado_limite:
        return LIBERAR, f"Parado há {p.dias_em_estoque} dias (limite {regras.dias_parado_limite}).", custo_segurar
    if prejuizo <= custo_segurar:
        return (
            LIBERAR,
            f"Prejuízo de {formatar_brl(prejuizo)} por unidade é menor que os {formatar_brl(custo_segurar)} de segurar "
            f"{regras.meses_sem_vender} meses.",
            custo_segurar,
        )
    return (
        SEGURAR,
        f"Prejuízo de {formatar_brl(prejuizo)} por unidade passa do custo de segurar ({formatar_brl(custo_segurar)}).",
        custo_segurar,
    )


def tabela_compras(analises: list[Analise], regras: RegrasCompras) -> pd.DataFrame:
    """Uma linha por produto em estoque, ordenada pelo capital parado (o que mais pesa primeiro)."""
    linhas = []
    for a in analises:
        p = a.produto
        sugestao, motivo, custo_segurar = sugerir(a, regras)
        lucro = a.lucro_para_cobrir
        linhas.append({
            "SKU": p.sku,
            "Produto": p.nome,
            "Estoque": p.estoque,
            "Dias em estoque": p.dias_em_estoque,
            "Custo": float(p.custo),
            "Capital parado": float(p.custo * p.estoque),
            "Menor concorrente": float(a.menor_concorrente.preco) if a.menor_concorrente else None,
            "Loja concorrente": a.menor_concorrente.loja if a.menor_concorrente else "",
            "Desconto aplicado": float(a.desconto_aplicado) if a.desconto_aplicado is not None else None,
            "Preço para cobrir": float(a.preco_para_cobrir) if a.preco_para_cobrir is not None else None,
            "Lucro unitário": float(lucro) if lucro is not None else None,
            "Margem": float(a.margem_para_cobrir) if a.margem_para_cobrir is not None else None,
            "Resultado no estoque": float(lucro * p.estoque) if lucro is not None else None,
            "Custo de segurar (un.)": float(custo_segurar) if custo_segurar is not None else None,
            "Sugestão": sugestao,
            "Motivo": motivo,
            "Liberado? (Compras)": "",
        })
    df = pd.DataFrame(linhas)
    return df.sort_values("Capital parado", ascending=False, ignore_index=True) if not df.empty else df


def ranking_concorrentes(analises: list[Analise]) -> pd.DataFrame:
    """Quem mais tira venda de mim: em quantos produtos a loja é a mais barata e quanto estoque isso trava."""
    dados: dict[str, dict] = defaultdict(lambda: {"aparece": 0, "menor": 0, "estoque": 0, "capital": Decimal("0"), "dif": []})
    for a in analises:
        for loja in {o.loja for o in a.concorrentes}:
            dados[loja]["aparece"] += 1
        m = a.menor_concorrente
        if m and a.decisao != Decisao.JA_SOU_O_MENOR:
            d = dados[m.loja]
            d["menor"] += 1
            d["estoque"] += a.produto.estoque
            d["capital"] += a.produto.custo * a.produto.estoque
            if a.meu_preco_atual:
                d["dif"].append((a.meu_preco_atual - m.preco) / a.meu_preco_atual)
    linhas = [
        {
            "Loja": loja,
            "Produtos em que aparece": d["aparece"],
            "Produtos em que é a mais barata": d["menor"],
            "Meu estoque nesses produtos": d["estoque"],
            "Capital parado nesses produtos": float(d["capital"]),
            "Quanto está abaixo de mim (média)": float(sum(d["dif"]) / len(d["dif"])) if d["dif"] else None,
        }
        for loja, d in dados.items()
    ]
    df = pd.DataFrame(linhas)
    if df.empty:
        return df
    return df.sort_values(
        ["Produtos em que é a mais barata", "Capital parado nesses produtos"], ascending=False, ignore_index=True
    )
