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


def carregar_produtos(caminho: str | Path, base: Path | None = None) -> list[Produto]:
    """Lê o CSV de estoque (separador ; ou ,). Colunas: sku, nome, custo, url_busca, estoque, termos."""
    caminho = Path(caminho)
    base = base or caminho.parent
    texto = caminho.read_text(encoding="utf-8-sig")
    dialeto = csv.Sniffer().sniff(texto.splitlines()[0], delimiters=";,")
    produtos = []
    for linha in csv.DictReader(texto.splitlines(), dialect=dialeto):
        if int(linha.get("estoque") or 0) <= 0:
            continue  # só monitoro o que tenho para vender
        url = linha["url_busca"].strip()
        if not url.startswith(("http://", "https://", "file:")):
            url = str((base / url).resolve())
        termos = tuple(t.strip() for t in (linha.get("termos") or "").split("|") if t.strip())
        produtos.append(
            Produto(
                sku=linha["sku"].strip(),
                nome=linha["nome"].strip(),
                custo=parse_preco_br(linha["custo"]) or Decimal("0"),
                url_busca=url,
                estoque=int(linha.get("estoque") or 0),
                termos_obrigatorios=termos,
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
