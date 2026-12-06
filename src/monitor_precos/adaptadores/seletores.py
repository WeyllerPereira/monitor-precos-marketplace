from __future__ import annotations

import json
import logging
from urllib.parse import urljoin

from bs4 import BeautifulSoup, Tag

from ..modelos import Oferta
from ..utils import parse_preco_br
from .base import Adaptador

log = logging.getLogger(__name__)


class AdaptadorSeletores(Adaptador):
    """Extrai ofertas usando seletores CSS do config.

    Exemplo de config:
        tipo: seletores
        item: "li.oferta"
        titulo: ".oferta__titulo"
        preco: ".oferta__preco"
        loja: ".oferta__loja"          # ou atributo: "[data-loja]"
        link: "a.oferta__link@href"    # @atributo lê um atributo do elemento
        usar_json_ld: true              # tenta schema.org/Offer antes do HTML
    """

    def extrair_ofertas(self, html: str, url: str = "") -> list[Oferta]:
        sopa = BeautifulSoup(html, "html.parser")
        ofertas: list[Oferta] = []

        if self.config.get("usar_json_ld"):
            ofertas = self._json_ld(sopa, url)
            if ofertas:
                return ofertas

        for item in sopa.select(self.config["item"]):
            titulo = self._ler(item, self.config.get("titulo"))
            preco = parse_preco_br(self._ler(item, self.config.get("preco")))
            loja = self._ler(item, self.config.get("loja")) or "desconhecida"
            link = self._ler(item, self.config.get("link")) or ""
            if preco is None or not titulo:
                log.debug("item ignorado (sem preço ou título)")
                continue
            ofertas.append(Oferta(loja=loja.strip(), titulo=titulo.strip(), preco=preco, url=urljoin(url, link)))
        return ofertas

    @staticmethod
    def _ler(item: Tag, seletor: str | None) -> str | None:
        if not seletor:
            return None
        atributo = None
        if "@" in seletor:
            seletor, atributo = seletor.rsplit("@", 1)
        if seletor.startswith("[") and seletor.endswith("]") and atributo is None:
            # "[data-loja]" lê o atributo do próprio item
            nome = seletor[1:-1]
            return item.get(nome)
        alvo = item.select_one(seletor) if seletor else item
        if alvo is None:
            return None
        if atributo:
            return alvo.get(atributo)
        return alvo.get_text(" ", strip=True)

    @staticmethod
    def _json_ld(sopa: BeautifulSoup, url: str) -> list[Oferta]:
        ofertas: list[Oferta] = []
        for bloco in sopa.find_all("script", type="application/ld+json"):
            try:
                dados = json.loads(bloco.string or "")
            except json.JSONDecodeError:
                continue
            for d in dados if isinstance(dados, list) else [dados]:
                nome = d.get("name", "")
                ofs = d.get("offers", {})
                for o in ofs.get("offers", [ofs]) if isinstance(ofs, dict) else ofs:
                    preco = parse_preco_br(o.get("price"))
                    if preco is None:
                        continue
                    vendedor = (o.get("seller") or {}).get("name", "desconhecida")
                    ofertas.append(Oferta(vendedor, nome, preco, urljoin(url, o.get("url", ""))))
        return ofertas
