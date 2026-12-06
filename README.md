# Monitor de Preços para Marketplaces

Automação em Python que busca, todos os dias, o **menor preço concorrente** de cada produto em estoque, calcula a **margem real** depois de comissão, imposto e taxas, e diz o que fazer com cada anúncio: cobrir o preço, negociar comissão com o canal ou segurar.

> **Contexto real:** criei a primeira versão deste script em 2022, quando eu gerenciava marketplaces numa loja de eletrônicos em Fortaleza. Antes, eu conferia preço por preço à mão. Com a automação, a conferência passou a rodar sozinha e eu usei as horas livres para negociar comissões menores com os gestores dos canais.
> **Resultado:** o canal Zoom, cujo recorde de faturamento era **R$ 298 mil**, faturou **R$ 998 mil na Black Friday de 2022**, no meu 4º mês na função.
>
> Este repositório é uma reescrita organizada daquele script, com testes e dados fictícios. A versão original era presa ao site do comparador e à planilha da empresa, por isso não está publicada.

## O problema

Num comparador de preços, quem aparece primeiro vende. Mas baixar preço no escuro dá prejuízo: cada canal cobra uma comissão diferente, tem taxa por pedido, e o imposto incide sobre a venda. A pergunta de todo dia era:

**"Consigo ficar R$ 0,10 abaixo do concorrente mais barato e ainda ter lucro? Se não, quanto de comissão eu preciso negociar para conseguir?"**

## Como funciona

```mermaid
flowchart LR
    A[produtos.csv<br>estoque e custo] --> B[Coletor<br>requests + retry + cache]
    B --> C[Adaptador<br>seletores CSS ou JSON-LD]
    C --> D[Filtro<br>remove capa, usado, outro modelo]
    D --> E[Precificação<br>margem, piso, comissão para empatar]
    E --> F[Excel formatado / CSV / Google Sheets]
```

1. **Lê o estoque** e ignora o que está zerado (não adianta brigar por preço do que não tenho).
2. **Coleta a página de busca** de cada produto, com intervalo aleatório entre requisições, novas tentativas em erro 429/5xx e cache em disco.
3. **Extrai as ofertas** com um adaptador configurável por seletores CSS no `config.yaml`. Trocar de site é trocar seletores, não reescrever código. Também lê dados estruturados `schema.org/Offer` (JSON-LD) quando o site oferece.
4. **Filtra anúncios que não são o mesmo produto**: capa, película, usado, kit ou modelo diferente distorcem o "menor preço".
5. **Precifica** com a mesma lógica da planilha de margem:

   ```
   lucro = preço × (1 − comissão − imposto) − taxa fixa − frete − custo
   ```

   e decide:

   | Decisão | Quando |
   |---|---|
   | **Cobrir preço** | 10 centavos abaixo do menor concorrente ainda deixa a margem mínima |
   | **Negociar comissão** | só fecha a conta com comissão menor; mostra qual comissão é necessária |
   | **Não cobrir** | nem com a menor comissão negociável fecha; mantém o preço mínimo viável |
   | **Já sou o menor** | e mostra quanto dá para **subir** sem perder a posição |
   | **Sem concorrente** | mantém o preço atual |

6. **Gera o relatório** em Excel com formatação de moeda, lucro negativo em vermelho, cores por decisão e uma aba de resumo. Opcionalmente envia para uma aba do Google Sheets.

## Rodando

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows  (Linux/Mac: source .venv/bin/activate)
pip install -e ".[dev]"

monitor-precos --config exemplo/config.yaml --produtos exemplo/produtos.csv --saida saida/precos.xlsx
```

Saída com os dados de exemplo:

```
          Decisão  Produtos  Estoque  Lucro_unitario_medio
     Cobrir preço         7      164                120.20
Negociar comissão         2      104                 -5.64
       Não cobrir         1        7                 47.84
  Sem concorrente         1       58                 44.68
```

Leitura: 2 produtos com 104 unidades em estoque só ficam competitivos se a comissão cair. É exatamente a lista que eu levava para a reunião com o gestor comercial do canal.

### Google Sheets (opcional)

```bash
pip install -e ".[sheets]"
```

Descomente o bloco `google_sheets` no `config.yaml` com o ID da planilha e o arquivo da conta de serviço, e rode com `--sheets`.

## Estrutura

```
src/monitor_precos/
├── cli.py            # linha de comando
├── coleta.py         # sessão HTTP, retry, intervalo entre requisições, cache
├── adaptadores/      # HTML do site -> lista de ofertas (seletores CSS, JSON-LD)
├── pipeline.py       # leitura do estoque, filtro de anúncios, orquestração
├── precificacao.py   # lucro, margem, preço mínimo, comissão para empatar, decisão
├── relatorio.py      # pandas, Excel formatado (openpyxl), Google Sheets (gspread)
└── utils.py          # "R$ 1.299,90" <-> Decimal
```

Dinheiro é sempre `Decimal`, nunca `float`, para não errar centavo em milhares de produtos.

## Testes

```bash
pytest
```

28 testes: conversão de preço no formato brasileiro, cada regra de decisão, extração do HTML, filtro de anúncios e uma execução completa de ponta a ponta gerando o Excel.

## Uso responsável

Respeite os termos de uso e o `robots.txt` de cada site. O coletor já espera entre 1,5 e 3,5 segundos entre requisições e usa cache para não repetir pedidos.

## Tecnologias

Python 3.10+, requests, BeautifulSoup, pandas, openpyxl, PyYAML, pytest. Opcional: gspread.

---

Francisco Weyller Pereira Maia · Engenheiro de Produção · [LinkedIn](https://www.linkedin.com/in/francisco-weyller-pereira-4b78a0139/)
