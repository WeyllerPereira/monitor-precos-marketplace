"""Saídas: tabela pandas, Excel formatado, CSV e (opcional) Google Sheets."""

from __future__ import annotations

import logging
from pathlib import Path

import pandas as pd
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .modelos import Analise, Decisao

log = logging.getLogger(__name__)

ROTULOS = {
    Decisao.COBRIR: "Cobrir preço",
    Decisao.JA_SOU_O_MENOR: "Já sou o menor",
    Decisao.NEGOCIAR_COMISSAO: "Negociar comissão",
    Decisao.NAO_COBRIR: "Não cobrir",
    Decisao.SEM_CONCORRENTE: "Sem concorrente",
}

CORES = {
    "Cobrir preço": "C6EFCE",
    "Já sou o menor": "DDEBF7",
    "Negociar comissão": "FFEB9C",
    "Não cobrir": "FFC7CE",
    "Sem concorrente": "EDEDED",
}


def para_dataframe(analises: list[Analise]) -> pd.DataFrame:
    linhas = []
    for a in analises:
        mc = a.menor_concorrente
        linhas.append(
            {
                "SKU": a.produto.sku,
                "Produto": a.produto.nome,
                "Estoque": a.produto.estoque,
                "Custo": float(a.produto.custo),
                "Meu preço atual": float(a.meu_preco_atual) if a.meu_preco_atual else None,
                "Menor concorrente": float(mc.preco) if mc else None,
                "Loja concorrente": mc.loja if mc else "",
                "Desconto aplicado": float(a.desconto_aplicado) if a.desconto_aplicado is not None else None,
                "Preço sugerido": float(a.preco_sugerido) if a.preco_sugerido else None,
                "Lucro (R$)": float(a.lucro_no_sugerido) if a.lucro_no_sugerido is not None else None,
                "Margem": float(a.margem_no_sugerido) if a.margem_no_sugerido is not None else None,
                "Preço mínimo viável": float(a.preco_minimo_viavel),
                "Comissão p/ empatar": float(a.comissao_necessaria) if a.comissao_necessaria is not None else None,
                "Decisão": ROTULOS[a.decisao],
                "Ofertas": a.ofertas_consideradas,
                "Ofertas suspeitas": len(a.ofertas_suspeitas),
                "Observações": " ".join(a.observacoes),
            }
        )
    return pd.DataFrame(linhas)


def resumo(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return pd.DataFrame()
    r = (
        df.groupby("Decisão")
        .agg(Produtos=("SKU", "count"), Estoque=("Estoque", "sum"), Lucro_unitario_medio=("Lucro (R$)", "mean"))
        .reset_index()
        .sort_values("Produtos", ascending=False)
    )
    r["Lucro_unitario_medio"] = r["Lucro_unitario_medio"].round(2)
    return r


MOEDA = {
    "Custo", "Meu preço atual", "Menor concorrente", "Preço sugerido", "Lucro (R$)", "Preço mínimo viável",
    "Desconto aplicado", "Capital parado", "Preço para cobrir", "Lucro unitário", "Resultado no estoque",
    "Custo de segurar (un.)", "Capital parado nesses produtos",
}
PORCENTAGEM = {"Margem", "Comissão p/ empatar", "Quanto está abaixo de mim (média)"}
CORES_COMPRAS = {
    "Vender": "C6EFCE",
    "Cobrir com margem baixa": "FFEB9C",
    "Liberar com prejuízo": "F8CBAD",
    "Segurar": "FFC7CE",
    "Sem concorrente": "EDEDED",
}


def salvar_excel(
    df: pd.DataFrame,
    caminho: str | Path,
    compras: pd.DataFrame | None = None,
    concorrentes: pd.DataFrame | None = None,
) -> Path:
    caminho = Path(caminho)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(caminho, engine="openpyxl") as escritor:
        df.to_excel(escritor, sheet_name="Precificação", index=False)
        _formatar(escritor.book["Precificação"], df, "Decisão", CORES, "Lucro (R$)")
        if compras is not None:
            compras.to_excel(escritor, sheet_name="Compras", index=False)
            _formatar(escritor.book["Compras"], compras, "Sugestão", CORES_COMPRAS, "Lucro unitário")
        if concorrentes is not None:
            concorrentes.to_excel(escritor, sheet_name="Concorrentes", index=False)
            _formatar(escritor.book["Concorrentes"], concorrentes, None, {}, None)
        resumo(df).to_excel(escritor, sheet_name="Resumo", index=False)
    log.info("Excel salvo em %s", caminho)
    return caminho


def _formatar(ws, df: pd.DataFrame, col_cor: str | None, cores: dict, col_lucro: str | None) -> None:
    cabecalho = PatternFill("solid", fgColor="1F4E78")
    for celula in ws[1]:
        celula.font = Font(bold=True, color="FFFFFF")
        celula.fill = cabecalho
        celula.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.freeze_panes = "C2"
    ws.auto_filter.ref = ws.dimensions

    moeda, porcentagem = MOEDA, PORCENTAGEM
    for i, coluna in enumerate(df.columns, 1):
        letra = get_column_letter(i)
        maior = df[coluna].astype(str).str.len().max() if len(df) else 10
        largura = max(12, min(45, (0 if pd.isna(maior) else int(maior)) + 2))
        ws.column_dimensions[letra].width = largura
        formato = '"R$" #,##0.00' if coluna in moeda else "0.00%" if coluna in porcentagem else None
        if formato:
            for linha in range(2, len(df) + 2):
                ws[f"{letra}{linha}"].number_format = formato

    if col_lucro in df.columns and len(df):
        letra = get_column_letter(df.columns.get_loc(col_lucro) + 1)
        ws.conditional_formatting.add(
            f"{letra}2:{letra}{len(df) + 1}",
            CellIsRule(operator="lessThan", formula=["0"], font=Font(color="9C0006", bold=True)),
        )
    if col_cor in df.columns:
        col = df.columns.get_loc(col_cor) + 1
        for linha in range(2, len(df) + 2):
            celula = ws.cell(row=linha, column=col)
            cor = cores.get(celula.value)
            if cor:
                celula.fill = PatternFill("solid", fgColor=cor)


def enviar_google_sheets(df: pd.DataFrame, id_planilha: str, aba: str, credenciais: str) -> None:
    """Escreve o resultado numa aba do Google Sheets (pip install monitor-precos[sheets])."""
    try:
        import gspread
    except ImportError as erro:
        raise RuntimeError("Instale o extra: pip install 'monitor-precos[sheets]'") from erro

    cliente = gspread.service_account(filename=credenciais)
    planilha = cliente.open_by_key(id_planilha)
    try:
        ws = planilha.worksheet(aba)
        ws.clear()
    except gspread.WorksheetNotFound:
        ws = planilha.add_worksheet(title=aba, rows=len(df) + 10, cols=len(df.columns) + 2)
    valores = [df.columns.tolist()] + df.fillna("").astype(object).values.tolist()
    ws.update(valores, "A1")
    log.info("Google Sheets atualizado: aba %s, %d linhas", aba, len(df))
