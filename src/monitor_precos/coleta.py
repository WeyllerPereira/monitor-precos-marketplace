"""Coleta de páginas com sessão reaproveitada, novas tentativas, intervalo entre requisições e cache."""

from __future__ import annotations

import hashlib
import logging
import random
import time
from pathlib import Path
from urllib.parse import unquote, urlparse

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

log = logging.getLogger(__name__)

AGENTES = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:121.0) Gecko/20100101 Firefox/121.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 13_5) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15",
]


class Coletor:
    """Baixa HTML de URLs http(s) ou lê arquivos locais (file:// ou caminho), útil para testes."""

    def __init__(
        self,
        intervalo: tuple[float, float] = (1.5, 3.5),
        timeout: float = 20,
        tentativas: int = 3,
        pasta_cache: str | Path | None = None,
        validade_cache_s: int = 6 * 3600,
    ) -> None:
        self.intervalo = intervalo
        self.timeout = timeout
        self.pasta_cache = Path(pasta_cache) if pasta_cache else None
        self.validade_cache_s = validade_cache_s
        self._ultimo_pedido = 0.0
        self.sessao = requests.Session()
        retry = Retry(
            total=tentativas,
            backoff_factor=1.5,
            status_forcelist=(429, 500, 502, 503, 504),
            allowed_methods=("GET",),
            respect_retry_after_header=True,
        )
        self.sessao.mount("https://", HTTPAdapter(max_retries=retry))
        self.sessao.mount("http://", HTTPAdapter(max_retries=retry))
        self.sessao.headers.update({"Accept-Language": "pt-BR,pt;q=0.9"})
        if self.pasta_cache:
            self.pasta_cache.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------ cache
    def _caminho_cache(self, url: str) -> Path | None:
        if not self.pasta_cache:
            return None
        return self.pasta_cache / (hashlib.sha1(url.encode()).hexdigest() + ".html")

    def _ler_cache(self, url: str) -> str | None:
        caminho = self._caminho_cache(url)
        if caminho and caminho.exists() and time.time() - caminho.stat().st_mtime < self.validade_cache_s:
            log.debug("cache: %s", url)
            return caminho.read_text(encoding="utf-8")
        return None

    def _gravar_cache(self, url: str, html: str) -> None:
        caminho = self._caminho_cache(url)
        if caminho:
            caminho.write_text(html, encoding="utf-8")

    # ------------------------------------------------------------------ coleta
    def _esperar_vez(self) -> None:
        espera = random.uniform(*self.intervalo) - (time.monotonic() - self._ultimo_pedido)
        if espera > 0:
            time.sleep(espera)
        self._ultimo_pedido = time.monotonic()

    def obter_html(self, url: str) -> str:
        local = _caminho_local(url)
        if local is not None:
            return local.read_text(encoding="utf-8")

        em_cache = self._ler_cache(url)
        if em_cache is not None:
            return em_cache

        self._esperar_vez()
        self.sessao.headers["User-Agent"] = random.choice(AGENTES)
        resposta = self.sessao.get(url, timeout=self.timeout)
        resposta.raise_for_status()
        resposta.encoding = resposta.encoding or resposta.apparent_encoding
        html = resposta.text
        self._gravar_cache(url, html)
        return html


def _caminho_local(url: str) -> Path | None:
    """Devolve o caminho se a URL apontar para um arquivo local; None se for http(s)."""
    parsed = urlparse(url)
    if parsed.scheme in ("http", "https"):
        return None
    if parsed.scheme == "file":
        caminho = unquote(parsed.path)
        if len(caminho) > 2 and caminho[0] == "/" and caminho[2] == ":":  # /C:/... no Windows
            caminho = caminho[1:]
        return Path(caminho)
    return Path(url)
