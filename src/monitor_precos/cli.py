"""Linha de comando.

    monitor-precos --config exemplo/config.yaml --produtos exemplo/produtos.csv --custos exemplo/custos.csv

O estoque pode vir em .xlsx ou .csv. O custo vem da própria planilha de estoque, de uma tabela
de custos (--custos) ou da calculadora no Google Sheets (bloco `calculadora` no config).
"""

from __future__ import annotations

import argparse
import logging
import sys
from datetime import datetime
from pathlib import Path

import yaml

from . import __version__
from .adaptadores import criar_adaptador
from .coleta import Coletor
from .compras import RegrasCompras, ranking_concorrentes, tabela_compras
from .custos import CalculadoraSheets, TabelaCustos, aplicar_custos
from .pipeline import Monitor, carregar_produtos
from .precificacao import RegrasCanal
from .relatorio import enviar_google_sheets, para_dataframe, resumo, salvar_excel


def montar_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="monitor-precos", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--config", required=True, help="YAML com canal, regras de margem e seletores do site")
    p.add_argument("--produtos", required=True, help="estoque exportado do ERP (.xlsx ou .csv)")
    p.add_argument("--custos", help="tabela de custos por SKU (.xlsx ou .csv), para quem veio sem custo")
    p.add_argument("--saida", help="arquivo .xlsx ou .csv (padrão: saida/precos_AAAAMMDD_HHMM.xlsx)")
    p.add_argument("--sheets", action="store_true", help="também envia para o Google Sheets definido no config")
    p.add_argument("-v", "--verbose", action="store_true")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return p


def main(argv: list[str] | None = None) -> int:
    args = montar_parser().parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)-7s %(message)s",
        datefmt="%H:%M:%S",
    )

    config_path = Path(args.config)
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    canal = config["canal"]
    regras = RegrasCanal.de_dict(canal["nome"], canal["regras"])
    coleta_cfg = config.get("coleta", {})
    coletor = Coletor(
        intervalo=tuple(coleta_cfg.get("intervalo_segundos", [1.5, 3.5])),
        pasta_cache=coleta_cfg.get("pasta_cache"),
    )
    monitor = Monitor(coletor, criar_adaptador(config["adaptador"]), regras, canal.get("minha_loja"))

    produtos = carregar_produtos(args.produtos)
    fonte = None
    if args.custos:
        fonte = TabelaCustos.de_arquivo(args.custos)
    elif config.get("calculadora"):
        c = config["calculadora"]
        fonte = CalculadoraSheets.conectar(
            c["id_planilha"], c.get("aba", "Calculadora"), c["credenciais"],
            celula_sku=c.get("celula_sku", "B2"), celula_custo=c.get("celula_custo", "B10"),
        )
    produtos, sem_custo = aplicar_custos(produtos, fonte)
    logging.info("%d produtos com estoque para monitorar no canal %s", len(produtos), regras.nome)
    analises = monitor.executar(produtos)
    df = para_dataframe(analises)
    regras_compras = RegrasCompras.de_dict(config.get("compras", {}), regras.margem_minima)
    compras = tabela_compras(analises, regras_compras)
    concorrentes = ranking_concorrentes(analises)

    saida = Path(args.saida or f"saida/precos_{datetime.now():%Y%m%d_%H%M}.xlsx")
    if saida.suffix.lower() == ".csv":
        saida.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(saida, index=False, sep=";", decimal=",", encoding="utf-8-sig")
    else:
        salvar_excel(df, saida, compras, concorrentes)

    if args.sheets:
        s = config.get("google_sheets") or {}
        enviar_google_sheets(df, s["id_planilha"], s.get("aba", "Precificação"), s["credenciais"])

    print()
    print(resumo(df).to_string(index=False))
    if not compras.empty:
        print("\nPara o Compras:")
        r = compras.groupby("Sugestão").agg(Produtos=("SKU", "count"), Capital_parado=("Capital parado", "sum"))
        print(r.sort_values("Capital_parado", ascending=False).round(2).to_string())
    if not concorrentes.empty:
        top = concorrentes.iloc[0]
        print(f"\nConcorrente que mais me bate: {top['Loja']} ({top['Produtos em que é a mais barata']} produtos)")
    if sem_custo:
        print(f"\nSem custo, fora da análise: {', '.join(p.sku for p in sem_custo)}")
    print(f"\nArquivo: {saida}")
    return 0 if len(analises) == len(produtos) and not sem_custo else 1


if __name__ == "__main__":
    sys.exit(main())
