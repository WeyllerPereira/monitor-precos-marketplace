"""Adaptadores transformam o HTML de cada site numa lista de ofertas.

Cada site tem um layout diferente. Em vez de um scraper por site, uso um adaptador
genérico guiado por seletores CSS definidos no config.yaml. Para um site novo
basta registrar outra classe em REGISTRO.
"""

from .base import Adaptador
from .seletores import AdaptadorSeletores

REGISTRO: dict[str, type[Adaptador]] = {
    "seletores": AdaptadorSeletores,
}


def criar_adaptador(config: dict) -> Adaptador:
    tipo = config.get("tipo", "seletores")
    if tipo not in REGISTRO:
        raise ValueError(f"Adaptador desconhecido: {tipo}. Opções: {', '.join(REGISTRO)}")
    return REGISTRO[tipo](config)


__all__ = ["Adaptador", "AdaptadorSeletores", "criar_adaptador", "REGISTRO"]
