# Monitor de Preços para Marketplaces

Automação em Python que pega o estoque exportado do ERP e busca o **menor preço concorrente** de cada produto num comparador de preços. Ela anota **qual loja** está vendendo mais barato e calcula o preço para ficar logo abaixo dela. Depois cruza esse preço com o **custo de cada SKU** e mostra se ele dá lucro ou prejuízo. No fim, entrega ao **setor de Compras** uma planilha com o que vender, o que segurar e o que vale liberar mesmo com prejuízo.

> **Contexto real:** criei a primeira versão deste fluxo em 2022, quando eu gerenciava marketplaces numa loja de eletrônicos em Fortaleza. Antes, eu conferia preço por preço à mão. Eram três scripts:
> 1. O primeiro lia a planilha de estoque, pesquisava no comparador cada produto com estoque e guardava o menor preço e a loja que o oferecia.
> 2. O segundo jogava cada SKU na calculadora de preços da empresa (no Google Sheets), aplicava o desconto da faixa de preço e trazia o % de lucro ou prejuízo.
> 3. O terceiro gerava o Excel que o Compras usava para decidir, já que às vezes era melhor vender com prejuízo do que deixar o produto parado.
>
> Com a conferência rodando sozinha, usei as horas livres para negociar comissões menores com os gestores dos canais.
>
> **Resultado:** o canal Zoom, cujo recorde de faturamento era **R$ 298 mil**, faturou **R$ 998 mil na Black Friday de 2022**, no meu 4º mês na função.
>
> Este repositório é uma reconstrução organizada daquele fluxo, num pipeline só, com testes e dados fictícios. A versão original era presa ao site do comparador e às planilhas da empresa, por isso não está publicada.

## O problema

Num comparador de preços, quem aparece primeiro vende. Mas baixar preço no escuro dá prejuízo: cada canal cobra uma comissão diferente, tem taxa por pedido e o imposto incide sobre a venda. As perguntas de todo dia eram:

- **Consigo ficar abaixo do concorrente mais barato e ainda ter lucro?** Se não, quanto de comissão eu preciso negociar?
- **Quem é o concorrente que mais me derruba**, e em quais produtos?
- **Vale vender com prejuízo** o que está parado há meses no depósito?

## Como funciona

```mermaid
flowchart LR
    A[Estoque do ERP<br>.xlsx ou .csv] --> B[Coletor<br>requests + retry + cache]
    B --> C[Adaptador<br>seletores CSS ou JSON-LD]
    C --> D[Filtro<br>capa, usado, outro modelo,<br>preço suspeito]
    K[Calculadora de custo<br>Google Sheets ou tabela] --> E
    D --> E[Precificação<br>desconto por faixa, margem,<br>comissão para empatar]
    E --> F[Excel<br>Precificação, Compras,<br>Concorrentes, Resumo]
```

1. **Lê o estoque** exportado do ERP (Excel ou CSV) e ignora o que está zerado: não adianta brigar por preço do que não tenho.
2. **Coleta a página de busca** de cada produto, com intervalo aleatório entre requisições, novas tentativas em erro 429/5xx e cache em disco.
3. **Extrai as ofertas** com um adaptador configurável por seletores CSS no `config.yaml`. Trocar de site é trocar seletores, não reescrever código. Também lê dados estruturados `schema.org/Offer` (JSON-LD).
4. **Descarta o que não é o mesmo produto:**
   - por título: capa, película, usado, kit ou modelo diferente;
   - por preço: uma oferta 30% abaixo da mediana das outras costuma ser usado, golpe ou erro de cadastro. Ela fica de fora do cálculo, mas aparece nas observações para conferir à mão.
5. **Busca o custo de cada SKU** na calculadora de preços da empresa no Google Sheets: o código escreve o SKU numa célula e lê o custo em outra. Assim a fórmula continua com o Compras. Para os exemplos e testes, o custo vem de uma tabela com custo de compra, IPI, frete de entrada e outros custos.
6. **Define o preço para cobrir** pela faixa de preço do concorrente:

   | Menor preço do concorrente | Fico abaixo |
   |---|---|
   | até R$ 99,99 | R$ 1,50 |
   | de R$ 100,00 a R$ 399,99 | R$ 3,00 |
   | R$ 400,00 ou mais | R$ 5,00 |

   A regra que eu usava tinha dois furos, corrigidos aqui:
   - as faixas se sobrepunham entre R$ 400 e R$ 499;
   - um preço como R$ 99,50 não caía em nenhuma faixa.

   O código agora recusa faixas com buraco ou sobreposição. Além disso, o desconto nunca passa de 5% do preço: R$ 1,50 num cabo de R$ 24,90 seria 6%, então o desconto vira R$ 1,24.
7. **Calcula a margem** com a mesma lógica da planilha de margem:

   ```
   lucro = preço × (1 − comissão − imposto) − taxa fixa − frete − custo
   ```

   e decide:

   | Decisão | Quando |
   |---|---|
   | **Cobrir preço** | o preço da faixa ainda deixa a margem mínima |
   | **Negociar comissão** | só fecha a conta com comissão menor; mostra qual comissão é necessária |
   | **Não cobrir** | nem com a menor comissão negociável fecha; mantém o preço mínimo viável |
   | **Já sou o menor** | e mostra quanto dá para **subir** sem perder a posição |
   | **Sem concorrente** | mantém o preço atual |

