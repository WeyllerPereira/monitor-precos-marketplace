from __future__ import annotations

from abc import ABC, abstractmethod

from ..modelos import Oferta


class Adaptador(ABC):
    def __init__(self, config: dict) -> None:
        self.config = config

    @abstractmethod
    def extrair_ofertas(self, html: str, url: str = "") -> list[Oferta]:
        """Lê o HTML da página de busca e devolve as ofertas encontradas."""
