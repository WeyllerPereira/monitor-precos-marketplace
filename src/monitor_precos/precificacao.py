"""Calculadora de margem por canal.

Reproduz a lógica da planilha de precificação que eu usava: para cada preço de venda,
quanto sobra depois de comissão, taxa fixa, frete e imposto. A partir daí decide se vale
cobrir o menor preço concorrente ou se é caso de negociar comissão com o marketplace.

Fórmula do lucro em um preço P:
    lucro = P * (1 - comissao - imposto) - taxa_fixa - frete - custo

Quanto ficar abaixo do concorrente depende da faixa de preço dele (regra que eu usava):
    até R$ 99,99         -> R$ 1,50 abaixo
    R$ 100 a R$ 399,99   -> R$ 3,00 abaixo
    R$ 400 ou mais       -> R$ 5,00 abaixo
A regra original tinha dois furos, corrigidos aqui: as faixas se sobrepunham entre
R$ 400 e R$ 499 e um preço como R$ 99,50 não caía em nenhuma. Além disso, o desconto
nunca passa de `desconto_maximo` do preço (R$ 1,50 num produto de R$ 12 seria 12,5%).
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass
from decimal import ROUND_CEILING, ROUND_DOWN, ROUND_HALF_UP, Decimal

from .modelos import Analise, Decisao, Oferta, Produto
from .utils import CENTAVO, formatar_brl, pct


@dataclass(frozen=True)
class FaixaDesconto:
    """Concorrente com preço até `ate` (inclusive): fico `abaixo` reais abaixo. `ate=None` = sem limite."""

    ate: Decimal | None
    abaixo: Decimal


FAIXAS_PADRAO = (
    FaixaDesconto(Decimal("99.99"), Decimal("1.50")),
    FaixaDesconto(Decimal("399.99"), Decimal("3.00")),
    FaixaDesconto(None, Decimal("5.00")),
)


def validar_faixas(faixas: tuple[FaixaDesconto, ...]) -> None:
    """Garante que toda faixa de preço tem regra: limites crescentes e a última sem teto."""
    if not faixas:
        raise ValueError("Informe ao menos uma faixa de desconto.")
    if faixas[-1].ate is not None:
        raise ValueError("A última faixa não pode ter teto ('ate'): todo preço precisa de regra.")
    tetos = [f.ate for f in faixas[:-1]]
    if any(t is None for t in tetos):
        raise ValueError("Só a última faixa pode ficar sem teto.")
    if tetos != sorted(set(tetos)):
        raise ValueError("Os tetos das faixas precisam ser crescentes e sem repetição.")
    if any(f.abaixo < 0 for f in faixas):
        raise ValueError("Desconto negativo não faz sentido.")


@dataclass(frozen=True)
class RegrasCanal:
    nome: str
    comissao: Decimal  # fração: 0.16 = 16%
    imposto: Decimal
    taxa_fixa: Decimal = Decimal("0")
    frete: Decimal = Decimal("0")
    margem_minima: Decimal = Decimal("0.05")
    passo_abaixo: Decimal | None = None      # valor fixo abaixo do concorrente (versão 1); se vazio, usa as faixas
    comissao_minima_negociavel: Decimal = Decimal("0.08")
    faixas: tuple[FaixaDesconto, ...] | None = None
    desconto_maximo: Decimal = Decimal("0.05")   # o desconto nunca passa de 5% do preço do concorrente
    limite_suspeita: Decimal = Decimal("0.30")   # oferta 30% abaixo da mediana: provável usado, golpe ou outro modelo

    def __post_init__(self) -> None:
        validar_faixas(self.tabela_faixas)

    @property
    def tabela_faixas(self) -> tuple[FaixaDesconto, ...]:
        if self.faixas:
            return self.faixas
        if self.passo_abaixo is not None:
            return (FaixaDesconto(None, self.passo_abaixo),)
        return FAIXAS_PADRAO

    @classmethod
    def de_dict(cls, nome: str, d: dict) -> "RegrasCanal":
        return cls(
            nome=nome,
            comissao=pct(d["comissao"]),
            imposto=pct(d.get("imposto", 0)),
            taxa_fixa=Decimal(str(d.get("taxa_fixa", 0))),
            frete=Decimal(str(d.get("frete", 0))),
            margem_minima=pct(d.get("margem_minima", 5)),
            passo_abaixo=Decimal(str(d["passo_abaixo"])) if "passo_abaixo" in d else None,
            comissao_minima_negociavel=pct(d.get("comissao_minima_negociavel", 8)),
            faixas=tuple(
                FaixaDesconto(
                    Decimal(str(f["ate"])) if f.get("ate") is not None else None,
                    Decimal(str(f["abaixo"])),
                )
                for f in d["desconto_por_faixa"]
            ) if d.get("desconto_por_faixa") else None,
            desconto_maximo=pct(d.get("desconto_maximo", 5)),
            limite_suspeita=pct(d.get("limite_suspeita", 30)),
        )


def desconto_para(preco_concorrente: Decimal, regras: RegrasCanal) -> Decimal:
    """Quanto ficar abaixo do concorrente, pela faixa de preço dele e limitado a `desconto_maximo`."""
    for faixa in regras.tabela_faixas:
        if faixa.ate is None or preco_concorrente <= faixa.ate:
            desconto = faixa.abaixo
            break
    teto = (preco_concorrente * regras.desconto_maximo).quantize(CENTAVO, ROUND_DOWN)
    return max(min(desconto, teto), CENTAVO)


def separar_suspeitas(ofertas: list[Oferta], limite: Decimal) -> tuple[list[Oferta], list[Oferta]]:
    """Separa ofertas muito abaixo da mediana. Com menos de 3 ofertas não há mediana confiável."""
    if len(ofertas) < 3:
        return ofertas, []
    mediana = Decimal(str(statistics.median(o.preco for o in ofertas)))
    corte = mediana * (1 - limite)
    normais = [o for o in ofertas if o.preco >= corte]
    return normais, [o for o in ofertas if o.preco < corte]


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
    concorrentes, suspeitas = separar_suspeitas(concorrentes, regras.limite_suspeita)
    meu_preco = min((o.preco for o in minhas), default=None)
    piso = preco_minimo(produto.custo, regras)
    obs: list[str] = []
    if suspeitas:
        obs.append(
            "Ignorei oferta(s) muito abaixo das demais: "
            + ", ".join(f"{o.loja} {formatar_brl(o.preco)}" for o in suspeitas)
            + ". Conferir à mão."
        )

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
            observacoes=obs + ["Nenhum concorrente encontrado."],
            ofertas_suspeitas=suspeitas,
        )

    menor = min(concorrentes, key=lambda o: o.preco)
    desconto = desconto_para(menor.preco, regras)
    alvo = (menor.preco - desconto).quantize(CENTAVO)

    if meu_preco is not None and meu_preco < menor.preco:
        decisao = Decisao.JA_SOU_O_MENOR
        sugerido = meu_preco
        # Se estou muito abaixo, devolvo dinheiro na mesa: subo até ficar um passo abaixo.
        teto = alvo
        if teto > meu_preco:
            sugerido = teto
            obs.append(f"Dá para subir {teto - meu_preco} e continuar o mais barato.")
        comissao_nec = None
    else:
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
        desconto_aplicado=desconto,
        preco_para_cobrir=alvo,
        lucro_para_cobrir=lucro_no_preco(alvo, produto.custo, regras),
        margem_para_cobrir=margem_no_preco(alvo, produto.custo, regras),
        concorrentes=concorrentes,
        ofertas_suspeitas=suspeitas,
    )
