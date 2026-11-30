# Notas para a documentação (rascunho de trabalho)

> Registro das decisões, números e evidências levantados durante o desenvolvimento.
> Serve de base para o README final, a apresentação e o vídeo. Não é o README.

---

## 1. Arquitetura (estado em 30/11/2026)

```
ERP (simulado)
  └─ scripts/entrega_erp.ps1 ──upload──► MinIO s3://landing/banvic/dt=AAAA-MM-DD/banvic_data.zip
                                              │
Airflow (KubernetesExecutor) ─ DAG banvic_ingestao (diária, 05:00)
  1. espera_export_erp     S3KeySensor (reschedule, 60s, timeout 6h)
  2. descompacta_para_raw  valida contrato (7 tabelas) + overwrite da partição → s3://raw/banvic/dt=.../
  3. marca_inicio_carga    timestamp UTC de referência da validação
  4. carrega_warehouse     KubernetesPodOperator · imagem banvic-pipeline · Meltano tap-s3-csv → target-postgres
  5. valida_carga          linhas do arquivo (XCom) × linhas gravadas na execução (_sdc_batched_at)
  6. transforma_dbt        KubernetesPodOperator · mesma imagem · dbt build (modelos + testes)
                                              │
Postgres warehouse (banvic_dw): raw → staging (views) → marts (tabelas) → Power BI
```

Tudo roda num cluster **Kind** (nós = containers Docker), provisionado por **Terraform** (providers kubernetes, helm, minio, random).

| Namespace | Componentes |
|---|---|
| storage | MinIO (buckets landing, raw, airflow-logs) |
| warehouse | Postgres 17 do warehouse (NodePort 30432 → localhost:5432) |
| orchestration | Airflow 3.2.2 (chart oficial 1.22.0) + Postgres do metadata DB (ClusterIP, sem acesso externo) |

Portas expostas **apenas em 127.0.0.1**: 5432 (Postgres/Power BI), 8080 (Airflow UI), 9000 (MinIO API, usada pelo "ERP"), 9001 (MinIO Console).

---

## 2. Decisões de ferramenta (com justificativa)

| Decisão | Escolha | Por quê |
|---|---|---|
| Kubernetes local | **Kind** | Nós são containers Docker; leve; casa com "tudo em Docker" |
| Ingestão | **Meltano** (e não Embulk) | Ecossistema Singer, configuração declarativa, integração com dbt, state |
| Destino | **MinIO (lake) + Postgres (DW)** | Lake guarda o bruto com histórico por partição; DW serve o BI |
| Entrega do ERP | Upload para bucket `landing` (e não pasta montada) | Desacopla a origem; padrão real (S3/Blob + trigger); evita caminhos do Windows |
| Executor | **KubernetesExecutor** | Isolamento por task (um pod por task), nenhum recurso ocioso |
| DAGs | **git-sync** da branch `dev` (padrão `main`) | Fonte da verdade no Git; variável `airflow_dags_branch` simula ambientes |
| Transformação | **dbt** chamado pelo Airflow | Airflow orquestra, dbt transforma; testes, linhagem e documentação |
| BI | **Power BI** | Pedido pelo cliente; domínio do autor; diretora cética precisa de acabamento |
| Postgres | **Dois** (warehouse e metadata), via **módulo Terraform** | Isola carga OLTP do Airflow de consultas OLAP pesadas ("vizinho barulhento") |
| Branches | GitHub Flow + branch `dev` permanente | `dev` = ambiente de desenvolvimento (git-sync); `main` = o que o avaliador roda |

### Mudanças do ecossistema tratadas
- **MinIO**: a imagem comunitária oficial foi descontinuada (out/2025) e o projeto arquivado (fev/2026). Usada a imagem **Chainguard** (`cgr.dev/chainguard/minio`), fixada por digest. O pipeline só usa a API S3: migra para qualquer S3 trocando o endpoint.
- **Bitnami**: charts/imagens migrados para `bitnamilegacy` (sem atualizações). Postgres escrito em Terraform com a imagem **oficial** `postgres:17`; o subchart Postgres do Airflow foi **desligado**.
- **Helm provider v3**: sintaxe nova (`kubernetes = {}`, `set = [...]`).
- **target-postgres `load_method: overwrite`**: não confiável segundo a comunidade → idempotência garantida por **upsert via chave primária**.

