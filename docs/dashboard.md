# Dashboard BanVic (Power BI)

Painel comercial construído sobre o schema `marts` do warehouse. Arquivo: [`powerbi/banvic_power_bi.pbix`](../powerbi/banvic_power_bi.pbix).

> **Dados fictícios.** Os nomes de clientes que aparecem no painel e nos prints foram gerados para o desafio e não correspondem a pessoas reais.

---

## Sumário

1. [Para quem e para quê](#1-para-quem-e-para-quê)
2. [Páginas](#2-páginas)
3. [Como abrir e atualizar](#3-como-abrir-e-atualizar)
4. [Modelo semântico](#4-modelo-semântico)
5. [Medidas](#5-medidas)
6. [Regras aplicadas no relatório](#6-regras-aplicadas-no-relatório)
7. [Principais respostas](#7-principais-respostas)
8. [Decisões e limitações](#8-decisões-e-limitações)

---

## 1. Para quem e para quê

O desafio descreve dois públicos com perguntas diferentes, e o painel foi organizado em torno deles:

| Público | Pergunta | Páginas |
|---|---|---|
| **Camila Diniz**, Diretora Comercial | *Aumentar a quantidade de transações por cliente, mantendo-os ativos e diminuindo o risco de churn* | Visão comercial · Churn e retenção · Onde agir |
| **Sofia Oliveira**, CEO | *Onde investir esforço no próximo trimestre? Quais alavancas realmente movem o ponteiro, com garantia estatística?* | Alavancas |

Cada gráfico tem como título a **pergunta que responde**.

---

## 2. Páginas

### Capa

![Capa](img/dashboard-1-capa.png)

Valor movimentado, número de clientes, período dos dados e o botão de entrada.

### Visão comercial: *os clientes estão usando mais o banco?*

![Visão comercial](img/dashboard-2-visao-comercial.png)

| Visual | Conteúdo |
|---|---|
| Cartões | Transações por cliente · Qtd transações · Ticket médio · Valor movimentado · Variação vs mês anterior |
| *Quais agências geram mais uso por cliente?* | Transações por cliente por agência |
| *Os clientes estão transacionando mais?* | Transações por cliente mês a mês (série completa, sem o mês parcial) |
| *Transações mais executadas pelos clientes?* | Quantidade de transações por categoria (treemap) |

### Churn e retenção: *estamos mantendo os clientes ativos?*

![Churn e retenção](img/dashboard-3-churn.png)

| Visual | Conteúdo |
|---|---|
| Cartões | Clientes na base · Ativos · Em risco · Em churn · Taxa de churn |
| *Quando a base voltou a ficar ativa?* | Taxa de churn mês a mês (série completa) |
| *Quais agências perdem mais clientes?* | Taxa de churn por agência (número de clientes na dica, por causa das amostras pequenas) |
| *O churn depende da idade?* | Taxa de churn por faixa etária |

### Onde agir: *onde e com quem agir agora?*

![Onde agir](img/dashboard-4-onde-agir.png)

Foto da **data de corte**, por isso a página não tem filtros de período.

| Visual | Conteúdo |
|---|---|
| *Onde há mais clientes para recuperar?* | Por agência: clientes, em churn, taxa de churn, em risco e valor movimentado, ordenado por clientes em churn |
| *Quem ainda dá para recuperar?* | Os 20 clientes **em risco** (30 a 59 dias sem transação): ainda recuperáveis |

### Alavancas: *onde investir no próximo trimestre?*

![Alavancas](img/dashboard-5-alavancas.png)

O ranking de fatores que mudam a chance de o cliente continuar ativo, com intervalo de confiança, a explicação de como ler e as recomendações. O resultado vem da análise estatística em [`analysis/`](../analysis/README.md), e não de um cálculo do Power BI.

**Navegação:** botão de **documentação** no cabeçalho (abre este arquivo no GitHub), setas no rodapé (Capa → Visão comercial → Churn e retenção → Onde agir → Alavancas), botão de início, botão de limpar filtros no cabeçalho e links para o LinkedIn do autor e para este repositório.

---

## 3. Como abrir e atualizar

1. Suba a plataforma e rode o pipeline (README, seção 2).
2. Abra `powerbi/banvic_power_bi.pbix` no Power BI Desktop.
3. **Página Inicial → Atualizar.** Se for pedida a credencial: banco `banvic_dw` em `localhost:5432`, usuário `banvic_admin`, senha `warehouse_db_password` do `terraform.tfvars`.

O relatório importa apenas as tabelas do schema **`marts`**. O schema `staging` tem dados pessoais (LGPD) e não é lido pelo Power BI.

---

## 4. Modelo semântico

Modelo estrela com três tabelas de fatos. **Nenhuma dimensão se liga a outra dimensão**, e todos os relacionamentos são **muitos para um**, com filtro em **direção única** (da dimensão para a fato).

| Dimensão (um) | Liga com (muitos) |
|---|---|
| `dim_datas[data]` | `fct_transacoes[data_transacao]` · `fct_propostas_credito[data_entrada]` · `mart_clientes_mensal[inicio_mes]` |
| `dim_clientes[cod_cliente]` | `fct_transacoes` · `fct_propostas_credito` · `mart_clientes_mensal` |
| `dim_agencias[cod_agencia]` | `fct_transacoes` · `fct_propostas_credito` · `mart_clientes_mensal` |
| `dim_colaboradores[cod_colaborador]` | `fct_transacoes` · `fct_propostas_credito` |

Detalhes que valem atenção:

- **`mart_clientes_mensal` tem grão cliente × mês** e se liga à `dim_datas` pelo **primeiro dia do mês** (`inicio_mes`). Filtros por ano e mês funcionam normalmente. Filtrar um dia específico deixa o mart vazio, por isso os visuais dele usam só mês e ano.
- **`dim_datas` está marcada como tabela de datas**, e a opção *Data/hora automática* está desligada: as tabelas de calendário escondidas que o Power BI cria duplicariam a `dim_datas`.
- **`nome_mes` é ordenado por `mes`**, para os meses aparecerem na ordem do calendário.
- **`ranking_alavancas`** é uma tabela estática (*Inserir dados*) com o resultado da análise de [`analysis/`](../analysis/README.md). Ela não se liga ao resto do modelo.
- Chaves das fatos **ocultas** na exibição de relatório: o filtro sempre parte das dimensões.

---

## 5. Medidas

Todas ficam na tabela `_medidas`.

### Churn: medidas semiaditivas

O `mart_clientes_mensal` é **uma foto por mês**: cada cliente aparece uma vez em cada mês. As medidas de churn **somam entre clientes, mas não ao longo do tempo**. Com o filtro "2022", o resultado é a foto do **último mês** do período (dezembro), e não a soma dos doze meses.

```dax
Clientes na base =
VAR ultimo_mes = MAX ( mart_clientes_mensal[inicio_mes] )
RETURN
    CALCULATE (
        COUNTROWS ( mart_clientes_mensal ),
        mart_clientes_mensal[inicio_mes] = ultimo_mes
    )

Clientes ativos   = CALCULATE ( [Clientes na base], mart_clientes_mensal[status_cliente] = "Ativo" )
Clientes em risco = CALCULATE ( [Clientes na base], mart_clientes_mensal[status_cliente] = "Em risco" )
Clientes em churn = CALCULATE ( [Clientes na base], mart_clientes_mensal[status_cliente] = "Churn" )

Taxa de churn = DIVIDE ( [Clientes em churn], [Clientes na base] )
```

A régua de status (menos de 30 dias = Ativo, 30 a 59 = Em risco, 60 ou mais = Churn) é calculada **no dbt**, e não no Power BI. Assim ela é a mesma para qualquer ferramenta.

### Transações

```dax
Qtd transações         = COUNTROWS ( fct_transacoes )
Valor movimentado      = SUM ( fct_transacoes[valor_absoluto] )
Entradas               = CALCULATE ( [Valor movimentado], fct_transacoes[sentido] = "Entrada" )
Saídas                 = CALCULATE ( [Valor movimentado], fct_transacoes[sentido] = "Saída" )
Ticket médio           = DIVIDE ( [Valor movimentado], [Qtd transações] )
Transações por cliente = DIVIDE ( [Qtd transações], DISTINCTCOUNT ( fct_transacoes[cod_cliente] ) )
```

`Transações por cliente` divide pelos clientes que **transacionaram no período**, e não pela base inteira: mede a intensidade de uso de quem está ativo, que é o objetivo da área comercial.

### Comparação com o mês anterior

Janeiro de 2023 tem só 15 dias de dados. Comparar com dezembro inteiro mostraria uma queda falsa, então a medida limita a comparação aos **dias que têm dados** antes de voltar um mês (15 dias contra 15 dias):

```dax
Valor movimentado (mesmo período mês anterior) =
VAR dias_com_dados =
    CALCULATETABLE (
        VALUES ( dim_datas[data] ),
        dim_datas[apos_data_corte] = FALSE ()
    )
RETURN
    CALCULATE ( [Valor movimentado], DATEADD ( dias_com_dados, -1, MONTH ) )

Variação vs mês anterior =
IF (
    HASONEVALUE ( dim_datas[inicio_mes] ),
    VAR anterior = [Valor movimentado (mesmo período mês anterior)]
    RETURN DIVIDE ( [Valor movimentado] - anterior, anterior )
)
```

A variação só é calculada com **um mês** selecionado (ano e mês). Sem filtro, ela compararia o período inteiro com ele mesmo deslocado um mês, e o número não teria sentido. Por isso o cartão fica vazio e o rótulo orienta: "escolha ano e mês". Com 2023 e janeiro: **−47,5%** (primeira quinzena de janeiro contra a primeira quinzena de dezembro).

### Capa

```dax
Período =
YEAR ( MIN ( fct_transacoes[data_transacao] ) ) & " - " &
YEAR ( MAX ( fct_transacoes[data_transacao] ) )
```

---

## 6. Regras aplicadas no relatório

| Regra | Onde | Por quê |
|---|---|---|
| `fct_transacoes[transacao_atipica] = False` | Filtro de **todas as páginas** | O lote de 29/12/2022 (18.135 transações em duas horas, 28% do histórico e R$ 12,2 mi) é marcado no dbt e fica fora dos números de volume. Nada é apagado: basta retirar o filtro para ver o dado bruto |
| `dim_datas[mes_parcial] = False` | Só nas **linhas do tempo** | Janeiro de 2023 tem 15 dias e 8 clientes transacionando: não é comparável aos outros meses. Os cartões continuam mostrando janeiro |
| Filtros de ano e mês **não agem** sobre as linhas do tempo | Interações dos visuais | A série completa fica sempre visível, como contexto. Agência e faixa etária continuam filtrando |
| Página "Onde agir" sem filtro de período | Desenho da página | Ela é a foto da data de corte, que é o que a área comercial usa para agir |

---

## 7. Principais respostas

| Pergunta | Resposta |
|---|---|
| Os clientes estão transacionando mais? | **Não.** De 2013 a 2022, as transações por cliente ficaram estáveis entre 4 e 5 por mês. A base cresceu, mas o uso por cliente não |
| Quanto da base está perdida? | **31,5%** na data de corte (315 de 999 clientes); 664 ativos e 20 em risco |
| Onde estão os clientes a recuperar? | Em número: **Digital (108)** e **Matriz (66)**. Em taxa: **Matriz (55,5%)**, Campinas (46,1%) e Tatuapé (45,5%) |
| O canal Digital retém melhor? | **Não.** O churn dele é baixo porque a carteira é mais nova. Comparando clientes de mesmo tempo de casa, ele retém 2,3 p.p. **menos** |
| Onde investir? | Nenhuma alavanca de produto (Pix, crédito, cross-sell) tem efeito comprovado. O efeito comprovado é a **queda de engajamento com o tempo de casa**. Para ter garantia de retorno: um piloto com **grupo de controle sorteado**. Detalhes em [`analysis/`](../analysis/README.md) |

---

## 8. Decisões e limitações

- **Sem análise de crédito no painel.** Todos os clientes têm proposta de crédito e nenhuma proposta foi reprovada, então "ter crédito" não separa nenhum grupo para comparar.
- **O ranking de alavancas é estático.** Ele vem de uma regressão logística feita em Python, porque o pedido da CEO (efeito com garantia estatística, comparando clientes da mesma época) não se faz com DAX. Para atualizar: rodar `analysis/alavancas.py` e substituir a tabela `ranking_alavancas`.
- **O poder de previsão é baixo** (AUC de 0,54): o histórico explica pouco de quem continua ativo. O painel diz isso na própria página.
- **Amostras pequenas:** Recife (5 clientes) e Florianópolis e Jardins (30 cada) têm taxas instáveis. Os gráficos mostram o número de clientes na dica.
- **Refresh local:** o relatório se conecta ao Postgres em `localhost:5432`, a mesma máquina da plataforma. Em produção, seria publicado no Power BI Service com um gateway ou com o warehouse na nuvem.
