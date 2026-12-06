"""Calculadora de margem por canal.

Reproduz a lógica da planilha de precificação que eu usava: para cada preço de venda,
quanto sobra depois de comissão, taxa fixa, frete e imposto. A partir daí decide se vale
cobrir o menor preço concorrente ou se é caso de negociar comissão com o marketplace.

Fórmula do lucro em um preço P:
    lucro = P * (1 - comissao - imposto) - taxa_fixa - frete - custo
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal

from .modelos import Analise, Decisao, Oferta, Produto
from .utils import CENTAVO, pct


@dataclass(frozen=True)
class RegrasCanal:
    nome: str
    comissao: Decimal  # fração: 0.16 = 16%
    imposto: Decimal
    taxa_fixa: Decimal = Decimal("0")
    frete: Decimal = Decimal("0")
    margem_minima: Decimal = Decimal("0.05")
    passo_abaixo: Decimal = Decimal("0.10")  # quanto fico abaixo do concorrente
    comissao_minima_negociavel: Decimal = Decimal("0.08")

    @classmethod
    def de_dict(cls, nome: str, d: dict) -> "RegrasCanal":
        return cls(
            nome=nome,
            comissao=pct(d["comissao"]),
            imposto=pct(d.get("imposto", 0)),
            taxa_fixa=Decimal(str(d.get("taxa_fixa", 0))),
            frete=Decimal(str(d.get("frete", 0))),
            margem_minima=pct(d.get("margem_minima", 5)),
            passo_abaixo=Decimal(str(d.get("passo_abaixo", "0.10"))),
            comissao_minima_negociavel=pct(d.get("comissao_minima_negociavel", 8)),
        )


def lucro_no_preco(preco: Decimal, custo: Decimal, regras: RegrasCanal, comissao: Decimal | None = None) -> Decimal:
    c = regras.comissao if comissao is None else comissao
    lucro = preco * (1 - c - regras.imposto) - regras.taxa_fixa - regras.frete - custo
    return lucro.quantize(CENTAVO, ROUND_HALF_UP)


def margem_no_preco(preco: Decimal, custo: Decimal, regras: RegrasCanal, comissao: Decimal | None = None) -> Decimal:
    """Margem líquida sobre o preço de venda (fração)."""
    if preco <= 0:
        return Decimal("-1")
    return (lucro_no_preco(preco, custo, regras, comissao) / preco).quantize(Decimal("0.0001"))


def preco_minimo(custo: Decimal, regras: RegrasCanal, margem: Decimal | None = None) -> Decimal:
    """Menor preço que entrega a margem pedida (arredondado para cima no centavo)."""
    m = regras.margem_minima if margem is None else margem
    divisor = 1 - regras.comissao - regras.imposto - m
    if divisor <= 0:
        raise ValueError(f"Canal {regras.nome}: comissão + imposto + margem passam de 100%.")
    bruto = (custo + regras.taxa_fixa + regras.frete) / divisor
    return bruto.quantize(CENTAVO, ROUND_CEILING)


def comissao_para_empatar(preco: Decimal, custo: Decimal, regras: RegrasCanal) -> Decimal:
    """Comissão máxima que ainda deixa a margem mínima no preço informado.

    Resolve para c:  P * (1 - c - imposto) - taxa - frete - custo = margem * P
    """
    c = 1 - regras.imposto - regras.margem_minima - (custo + regras.taxa_fixa + regras.frete) / preco
    return c.quantize(Decimal("0.0001"))


def analisar(
    produto: Produto,
    ofertas: list[Oferta],
    regras: RegrasCanal,
    minha_loja: str | None = None,
) -> Analise:
    """Decide o preço de um produto a partir das ofertas coletadas."""
    minha_loja_n = (minha_loja or "").strip().lower()
    minhas = [o for o in ofertas if minha_loja_n and o.loja.strip().lower() == minha_loja_n]
    concorrentes = [o for o in ofertas if o not in minhas and o.preco > 0]
    meu_preco = min((o.preco for o in minhas), default=None)
    piso = preco_minimo(produto.custo, regras)
    obs: list[str] = []

    if not concorrentes:
        return Analise(
            produto=produto,
            menor_concorrente=None,
            meu_preco_atual=meu_preco,
            preco_sugerido=meu_preco or piso,
            lucro_no_sugerido=lucro_no_preco(meu_preco or piso, produto.custo, regras),
            margem_no_sugerido=margem_no_preco(meu_preco or piso, produto.custo, regras),
            preco_minimo_viavel=piso,
            comissao_necessaria=None,
            decisao=Decisao.SEM_CONCORRENTE,
            ofertas_consideradas=len(ofertas),
            observacoes=["Nenhum concorrente encontrado."],
        )

    menor = min(concorrentes, key=lambda o: o.preco)

    if meu_preco is not None and meu_preco < menor.preco:
        decisao = Decisao.JA_SOU_O_MENOR
        sugerido = meu_preco
        # Se estou muito abaixo, devolvo dinheiro na mesa: subo até ficar um passo abaixo.
        teto = menor.preco - regras.passo_abaixo
        if teto > meu_preco:
            sugerido = teto
            obs.append(f"Dá para subir {teto - meu_preco} e continuar o mais barato.")
        comissao_nec = None
    else:
        alvo = (menor.preco - regras.passo_abaixo).quantize(CENTAVO)
        if alvo >= piso:
            decisao, sugerido, comissao_nec = Decisao.COBRIR, alvo, None
        else:
            comissao_nec = comissao_para_empatar(alvo, produto.custo, regras)
            if comissao_nec >= regras.comissao_minima_negociavel:
                decisao, sugerido = Decisao.NEGOCIAR_COMISSAO, alvo
                obs.append(
                    f"Cobre o menor preço se a comissão cair de {regras.comissao:.0%} para {comissao_nec:.2%}."
                )
            else:
                decisao, sugerido = Decisao.NAO_COBRIR, piso
                obs.append("Nem com comissão negociada fecha a margem mínima. Mantenho o piso.")

    return Analise(
        produto=produto,
        menor_concorrente=menor,
        meu_preco_atual=meu_preco,
        preco_sugerido=sugerido,
        lucro_no_sugerido=lucro_no_preco(sugerido, produto.custo, regras),
        margem_no_sugerido=margem_no_preco(sugerido, produto.custo, regras),
        preco_minimo_viavel=piso,
        comissao_necessaria=comissao_nec,
        decisao=decisao,
        ofertas_consideradas=len(ofertas),
        observacoes=obs,
    )