---

## 3. Segurança e segredos

- Nenhuma credencial em código versionado. Fluxo: `terraform.tfvars` (local, ignorado) → Terraform → Kubernetes Secret → variável de ambiente no pod.
- Connections do Airflow via `AIRFLOW_CONN_<ID>` vindas de Secrets (`minio_default`, `warehouse_default`).
- Fernet, API secret e JWT **gerados pelo Terraform** (provider `random`).
- Usuário de serviço **`pipeline-svc`** no MinIO com política de **menor privilégio** (ler/gravar objetos só nos buckets do projeto; não cria buckets — testado: acesso negado).
- Imagens fixadas por **digest** (MinIO, mc, Postgres, base Python).
- Containers **não-root** (MinIO 65532, Postgres 999, pipeline 1000), `allow_privilege_escalation=false`, capabilities removidas.
- `.dockerignore` impede `.env`/`tfvars`/`tfstate` de entrarem nas imagens.
- `.gitattributes` / `.editorconfig`: LF em tudo (scripts em containers Linux).

### Limitações conhecidas (ir para o README)
- `sensitive = true` esconde da tela, mas o **tfstate guarda segredos em texto puro** → nunca versionado; em produção, backend remoto criptografado.
- Kubernetes Secrets são base64, não criptografados em repouso no Kind.
- As **notas do chart do Airflow imprimem a senha do admin** na saída do `plan` (comportamento do chart com `createUserJob`).
- A senha do `pipeline-svc` existe em dois arquivos locais (`tfvars` e `.env`); em produção, cofre único (Vault/Key Vault).
- Logs remotos gravados com a mesma credencial do pipeline; ideal seria usuário dedicado só ao bucket de logs.

### Decisões da revisão de segurança (30/11)
- **Senhas não serão trocadas**: elas não vão para o repositório; o avaliador usa as próprias (a partir do `terraform.tfvars.example`), e o cluster local é descartável. Cuidados mantidos: não reaproveitar as senhas e não mostrar `tfvars`/`.env`/`plan` no vídeo.
- [ ] `dags.gitSync.maxFailures` para tolerar DNS indisponível logo após religar o cluster (baixo risco; entra na próxima mudança de infra).
- **Fora do escopo da entrega** (ir para "Limitações conhecidas e próximos passos" no README):
  - Usuários do Postgres por função (`loader` escreve no raw; `transformer` lê raw e escreve staging/marts; `reader` só lê marts, sem acesso ao staging com dados pessoais) em vez de `banvic_admin` para tudo.
  - `secret_wo` (atributo write-only) no usuário do MinIO, para tirar a senha do state.
  - Backend remoto e criptografado para o tfstate.

---

## 4. Idempotência e resiliência (item 4 do edital)

| Camada | Mecanismo | Evidência |
|---|---|---|
| Infra | Terraform declarativo | 2º `apply`: `0 added, 0 changed, 0 destroyed` |
| Landing | Partição `dt=AAAA-MM-DD`; reenvio sobrescreve o mesmo objeto | `entrega_erp` 2× no mesmo dia |
| Raw (MinIO) | **Overwrite da partição** (apaga e regrava) + contrato validado ANTES de apagar | Log "Particao ... limpa: 7 objetos removidos"; bucket continua com 7 objetos |
| Warehouse | Upsert por chave primária (chave composta em `colaborador_agencia`) | Duas cargas → contagens idênticas |
| Validação | Arquivo × banco por tabela (`_sdc_batched_at >= início da carga`) | 7 tabelas OK no log |
| Retries | 3 tentativas, backoff exponencial (2, 4, 8 min) | `valida_carga`: tentativas 1 ✗, 2 ✗, 3 ✓ após corrigir a infra com o pipeline em andamento |
| Logs | Remote logging no bucket `airflow-logs` | Logs visíveis após o fim dos pods do KubernetesExecutor |
| Pods com falha | `on_finish_action="delete_succeeded_pod"` | Pods que falham ficam para investigação |
| dbt | 57 testes genéricos + 1 singular (warn) + freshness da fonte | `PASS=70 WARN=1 ERROR=0` |

