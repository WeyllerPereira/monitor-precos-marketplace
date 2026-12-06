from decimal import Decimal as D
from pathlib import Path

import pandas as pd

from monitor_precos.adaptadores import criar_adaptador
from monitor_precos.cli import main
from monitor_precos.modelos import Oferta, Produto
from monitor_precos.pipeline import carregar_produtos, filtrar_ofertas

RAIZ = Path(__file__).resolve().parents[1]
CONFIG_ADAPTADOR = {
    "tipo": "seletores",
    "item": "li.oferta",
    "titulo": ".oferta__titulo",
    "preco": ".oferta__preco",
    "loja": "[data-loja]",
    "link": "a.oferta__link@href",
}


def test_adaptador_extrai_ofertas_do_html():
    html = (RAIZ / "tests/fixtures/busca_fone.html").read_text(encoding="utf-8")
    ofertas = criar_adaptador(CONFIG_ADAPTADOR).extrair_ofertas(html, "https://comparador.exemplo/busca")
    assert len(ofertas) >= 5
    assert all(o.preco > 0 for o in ofertas)
    assert all(o.url.startswith("https://comparador.exemplo/oferta/") for o in ofertas)
    assert any(o.loja == "Loja Exemplo" for o in ofertas)


def test_adaptador_json_ld():
    html = """<script type="application/ld+json">
    {"@type": "Product", "name": "Fone X", "offers": {"@type": "AggregateOffer", "offers": [
      {"price": "99.90", "seller": {"name": "Loja A"}, "url": "/a"},
      {"price": "95.00", "seller": {"name": "Loja B"}, "url": "/b"}]}}
    </script>"""
    ofertas = criar_adaptador({**CONFIG_ADAPTADOR, "usar_json_ld": True}).extrair_ofertas(html, "https://x.com")
    assert [o.preco for o in ofertas] == [D("99.90"), D("95.00")]
    assert ofertas[1].loja == "Loja B"


def test_filtro_descarta_acessorio_e_usado():
    p = Produto("S1", "Galaxy A15 128GB", D("800"), "", termos_obrigatorios=("galaxy a15", "128"))
    ofertas = [
        Oferta("A", "Smartphone Samsung Galaxy A15 128GB", D("1000")),
        Oferta("B", "Capa para Galaxy A15 128GB", D("30")),
        Oferta("C", "Galaxy A15 128GB Usado", D("700")),
        Oferta("D", "Galaxy A15 64GB", D("900")),
    ]
    assert [o.loja for o in filtrar_ofertas(p, ofertas)] == ["A"]


def test_carregar_produtos_ignora_sem_estoque():
    produtos = carregar_produtos(RAIZ / "exemplo/produtos.csv")
    skus = {p.sku for p in produtos}
    assert "RT-012" not in skus
    assert len(produtos) == 11
    assert all(Path(p.url_busca).exists() for p in produtos)


def test_execucao_completa_gera_excel(tmp_path, monkeypatch):
    monkeypatch.chdir(RAIZ)
    saida = tmp_path / "precos.xlsx"
    codigo = main(["--config", "exemplo/config.yaml", "--produtos", "exemplo/produtos.csv", "--saida", str(saida)])
    assert codigo == 0
    df = pd.read_excel(saida, sheet_name="Precificação")
    assert len(df) == 11
    assert set(df["Decisão"]) <= {"Cobrir preço", "Já sou o menor", "Negociar comissão", "Não cobrir", "Sem concorrente"}
    assert "Resumo" in pd.ExcelFile(saida).sheet_names
