# Ranking de alavancas de retenção

Responde à pergunta da CEO: **quais fatores realmente mudam a chance de um cliente continuar ativo**, com garantia estatística, e não apenas correlação.

## Como rodar

```bash
pip install pandas statsmodels scikit-learn
python analysis/alavancas.py data/source/banvic_data.zip
INICIO=2021-01-01 SAIDA=analysis/ranking_alavancas_era_pix.csv python analysis/alavancas.py data/source/banvic_data.zip
```

## Desenho

| Decisão | Por quê |
|---|---|
| **Fotos mensais** (fim de cada mês, jan/2016 a set/2022) | Muitas observações por cliente ao longo do tempo, em vez de uma única foto na data de corte |
| Entram os clientes **fora de churn** na foto (menos de 60 dias sem transação) | São os clientes que a área comercial quer manter |
| Fatores medidos **só com o histórico até a foto** | Evita vazamento: o modelo não "vê o futuro" |
| Resultado: **Ativo 90 dias depois** (menos de 30 dias sem transação) | Mesma régua do dashboard |
| **Efeito fixo de trimestre** | Compara clientes da **mesma época**. Sem isso, qualquer coisa que cresceu junto com o tempo parece causa |
| Erros-padrão **agrupados por cliente** | O mesmo cliente aparece em várias fotos |
| Mesmas regras do pipeline | Horário de São Paulo; as 18.135 transações atípicas de 29/12/2022 ficam fora |

Base: 12.718 observações (cliente × foto), 934 clientes, 81 fotos. Taxa base de continuar ativo em 90 dias: **32,9%**.

## Resultado (período todo, com efeito de época)

| # | Fator | Mudança | Efeito na chance de continuar ativo | IC 95% | Comprovado? |
|---|---|---|---|---|---|
| 1 | Tempo de relacionamento | +2,3 anos | **−3,6 p.p.** | −4,7 a −2,5 | **Sim** |
| 2 | Conta na Agência Digital | sim vs. não | **−2,3 p.p.** | −4,2 a −0,5 | **Sim** |
| 3 | Usa Pix | sim vs. não | +3,1 p.p. | −1,4 a +7,6 | Não |
| 4 | Variedade de produtos usados | +1,2 categoria | −0,8 p.p. | −2,0 a +0,3 | Não |
| 5 | Propostas de crédito | +1,3 proposta | +0,5 p.p. | −0,5 a +1,4 | Não |
| 6 | Frequência de uso | +1,3 transação/mês | −0,3 p.p. | −1,4 a +0,8 | Não |
| 7 | Ticket médio | +1 desvio-padrão | −0,1 p.p. | −1,2 a +1,0 | Não |
| 8 | Idade | +19 anos | 0,0 p.p. | −0,8 a +0,9 | Não |

"Dias desde a última transação" entra no modelo apenas como **controle** e não faz parte do ranking.

## Leitura

1. **Nenhuma alavanca de produto ou de comportamento tem efeito comprovado.** Pix, variedade de produtos, crédito, frequência e ticket: os intervalos de confiança cruzam o zero.
2. **O Pix é o exemplo de correlação que não é causa.** Sem o controle de época, "usar Pix" aparece com **+10,4 p.p.** (IC 8,1 a 12,6), o maior efeito de todos. O Pix só existe desde nov/2020, então quem usa Pix é, por definição, cliente de uma época recente. Comparando clientes da mesma época, o efeito cai para +3,1 p.p. e deixa de ser comprovado.
3. **Os efeitos comprovados são de perfil e de canal:**
   - **O engajamento cai com o tempo de casa**: −3,6 p.p. a cada 2,3 anos. Taxa de continuar ativo: 35% no 1º ano e 28% entre 3 e 5 anos.
   - **A Agência Digital retém menos** quando se comparam clientes de mesmo tempo de casa e mesma época (−2,3 p.p.; −5,1 p.p. de 2021 em diante). O churn baixo da Digital no dashboard vem de uma **carteira mais jovem** (1,8 ano de casa, em média, contra 3,0 das físicas), e não do canal.
4. **O poder de previsão é baixo** (AUC de 0,54 fora do tempo, contra 0,50 de um sorteio). O comportamento passado prevê mal quem continua ativo nesta base. Isso limita qualquer promessa de "retorno garantido" com base apenas no histórico.

## Recomendação

- **Não investir em campanhas de produto (Pix, crédito, cross-sell) esperando retenção garantida.** Os dados não sustentam essa promessa.
- **Priorizar a base com 3 anos ou mais de casa**, onde o engajamento comprovadamente cai.
- **Investigar a experiência da Agência Digital.** A carteira jovem esconde uma retenção pior.
- **Para ter garantia de verdade, testar:** um piloto de um trimestre com **grupo de controle sorteado** (por exemplo, uma campanha de ativação de Pix para metade dos clientes elegíveis). Só um experimento separa causa de coincidência.
