"""De onde vem o custo de cada SKU.

Na operação original, o estoque saía do ERP sem o custo. Um segundo script jogava cada SKU
na calculadora de preços da empresa (uma planilha no Google Sheets) e lia o custo calculado
de volta. Aqui isso virou uma interface com duas implementações:

- `TabelaCustos`: arquivo CSV/Excel com a composição do custo (usado nos exemplos e testes);
- `CalculadoraSheets`: escreve o SKU numa célula da calculadora e lê a célula do custo.
"""

from __future__ import annotations

import csv
import logging
from dataclasses import dataclass, field, replace
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Protocol

from .modelos import Produto
from .utils import CENTAVO, parse_preco_br, pct

log = logging.getLogger(__name__)


class FonteCusto(Protocol):
    def custo(self, sku: str) -> Decimal | None: ...


@dataclass
class TabelaCustos:
    """custo = custo_compra × (1 + IPI) + frete de entrada + outros (por unidade)."""

    custos: dict[str, Decimal] = field(default_factory=dict)

    @classmethod
    def de_arquivo(cls, caminho: str | Path) -> "TabelaCustos":
        caminho = Path(caminho)
        if caminho.suffix.lower() in (".xlsx", ".xls"):
            import pandas as pd

            linhas = pd.read_excel(caminho, dtype=str).fillna("").to_dict("records")
        else:
            texto = caminho.read_text(encoding="utf-8-sig")
            dialeto = csv.Sniffer().sniff(texto.splitlines()[0], delimiters=";,")
            linhas = list(csv.DictReader(texto.splitlines(), dialect=dialeto))
        tabela = cls()
        for linha in linhas:
            compra = parse_preco_br(linha.get("custo_compra"))
            if compra is None:
                log.warning("SKU %s sem custo de compra na tabela", linha.get("sku"))
                continue
            ipi = pct(linha.get("ipi") or 0)
            frete = parse_preco_br(linha.get("frete_entrada")) or Decimal("0")
            outros = parse_preco_br(linha.get("outros")) or Decimal("0")
            total = (compra * (1 + ipi) + frete + outros).quantize(CENTAVO, ROUND_HALF_UP)
            tabela.custos[str(linha["sku"]).strip().upper()] = total
        return tabela

    def custo(self, sku: str) -> Decimal | None:
        return self.custos.get(sku.strip().upper())


@dataclass
class CalculadoraSheets:
    """Usa a calculadora da empresa no Google Sheets como caixa-preta.

    `aba` é um worksheet do gspread (ou qualquer objeto com update_acell e acell).
    A fórmula do custo continua na planilha, mantida pelo setor de Compras: o código não
    precisa saber como o custo é composto, só onde escrever o SKU e onde ler o resultado.
    """

    aba: object
    celula_sku: str = "B2"
    celula_custo: str = "B10"
    _cache: dict[str, Decimal | None] = field(default_factory=dict, repr=False)

    @classmethod
    def conectar(cls, id_planilha: str, aba: str, credenciais: str, **celulas) -> "CalculadoraSheets":
        try:
            import gspread
        except ImportError as erro:
            raise RuntimeError("Instale o extra: pip install 'monitor-precos[sheets]'") from erro
        planilha = gspread.service_account(filename=credenciais).open_by_key(id_planilha)
        return cls(planilha.worksheet(aba), **celulas)

    def custo(self, sku: str) -> Decimal | None:
        if sku not in self._cache:
            self.aba.update_acell(self.celula_sku, sku)
            valor = self.aba.acell(self.celula_custo, value_render_option="UNFORMATTED_VALUE").value
            self._cache[sku] = parse_preco_br(valor) if valor not in (None, "", "#N/A") else None
        return self._cache[sku]


def aplicar_custos(produtos: list[Produto], fonte: FonteCusto | None) -> tuple[list[Produto], list[Produto]]:
    """Completa o custo de quem veio sem custo. Devolve (com custo, sem custo).

    Produto sem custo não pode ser precificado: vai para a lista de pendências, não para o relatório.
    """
    prontos, sem_custo = [], []
    for p in produtos:
        if p.custo > 0:
            prontos.append(p)
            continue
        custo = fonte.custo(p.sku) if fonte else None
        if custo is None or custo <= 0:
            sem_custo.append(p)
        else:
            prontos.append(replace(p, custo=custo))
    if sem_custo:
        log.warning("%d SKU(s) sem custo, fora da análise: %s", len(sem_custo), ", ".join(p.sku for p in sem_custo))
    return prontos, sem_custo
