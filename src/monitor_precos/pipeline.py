"""Junta coleta, filtragem e precificação: produto por produto, devolve a análise."""

from __future__ import annotations

import csv
import logging
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from .adaptadores import Adaptador
from .coleta import Coletor
from .modelos import Analise, Oferta, Produto
from .precificacao import RegrasCanal, analisar
from .utils import normalizar_texto, parse_preco_br

log = logging.getLogger(__name__)


def _ler_linhas(caminho: Path) -> list[dict]:
    """Lê a exportação do ERP: Excel (.xlsx) ou CSV separado por ; ou ,."""
    if caminho.suffix.lower() in (".xlsx", ".xls"):
        import pandas as pd

        return pd.read_excel(caminho, dtype=str).fillna("").to_dict("records")
    texto = caminho.read_text(encoding="utf-8-sig")
    dialeto = csv.Sniffer().sniff(texto.splitlines()[0], delimiters=";,")
    return list(csv.DictReader(texto.splitlines(), dialect=dialeto))


def _inteiro(valor) -> int:
    texto = str(valor or "").strip().replace(".", "").replace(",", ".")
    return int(float(texto)) if texto else 0


def carregar_produtos(caminho: str | Path, base: Path | None = None) -> list[Produto]:
    """Lê o estoque. Colunas: sku, nome, url_busca, estoque; opcionais: custo, termos, dias_em_estoque.

    Sem a coluna custo (ou com ela vazia), o custo vem da calculadora (`custos.py`).
    Produto com estoque zero fica de fora: não adianta brigar por preço do que não tenho.
    """
    caminho = Path(caminho)
    base = base or caminho.parent
    produtos = []
    for linha in _ler_linhas(caminho):
        estoque = _inteiro(linha.get("estoque"))
        if estoque <= 0:
            continue
        url = str(linha["url_busca"]).strip()
        if not url.startswith(("http://", "https://", "file:")):
            url = str((base / url).resolve())
        termos = tuple(t.strip() for t in str(linha.get("termos") or "").split("|") if t.strip())
        dias = str(linha.get("dias_em_estoque") or "").strip()
        produtos.append(
            Produto(
                sku=str(linha["sku"]).strip(),
                nome=str(linha["nome"]).strip(),
                custo=parse_preco_br(linha.get("custo")) or Decimal("0"),
                url_busca=url,
                estoque=estoque,
                termos_obrigatorios=termos,
                dias_em_estoque=_inteiro(dias) if dias else None,
            )
        )
    return produtos


def filtrar_ofertas(produto: Produto, ofertas: list[Oferta]) -> list[Oferta]:
    """Descarta anúncios que não são o mesmo produto (acessório, kit, modelo diferente).

    Regra simples e explicável: o título precisa conter todos os termos obrigatórios
    e não pode conter termos de exclusão comuns.
    """
    exclusao = ("capa", "pelicula", "usado", "recondicionado", "kit ", "suporte para")
    termos = [normalizar_texto(t) for t in produto.termos_obrigatorios]
    validas = []
    for o in ofertas:
        t = normalizar_texto(o.titulo)
        if any(x in t for x in exclusao):
            continue
        if all(term in t for term in termos):
            validas.append(o)
    return validas


@dataclass
class Monitor:
    coletor: Coletor
    adaptador: Adaptador
    regras: RegrasCanal
    minha_loja: str | None = None

    def analisar_produto(self, produto: Produto) -> Analise:
        html = self.coletor.obter_html(produto.url_busca)
        todas = self.adaptador.extrair_ofertas(html, produto.url_busca)
        validas = filtrar_ofertas(produto, todas)
        if len(validas) < len(todas):
            log.info("%s: %d de %d ofertas descartadas no filtro", produto.sku, len(todas) - len(validas), len(todas))
        analise = analisar(produto, validas, self.regras, self.minha_loja)
        analise.ofertas_consideradas = len(validas)
        return analise

    def executar(self, produtos: list[Produto]) -> list[Analise]:
        resultados = []
        for i, produto in enumerate(produtos, 1):
            try:
                resultados.append(self.analisar_produto(produto))
                log.info("[%d/%d] %s ok", i, len(produtos), produto.sku)
            except Exception as erro:  # um produto com erro não derruba a rodada inteira
                log.error("[%d/%d] %s falhou: %s", i, len(produtos), produto.sku, erro)
        return resultados