8. **Monta a aba do Compras.** Produto parado não é dinheiro guardado: é capital empatado, espaço no depósito e risco de o modelo ficar velho. Para cada produto em estoque a aba mostra:
   - o capital parado e o lucro ou prejuízo para cobrir o concorrente;
   - o custo de segurar: custo do produto × 3% ao mês × 3 meses, tudo ajustável no config;
   - uma sugestão:

   | Sugestão | Quando |
   |---|---|
   | **Vender** | cobre o concorrente com a margem mínima |
   | **Cobrir com margem baixa** | cobre sem prejuízo, mas abaixo da margem mínima |
   | **Liberar com prejuízo** | o prejuízo por unidade é menor que o custo de segurar, ou o produto está parado há mais de 120 dias |
   | **Segurar** | o prejuízo passa do custo de segurar |

   Na época, o Compras decidia caso a caso. Aqui a sugestão segue uma regra explícita, e a decisão final continua com eles: a aba tem uma coluna vazia **"Liberado?"** para preencherem.
9. **Classifica os concorrentes:** quem é o mais barato em mais produtos, quanto do meu estoque isso trava e quanto, em média, a loja está abaixo de mim.

## Rodando

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows  (Linux/Mac: source .venv/bin/activate)
pip install -e ".[dev]"

monitor-precos --config exemplo/config.yaml --produtos exemplo/estoque.xlsx --custos exemplo/custos.csv --saida saida/precos.xlsx
```

Saída com os dados de exemplo:

```
          Decisão  Produtos  Estoque  Lucro_unitario_medio
     Cobrir preço         7      319                116.41
       Não cobrir         3      111                 23.46
Negociar comissão         1       25                  7.86
  Sem concorrente         1       58                 44.68

Para o Compras:
                         Produtos  Capital_parado
Vender                          7        104865.0
Sem concorrente                 1         45240.0
Liberar com prejuízo            2         19590.0
Segurar                         1          6419.0
Cobrir com margem baixa         1          4000.0

Concorrente que mais me bate: Casa Tech (4 produtos)
```

Leitura da aba Compras:

| Produto | Prejuízo para cobrir | Sugestão | Por quê |
|---|---|---|---|
| Air fryer | R$ 9,65 por unidade | Liberar | parada há 210 dias |
| Teclado | R$ 6,16 por unidade | Liberar | segurar 3 meses custa R$ 14,40 por unidade |
| Smartphone | R$ 89,22 por unidade | Segurar | segurar custa menos (R$ 82,53) |

### Calculadora no Google Sheets (opcional)

```bash
pip install -e ".[sheets]"
```

Descomente o bloco `calculadora` no `config.yaml` com:
- o ID da planilha;
- a célula onde vai o SKU e a célula onde sai o custo;
- o arquivo da conta de serviço.

Depois rode sem `--custos`. Para também enviar o resultado a uma aba do Sheets, use o bloco `google_sheets` e a opção `--sheets`.

## Estrutura

```
src/monitor_precos/
├── cli.py            # linha de comando
├── coleta.py         # sessão HTTP, retry, intervalo entre requisições, cache
├── adaptadores/      # HTML do site -> lista de ofertas (seletores CSS, JSON-LD)
├── pipeline.py       # leitura do estoque (Excel/CSV), filtro de anúncios, orquestração
├── custos.py         # custo por SKU: calculadora no Google Sheets ou tabela de custos
├── precificacao.py   # desconto por faixa, ofertas suspeitas, margem, comissão para empatar, decisão
├── compras.py        # sugestão para o Compras (liberar com prejuízo ou segurar) e ranking de concorrentes
├── relatorio.py      # pandas, Excel formatado (openpyxl), Google Sheets (gspread)
└── utils.py          # "R$ 1.299,90" <-> Decimal
```

Dinheiro é sempre `Decimal`, nunca `float`, para não errar centavo em milhares de produtos.

## Testes

```bash
pytest
```

52 testes, entre eles:
- conversão de preço no formato brasileiro;
- cada faixa de desconto, inclusive os limites e os furos da regra original;
- ofertas suspeitas;
- a calculadora no Sheets, simulada;
- cada sugestão para o Compras e o ranking de concorrentes;
- uma execução completa de ponta a ponta gerando o Excel com as 4 abas.

## Uso responsável

Respeite os termos de uso e o `robots.txt` de cada site. O coletor já espera entre 1,5 e 3,5 segundos entre requisições e usa cache para não repetir pedidos.

## Tecnologias

Python 3.10+, requests, BeautifulSoup, pandas, openpyxl, PyYAML, pytest. Opcional: gspread.

---

Francisco Weyller Pereira Maia · Engenheiro de Produção · [LinkedIn](https://www.linkedin.com/in/francisco-weyller-pereira-4b78a0139/)