### Incidentes reais (bons para o vídeo/README)
- **DNS na reinicialização**: após religar o cluster, a 1ª tentativa falhou (`Could not resolve host: github.com` no git-sync-init); o retry automático resolveu.
- **Branch apagada**: git-sync apontando para branch já mergeada → `CrashLoopBackOff`; StatefulSet do triggerer não se substitui sozinho quando o pod está quebrado (exige apagar o pod).
- **Data lógica futura**: DAG agendada não executa tasks de execução com data lógica no futuro.

---

## 5. Dados: perfil e achados de qualidade

| Tabela | Linhas | Chave |
|---|---|---|
| agencias | 10 | cod_agencia |
| clientes | 998 | cod_cliente |
| colaborador_agencia | 100 | (cod_colaborador, cod_agencia) |
| colaboradores | 100 | cod_colaborador |
| contas | 999 | num_conta |
| propostas_credito | 2.000 | cod_proposta |
| transacoes | 71.999 | cod_transacao |

**Total: 76.206 registros.** Contagens conferidas em 3 pontos: CSV original, XCom da DAG e Postgres.

### Achados
1. **Cliente órfão `cod_cliente = 528`**: tem conta (nº 528) e **78 transações**, mas não está no cadastro. Tratado como **membro desconhecido** ("Cliente não cadastrado") na `dim_clientes` — nenhuma transação perdida — e alertado por teste singular com `severity: warn`.
2. **Período**: 27/02/2010 a 15/01/2023. Dados param ~4 anos antes de hoje → usar **data de corte** (calculada = última transação), nunca a data atual (daria 100% churn).
3. **2022 concentra metade das transações** (36.506 de 72 mil; 7.777 em 2021). Crescimento real (Pix?) ou artefato dos dados — **investigar antes de concluir**.
4. **Janeiro/2023 incompleto** (15 dias, 559 transações) → flag `mes_parcial`; comparar períodos equivalentes (MTD).
5. **Nenhuma proposta reprovada**: status são etapas de funil (Enviada → Em análise → Validação documentos → Aprovada). Limita análises de aprovação.
6. **15 tipos de transação** agrupados em 7 categorias (Compras, Pix, Saques, Transferências, Depósitos, Pagamentos, Estornos). "Pix Saque" → Saques.
7. Todas as contas e clientes são **PF**; 10 agências (9 físicas + 1 digital), 7 em SP.
8. **Fuso horário**: o ERP grava em UTC; marts convertidos para `America/Sao_Paulo`. Impacto comprovado: **1 cliente** muda de "Ativo" para "Em risco" conforme o fuso (Python/UTC: 665/19/315 × dbt/local: 664/20/315).

---

## 6. Modelagem (dbt)

- **staging** (views): 7 modelos `stg_banvic__*` — tipagem, padronização, UF extraída do endereço por regex, categorias de transação. Dados pessoais (CPF, e-mail, endereço) **restritos ao staging**.
- **marts** (tabelas), modelo estrela:
  - `dim_clientes` (999 = 998 + membro desconhecido; idade e faixa etária na data de corte; sem CPF/e-mail/endereço)
  - `dim_agencias`, `dim_colaboradores` (com agência via vínculo)
  - `dim_datas` (5.113 dias, 2010–2023, anos completos, `mes_parcial`, `apos_data_corte`)
  - `fct_transacoes` (71.999; chaves de cliente/agência/gerente via `contas`; `sentido` e `valor_absoluto`)
  - `fct_propostas_credito` (2.000; `etapa_funil` numérica; `aprovada`)
  - `mart_clientes_mensal` (55.030 linhas, cliente × mês; janela carrega a última transação para meses sem movimento)
- Macros: `to_timestamp_utc`, `to_local`, `data_corte`, `generate_schema_name`.

### Régua de churn (definida com a área comercial)
| Dias sem transação (na referência do mês) | Status | Ação |
|---|---|---|
| 0–29 | Ativo | Manter |
| 30–59 | Em risco | Reativação |
| 60+ | Churn | Recuperação |

Referência = último dia do mês, ou a data de corte no mês parcial.

### Resultados
- **Na data de corte (15/01/2023)**: 664 ativos · 20 em risco · 315 churn.
- **Evolução 2022**: churn de **71% (jan/22) → 31% (dez/22)**; ativos 171 → 667; +257 só de nov para dez/22.

### Divisão dbt × Power BI
- dbt: fatos sobre o dado (régua, data de corte, mês parcial, categorias) — fonte única da verdade, testada e versionada.
- Power BI (DAX): contas que dependem do filtro (razões, MTD vs. período anterior, YoY), hierarquias, formatação. Power Query só para conexão.

---

## 7. LGPD / governança
- Dados **fictícios** (gerados pelo desafio). Nomes que aparecem em prints são fictícios — **avisar na legenda**.
- Minimização: marts sem CPF, e-mail e endereço; o nome permanece pela finalidade comercial (saber quem reativar).
- Linhagem por registro (`_sdc_extracted_at`, `_sdc_batched_at`) e linhagem de modelos (dbt docs).
- Repositório público: publicar apenas agregados.

---

## 8. Evidências (pasta docs/img)

| Arquivo | O que mostra |
|---|---|
| 01-airflow-smoke-test-kubernetes-executor.png | DAG de verificação: git-sync + scheduler + 1 pod por task |
| 02-airflow-ingestao-landing-raw.png | Sensor + descompactação com sucesso |
| 03-minio-raw-particao-dt.png | 7 CSVs em `raw/banvic/dt=2026-11-27/` |
| 04-airflow-xcom-contagem-linhas.png | Contagem por tabela via XCom (multiple_outputs) |
| 05-airflow-valida-carga-retries.png | Validação arquivo × banco, tentativas 1 ✗ 2 ✗ 3 ✓ |
| 06-airflow-dag-completa-6-tasks.png | Pipeline ponta a ponta, 6 tasks na 1ª tentativa (~2 min) |
| 07-dbeaver-regua-churn-data-corte.png | Régua na data de corte |
| 08-dbeaver-evolucao-churn-2022.png | Evolução mensal do churn em 2022 |
| 09-dbeaver-clientes-em-risco-nomes-ficticios.png | Lista de ação "em risco" (**nomes fictícios**) |

| 10-ci-execucao-1-falhas-detectadas.png | CI #1: Terraform (fmt) e DAGs falharam — erros pegos antes do merge |
| 11-ci-execucao-2-sucesso.png | CI #2: os 4 jobs verdes após as correções |
| 12-ci-historico-execucoes.png | Histórico: falha → correção → sucesso no mesmo PR |

> Não publicar: qualquer print com `terraform.tfvars`, `.env` ou saída de `terraform plan` (expõem senhas).

---

## 8.1 CI (GitHub Actions) — `.github/workflows/ci.yml`

Roda a cada PR para `dev`/`main` e a cada push na `main`. Quatro jobs em paralelo, **sem cluster**, com as **mesmas versões** do ambiente:

| Job | Verificação |
|---|---|
| Terraform | `fmt -check -recursive` + `init -backend=false` + `validate` (1.17.2) |
| DAGs | `pytest tests/dags` com Airflow 3.2.2 + providers (constraints oficiais): import sem erros, DAGs presentes, ordem das 6 tasks, retries, `max_active_runs=1`, sensor em `reschedule` |
| dbt | `dbt parse` (credenciais fictícias: parse não conecta no banco) |
| Docker | build da imagem `banvic-pipeline` numa máquina limpa |

**1ª execução falhou e pegou dois problemas reais:**
1. `airflow.tf` fora do padrão do `terraform fmt` (exit code 3).
2. No Airflow 3, `DagBag.get_dag()` consulta o banco de metadados (`no such table: dag` no CI). Correção: ler a estrutura por `dagbag.dags[...]`, sem banco.

2ª execução: 4/4 verdes. Os testes de DAG protegem **decisões de projeto** (retries, sensor não-bloqueante, ordem das etapas) contra regressões futuras.

---

## 9. Para o README: comandos de operação úteis
- Entregar o arquivo do dia: `.\scripts\entrega_erp.ps1 [-Data AAAA-MM-DD]`
- Carregar imagem no Kind (Docker Desktop): `docker save ... --platform linux/amd64 -o x.tar` + `kind load image-archive x.tar --name banvic` (o `kind load docker-image` falha com imagens multiplataforma).
- Destravar release Helm interrompido: `helm history` + `helm rollback <release> <rev>`.
- Pod de StatefulSet preso com configuração ruim: apagar o pod após corrigir.
- Trigger manual: usar data lógica **no passado** (DAG agendada não roda data futura).
