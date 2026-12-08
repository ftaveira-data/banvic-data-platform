# BanVic Data Platform

[![CI](https://github.com/ftaveira-data/banvic-data-platform/actions/workflows/ci.yml/badge.svg)](https://github.com/ftaveira-data/banvic-data-platform/actions/workflows/ci.yml)

Infraestrutura e pipeline de dados do **Banco Vitória S.A. (BanVic)**: os exports do ERP chegam a uma landing zone, são carregados num data warehouse e transformados num modelo estrela pronto para o BI, com orquestração, testes de qualidade e monitoramento.

Projeto da **Certificação Data Engineer by Indicium AI**. Toda a plataforma roda localmente num cluster Kubernetes (Kind), provisionado por Terraform.

> **Dados fictícios.** Todos os dados (nomes, CPFs, endereços) foram gerados para o desafio e não correspondem a pessoas reais.

---

## Sumário

1. [Arquitetura](#1-arquitetura)
2. [Como executar](#2-como-executar)
3. [Estratégia de ingestão](#3-estratégia-de-ingestão)
4. [Orquestração](#4-orquestração)
5. [Transformação e modelagem](#5-transformação-e-modelagem)
6. [Idempotência, falhas e monitoramento](#6-idempotência-falhas-e-monitoramento)
7. [Segurança e segredos](#7-segurança-e-segredos)
8. [Qualidade dos dados: achados](#8-qualidade-dos-dados-achados)
9. [Dashboard e análise de alavancas](#9-dashboard-e-análise-de-alavancas)
10. [CI](#10-ci)
11. [Decisões de arquitetura](#11-decisões-de-arquitetura)
12. [Limitações conhecidas e próximos passos](#12-limitações-conhecidas-e-próximos-passos)
13. [Solução de problemas](#13-solução-de-problemas)
14. [Estrutura do repositório](#14-estrutura-do-repositório)

---

## 1. Arquitetura

```mermaid
flowchart LR
    subgraph host["Máquina local"]
        ERP["ERP (simulado)<br/>scripts/entrega_erp"]
        PBI["Power BI"]
    end

    GH["GitHub<br/>DAGs (git-sync)"]

    subgraph kind["Cluster Kind · provisionado por Terraform"]
        subgraph storage["namespace: storage"]
            LAND[("MinIO<br/>landing")]
            RAW[("MinIO<br/>raw")]
            LOGS[("MinIO<br/>airflow-logs")]
        end

        subgraph orch["namespace: orchestration"]
            AF["Airflow 3.2.2<br/>KubernetesExecutor"]
            MEL["pod Meltano"]
            DBT["pod dbt"]
            MDB[("Postgres<br/>metadata")]
        end

        subgraph wh["namespace: warehouse"]
            DW[("Postgres banvic_dw<br/>raw → staging → marts")]
        end
    end

    ERP -- "zip do dia" --> LAND
    GH -- "git-sync" --> AF
    AF -- "1. sensor + 2. descompacta" --> LAND
    AF --> RAW
    AF -- "4. KubernetesPodOperator" --> MEL
    MEL -- "tap-s3-csv" --> RAW
    MEL -- "target-postgres" --> DW
    AF -- "6. KubernetesPodOperator" --> DBT
    DBT --> DW
    AF --- MDB
    AF -. "logs das tasks" .-> LOGS
    DW -- "marts" --> PBI
```

**Fluxo de uma execução diária:**

```
ERP ─► landing/banvic/dt=AAAA-MM-DD/banvic_data.zip
         │
         ▼  DAG banvic_ingestao (todo dia às 05:00)
  1. espera_export_erp     S3KeySensor: espera o zip do dia
  2. descompacta_para_raw  valida o contrato (7 tabelas) e grava os CSVs em raw/banvic/dt=.../
  3. marca_inicio_carga    marca o início da carga (base da validação)
  4. carrega_warehouse     Meltano em pod próprio: MinIO raw → Postgres schema raw (upsert)
  5. valida_carga          confere, tabela a tabela, linhas do arquivo × linhas gravadas
  6. transforma_dbt        dbt em pod próprio: raw → staging → marts + 58 testes
         │
         ▼
  Postgres banvic_dw · marts (modelo estrela) ─► Power BI
```

### Componentes

| Componente | Versão | Papel |
|---|---|---|
| Kind | 0.33 (Kubernetes 1.37) | Cluster local: cada nó é um container Docker |
| Terraform | ≥ 1.6 | Provisiona tudo no cluster (providers kubernetes, helm, minio, random) |
| MinIO | imagem Chainguard (fixada por digest) | Data lake compatível com S3: `landing`, `raw`, `airflow-logs` |
| Postgres | 17 (imagem oficial, fixada por digest) | Duas instâncias: **warehouse** e **metadata do Airflow** |
| Apache Airflow | 3.2.2 (chart oficial 1.22.0) | Orquestração com KubernetesExecutor |
| Meltano | 4.4.1 | Extração e carga: `tap-s3-csv` → `target-postgres` 0.8.1 |
| dbt | dbt-core 1.12.7 / dbt-postgres 1.11.0 | Transformação, testes e documentação |
| GitHub Actions | — | CI a cada pull request |

### Portas expostas (somente em `127.0.0.1`)

| Serviço | Endereço |
|---|---|
| Airflow | http://localhost:8080 |
| MinIO Console | http://localhost:9001 |
| MinIO API (S3) | http://localhost:9000 |
| Postgres warehouse | `localhost:5432` · banco `banvic_dw` |

---

## 2. Como executar

### Pré-requisitos

| Ferramenta | Observação |
|---|---|
| Docker Desktop (ou Docker Engine) | **Mínimo de 8 GB** de memória disponíveis para o Docker |
| [kind](https://kind.sigs.k8s.io/) | 0.33 ou superior |
| kubectl | |
| Terraform | 1.6 ou superior |
| git | |

No Windows, todos podem ser instalados com `winget` (`Kubernetes.kind`, `Kubernetes.kubectl`, `Hashicorp.Terraform`). Os comandos abaixo estão em **PowerShell**; as diferenças para Linux/macOS estão indicadas.

### Passo 1: clonar o repositório

```powershell
git clone https://github.com/ftaveira-data/banvic-data-platform.git
cd banvic-data-platform
```

### Passo 2: criar o cluster

```powershell
kind create cluster --config infra/kind/kind-config.yaml
kubectl get nodes
```

O nó `banvic-control-plane` deve aparecer como `Ready`.

### Passo 3: construir a imagem do pipeline e entregá-la ao cluster

A imagem `banvic-pipeline` contém o Meltano e o dbt, cada um em seu ambiente Python.

```powershell
docker build -f docker/Dockerfile -t banvic-pipeline:0.4.0 .
docker save banvic-pipeline:0.4.0 --platform linux/amd64 -o banvic-pipeline.tar
kind load image-archive banvic-pipeline.tar --name banvic
Remove-Item banvic-pipeline.tar        # Linux/macOS: rm banvic-pipeline.tar
```

> O `kind load docker-image` costuma falhar no Docker Desktop com imagens multiplataforma; por isso o caminho via arquivo.

Opcional, mas recomendado (evita que a primeira instalação do Airflow estoure o tempo baixando 1 GB):

```powershell
docker exec banvic-control-plane crictl pull apache/airflow:3.2.2
```

### Passo 4: configurar os segredos

```powershell
Copy-Item infra/terraform/terraform.tfvars.example infra/terraform/terraform.tfvars
Copy-Item .env.example .env
```

Preencha os dois arquivos com senhas fortes (nenhum deles vai para o Git):

- `infra/terraform/terraform.tfvars`: senhas do MinIO, do warehouse, do metadata DB e do admin do Airflow.
- `.env`: a **mesma** senha de `minio_pipeline_password`, usada pelo script que simula o ERP.

Para gerar uma senha no PowerShell:

```powershell
-join ((48..57) + (65..90) + (97..122) | Get-Random -Count 24 | ForEach-Object { [char]$_ })
```

Linux/macOS: `openssl rand -base64 18 | tr -dc 'A-Za-z0-9'`.

> Use apenas letras e números: as senhas compõem URLs de conexão.

> **Salve os dois arquivos antes do próximo passo.** O Terraform lê o arquivo do disco, não o que está aberto no editor. As aspas do `terraform.tfvars` fazem parte da sintaxe e não da senha.

Logins que você vai usar:

| Onde | Usuário | Senha |
|---|---|---|
| MinIO Console (http://localhost:9001) | valor de `minio_root_user` | `minio_root_password` |
| Airflow (http://localhost:8080) | `admin` | `airflow_admin_password` |
| Warehouse (`localhost:5432`, banco `banvic_dw`) | `banvic_admin` | `warehouse_db_password` |

### Passo 5: provisionar a plataforma

```powershell
cd infra/terraform
terraform init
terraform apply -target="kubernetes_deployment_v1.minio" -target="kubernetes_service_v1.minio"
terraform apply
cd ../..
```

O primeiro `apply` sobe só o MinIO; o segundo cria todo o resto (buckets, usuário de serviço, Postgres, Airflow). A separação existe porque o provider do MinIO precisa do MinIO **no ar** para configurar buckets e usuários (ver [limitações](#12-limitações-conhecidas-e-próximos-passos)).

A instalação do Airflow leva alguns minutos. Ao final, o Terraform mostra os endereços de acesso:

```
acessos = {
  "minio_api"     = "http://localhost:9000"
  "minio_console" = "http://localhost:9001"
  "warehouse"     = "localhost:5432 | banco: banvic_dw | usuario: banvic_admin"
}
```

Confira:

```powershell
kubectl get pods -A
```

### Passo 6: executar o pipeline

1. Abra o **Airflow** em http://localhost:8080 e entre com `admin` e a senha `airflow_admin_password` do `terraform.tfvars`. Em até 1 minuto as DAGs `banvic_ingestao` e `banvic_smoke_test` aparecem (sincronizadas do GitHub).
2. **Ative** a DAG `banvic_ingestao`.
3. **Simule o ERP** entregando o export de uma data (no passado ou hoje). Rode **na raiz do repositório**, onde ficam `scripts/` e o `.env`:

   ```powershell
   .\scripts\entrega_erp.ps1 -Data 2026-11-27
   ```

   Se o PowerShell bloquear scripts: `Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned`.

   <details>
   <summary>Linux/macOS (equivalente)</summary>

   ```bash
   set -a; source .env; set +a
   DATA=2026-11-27
   docker run --rm --network kind \
     -e "MC_HOST_banvic=http://${MINIO_PIPELINE_USER}:${MINIO_PIPELINE_PASSWORD}@banvic-control-plane:30900" \
     -e "MC_CONFIG_DIR=/tmp/.mc" \
     -v "$PWD/data/source:/origem:ro" \
     cgr.dev/chainguard/minio-client@sha256:fac83a05890847b4af12e406018088d54f16f1d53e6e39cb68e56591be6e5b3a \
     cp /origem/banvic_data.zip "banvic/landing/banvic/dt=${DATA}/banvic_data.zip"
   ```
   </details>

4. No Airflow, clique em **Acionar** na `banvic_ingestao` e escolha a **mesma data lógica** (ex.: `2026-11-27`). As 6 tasks devem terminar em verde em cerca de 2 minutos.

> **Datas no futuro não executam:** a DAG é agendada, e o Airflow não roda tasks de uma execução cuja data lógica ainda não chegou.

### Passo 7: verificar os dados no destino

```powershell
kubectl exec -n warehouse deploy/warehouse -- psql -U banvic_admin -d banvic_dw -c "select status_cliente, count(*) from marts.mart_clientes_mensal where mes_da_data_corte group by 1 order by 2 desc;"
```

Resultado esperado: **664** ativos, **315** em churn, **20** em risco.

Também é possível conectar um cliente SQL (DBeaver) ou o **Power BI** em `localhost:5432`, banco `banvic_dw`, schema `marts`.

### Destruir o ambiente

```powershell
kind delete cluster --name banvic
```

Apaga tudo. Para recriar, repita a partir do passo 2 (o `terraform.tfstate` antigo deve ser removido antes: `Remove-Item infra/terraform/terraform.tfstate*`).

---

## 3. Estratégia de ingestão

### O sistema de origem entrega; o pipeline reage

O `banvic_data.zip` simula o **export diário de um ERP on-premise**. Em empresas reais, o pipeline não lê o sistema legado diretamente: o sistema **envia** o arquivo para uma landing zone (via SFTP, agente ou upload agendado), e o pipeline reage à chegada. O script `scripts/entrega_erp.ps1` faz o papel desse envio. Assim, o pipeline conhece apenas a landing zone: trocar o ERP não muda a DAG.

### Camadas

| Camada | Onde | Conteúdo |
|---|---|---|
| **landing** | MinIO `landing/banvic/dt=AAAA-MM-DD/` | O zip exatamente como o ERP entregou |
| **raw (lake)** | MinIO `raw/banvic/dt=AAAA-MM-DD/` | Os 7 CSVs extraídos, por data |
| **raw (warehouse)** | Postgres `raw` | As tabelas carregadas pelo Meltano, com metadados de carga |
| **staging** | Postgres `staging` (views) | Tipado e padronizado, sem regra de negócio |
| **marts** | Postgres `marts` (tabelas) | Modelo estrela consumido pelo BI |

O particionamento `dt=AAAA-MM-DD` (padrão Hive) preserva o histórico: qualquer dia pode ser reprocessado a partir do arquivo original.

### Por que Meltano (e não Embulk)

| | Meltano | Embulk |
|---|---|---|
| Base | Python, protocolo Singer (centenas de conectores) | Java/JRuby |
| Configuração | `meltano.yml` declarativo | `config.yml` (in → filter → out) |
| Integração com dbt | Nativa | Não tem |
| Estado incremental | Gerenciado | Manual |

### Configuração (`meltano/meltano.yml`)

- **Extractor `tap-s3-csv`** apontado para o MinIO (`aws_endpoint_url`), lendo **apenas a partição do dia** (`search_prefix: banvic/dt=${BANVIC_DT}`).
- **Loader `target-postgres`** gravando no schema `raw`, com `add_record_metadata` (colunas `_sdc_extracted_at`, `_sdc_batched_at`: linhagem por registro).
- **Chave primária por tabela** (`key_properties`), o que transforma a carga em **upsert**: reprocessar o mesmo dia atualiza as linhas em vez de duplicá-las. Na tabela de vínculo `colaborador_agencia`, a chave é **composta**.
- Nenhum endereço ou credencial no arquivo: tudo chega por variáveis de ambiente (`TAP_S3_CSV_*`, `TARGET_POSTGRES_*`, `BANVIC_DT`). O mesmo `meltano.yml` funciona no teste local e no cluster.
- Plugins instalados **na construção da imagem**: o pod sobe pronto, sem depender da internet.

---

## 4. Orquestração

DAG: [`dags/banvic_ingestao.py`](dags/banvic_ingestao.py) · agendamento diário às 05:00 · `catchup=False` · `max_active_runs=1`.

| Task | Operador | Detalhes |
|---|---|---|
| `espera_export_erp` | `S3KeySensor` | `mode="reschedule"` (libera o worker entre verificações), verifica a cada 60 s, desiste em 6 h |
| `descompacta_para_raw` | `@task` | Valida o **contrato** (as 7 tabelas esperadas) **antes** de tocar no raw; sobrescreve a partição inteira; devolve a contagem de linhas por tabela (XCom) |
| `marca_inicio_carga` | `@task` | Registra o instante de início da carga |
| `carrega_warehouse` | `KubernetesPodOperator` | Pod com a imagem `banvic-pipeline` rodando o Meltano |
| `valida_carga` | `@task` | Compara, por tabela, as linhas do arquivo com as gravadas nesta execução; falha em qualquer divergência |
| `transforma_dbt` | `KubernetesPodOperator` | Mesma imagem, rodando `dbt build` (modelos + testes) |

- **KubernetesExecutor**: cada task roda num pod próprio. Uma task que estoura memória derruba só o seu pod.
- O dbt só roda **depois** da validação: dados divergentes nunca chegam aos marts; o BI continua com a última versão boa.
- As credenciais chegam aos pods por **Secrets** (`env_from`) e as Connections do Airflow por variáveis `AIRFLOW_CONN_*`. Nenhuma senha no código da DAG.
- As DAGs são entregues por **git-sync** a partir da branch definida em `airflow_dags_branch` (padrão: `main`).

![DAG completa](docs/img/06-airflow-dag-completa-6-tasks.png)

---

## 5. Transformação e modelagem

Projeto dbt em [`dbt/`](dbt/): 14 modelos, 57 testes genéricos, 1 teste singular e verificação de atualidade (freshness) da fonte.

### Staging (views)

Um modelo por tabela (`stg_banvic__*`): tipagem, padronização, conversão de datas, UF do cliente extraída do endereço e agrupamento dos 15 tipos de transação em 7 categorias.

### Marts (tabelas): modelo estrela

```
                    dim_clientes
                         │
  dim_agencias ──── fct_transacoes ──── dim_colaboradores
                         │
                     dim_datas
```

| Modelo | Grão | Destaques |
|---|---|---|
| `fct_transacoes` | uma transação | Chaves de cliente, agência e gerente trazidas da conta; `sentido` (entrada/saída) e `valor_absoluto` |
| `fct_propostas_credito` | uma proposta | `etapa_funil` numérica (ordem real do funil) |
| `dim_clientes` | um cliente | Idade e faixa etária na data de corte; inclui membro "Cliente não cadastrado" |
| `dim_agencias` | uma agência | |
| `dim_colaboradores` | um colaborador | Agência onde trabalha |
| `dim_datas` | um dia (2010–2023) | Anos completos; marca o **mês parcial** e os dias após a data de corte |
| `mart_clientes_mensal` | cliente × mês | Transações, valor movimentado, dias sem transação e **status de churn** |

### Régua de churn

Definida com a área comercial, a partir dos dias sem transação na data de referência de cada mês:

| Dias sem transação | Status | Ação comercial |
|---|---|---|
| 0 a 29 | **Ativo** | Manter |
| 30 a 59 | **Em risco** | Reativação |
| 60 ou mais | **Churn** | Recuperação |

- A referência é a **data de corte** (última transação registrada, 15/01/2023), calculada pelo dbt e nunca fixa: os dados terminam anos antes de hoje, e usar a data atual classificaria 100% dos clientes como churn.
- Datas convertidas de UTC para o horário de **São Paulo**: na régua de 30/60 dias, o fuso decide de que lado do limite o cliente fica (comprovado: 1 cliente muda de faixa conforme o fuso).

**Na data de corte:** 664 ativos · 20 em risco · 315 em churn. **Em 2022**, o churn caiu de 71% (janeiro) para 31% (dezembro).

![Evolução do churn em 2022](docs/img/08-dbeaver-evolucao-churn-2022.png)

### O que fica no dbt e o que fica no Power BI

- **dbt:** fatos sobre o dado (régua, data de corte, mês parcial, categorias). Uma única definição, testada e versionada, usada por qualquer ferramenta.
- **Power BI (DAX):** contas que dependem do filtro do usuário (razões, comparações de períodos), hierarquias e formatação.

---

## 6. Idempotência, falhas e monitoramento

### Idempotência em todas as camadas

| Camada | Mecanismo |
|---|---|
| Infraestrutura | Terraform declarativo: reaplicar não altera nada |
| Landing | Partição por data: reenviar o arquivo do dia sobrescreve o mesmo objeto |
| Raw (MinIO) | A partição do dia é **apagada e regravada** inteira (após validar o contrato) |
| Warehouse | **Upsert** por chave primária |
| Marts | dbt recria as tabelas a partir do raw |

Reexecutar o pipeline para o mesmo dia produz exatamente o mesmo resultado.

### Tratamento de falhas

- **Retries:** 3 tentativas com backoff exponencial (2, 4 e 8 minutos).
- **Validação de integridade:** a carga é comparada ao arquivo, tabela a tabela, a cada execução.
- **Contrato de dados:** um export incompleto falha com erro claro, sem apagar o raw do dia.
- **Pods com falha preservados** para investigação (`on_finish_action="delete_succeeded_pod"`).
- **Execução única:** `max_active_runs=1` impede cargas concorrentes.

![Validação com retries](docs/img/05-airflow-valida-carga-retries.png)

*A validação falhou duas vezes por configuração ausente; após a correção, a terceira tentativa passou sozinha.*

### Monitoramento

- **Interface do Airflow:** estado de cada execução e task.
- **Logs remotos** no bucket `airflow-logs`: os logs sobrevivem ao fim dos pods do KubernetesExecutor.
- **Testes do dbt** a cada execução (unicidade, nulos, relacionamentos, valores aceitos).
- **Freshness da fonte:** `dbt source freshness` alerta com mais de 26 h sem carga e falha com mais de 50 h.
- **Alerta de qualidade** não bloqueante para clientes ausentes do cadastro (teste singular com `severity: warn`).

---

## 7. Segurança e segredos

- **Nenhuma credencial no repositório.** Fluxo: `terraform.tfvars` (local, ignorado pelo Git) → Terraform → Kubernetes Secret → variável de ambiente no pod.
- Chaves internas do Airflow (Fernet, API, JWT) **geradas pelo Terraform**.
- **Menor privilégio no MinIO:** o usuário `pipeline-svc` só lê e grava objetos nos buckets do projeto; não cria nem apaga buckets.
- Imagens fixadas por **digest** (mesma imagem byte a byte em qualquer máquina).
- Containers **sem root**, sem escalonamento de privilégio e sem capabilities.
- `.dockerignore` impede `.env`, `tfvars` e `tfstate` de entrarem nas imagens.
- Portas publicadas **somente em `127.0.0.1`**.

### LGPD

- CPF, e-mail e endereço ficam **restritos ao staging**. Os marts (consumidos pelo BI) não os contêm: **minimização de dados**. O nome do cliente permanece pela finalidade comercial (saber quem reativar).
- Linhagem por registro (`_sdc_*`) e por modelo (`dbt docs`).
- Publicação apenas de dados agregados.

---

## 8. Qualidade dos dados: achados

| # | Achado | Tratamento |
|---|---|---|
| 1 | **Cliente 528**: tem conta e 78 transações, mas não está no cadastro | Membro desconhecido na `dim_clientes` (nenhuma transação perdida) + alerta permanente |
| 2 | Dados vão de **27/02/2010 a 15/01/2023** | Data de corte calculada |
| 3 | **2022 concentra metade das transações** (36.506 de 72 mil). A causa é um **lote atípico**: cerca de 18 mil transações entre 20h e 22h de 29/12/2022 (28% de todo o histórico), contra 40 a 420 por hora no resto do dia | Marcado, não apagado: seed `incidentes_dados` → coluna `transacao_atipica` na `fct_transacoes`. O Power BI exclui essas transações dos KPIs de volume. A régua de churn quase não muda (sem o dia 29 inteiro: 631 ativos, 43 em risco, 325 churn) |
| 4 | **Janeiro/2023 incompleto** (15 dias) | Marcação de mês parcial; comparar períodos equivalentes |
| 5 | **Nenhuma proposta reprovada**: os status são etapas de funil | Limita análises de aprovação de crédito |
| 6 | Horários gravados em **UTC** | Conversão para o horário de São Paulo |

**Contagens conferidas em três pontos** (CSV de origem, contagem da DAG e banco): 76.206 registros, sem perdas nem duplicatas.

---

## 9. Dashboard e análise de alavancas

Além do pipeline, a entrega inclui o painel comercial e a resposta à pergunta da CEO.

**Dashboard (Power BI, `powerbi/banvic_power_bi.pbix`)**: 5 páginas sobre o schema `marts`, com cada gráfico intitulado pela pergunta que responde. A documentação completa (páginas, modelo semântico, medidas DAX e regras) está em **[`docs/dashboard.md`](docs/dashboard.md)**.

| Página | Pergunta |
|---|---|
| Visão comercial | Os clientes estão usando mais o banco? |
| Churn e retenção | Estamos mantendo os clientes ativos? |
| Onde agir | Onde e com quem agir agora? |
| Alavancas | Onde investir no próximo trimestre? |

**Análise de alavancas (`analysis/`)**: regressão logística sobre fotos mensais da base (2016–2022), que compara clientes da mesma época e mede, com intervalo de confiança de 95%, quanto cada fator muda a chance de o cliente continuar ativo em 90 dias. Desenho, resultados e leitura estão em **[`analysis/README.md`](analysis/README.md)**.

Principais respostas:

- **As transações por cliente não cresceram:** ficaram entre 4 e 5 por mês de 2013 a 2022.
- **31,5% da base está em churn** na data de corte.
- **Nenhuma alavanca de produto (Pix, crédito, cross-sell) tem efeito comprovado.** O "efeito do Pix" (+10,4 p.p.) desaparece quando se comparam clientes da mesma época: era efeito do tempo, e não do produto.
- **Os efeitos comprovados são de perfil e canal:** o engajamento cai com o tempo de casa, e a Agência Digital retém menos que as físicas quando se comparam clientes de mesmo perfil.
- **Para garantir retorno:** um piloto com grupo de controle sorteado.

---

## 10. CI

[`.github/workflows/ci.yml`](.github/workflows/ci.yml): quatro verificações em paralelo a cada pull request, **sem precisar do cluster**, com as mesmas versões do ambiente.

| Job | Verifica |
|---|---|
| Terraform | Formatação (`fmt -check`) e validade (`validate`) |
| DAGs | Testes de integridade ([`tests/dags`](tests/dags)): import sem erros, ordem das 6 tasks, retries, execução única e sensor não bloqueante |
| dbt | `dbt parse`: referências e testes válidos |
| Docker | Construção da imagem `banvic-pipeline` numa máquina limpa |

Os testes de DAG protegem decisões de projeto contra alterações acidentais no futuro.

---

## 11. Decisões de arquitetura

| Decisão | Por quê |
|---|---|
| **Kind** (Kubernetes local) | Os nós são containers Docker: leve e reproduzível |
| **Entrega via bucket** (e não pasta montada) | Desacopla a origem; é o padrão de nuvem (S3/Blob + gatilho); independe do sistema operacional |
| **Dois Postgres** (warehouse e metadata) | Consultas pesadas do BI não disputam recursos com o Airflow ("vizinho barulhento") |
| **Módulo Terraform** para o Postgres | Um código, duas instâncias com parâmetros diferentes |
| **KubernetesExecutor** | Isolamento por task, nenhum recurso ocioso |
| **git-sync** | O Git é a fonte da verdade das DAGs; a branch é configurável |
| **Meltano e dbt na mesma imagem**, em ambientes Python separados | Uma imagem para o pipeline, sem conflito de dependências |
| **Power BI** | Ferramenta pedida pelo cliente |

### Mudanças recentes do ecossistema que influenciaram o projeto

- **MinIO:** a imagem comunitária oficial foi descontinuada (2025) e o projeto, arquivado (2026). Usamos a imagem mantida pela **Chainguard**. Como o pipeline usa apenas a API S3, migrar para outro armazenamento compatível exige só trocar o endpoint.
- **Bitnami:** os charts e imagens gratuitos passaram para um repositório sem atualizações. Por isso o Postgres foi escrito em Terraform com a **imagem oficial**, e o Postgres embutido no chart do Airflow foi desligado.
- **`target-postgres`:** a opção `load_method: overwrite` não é confiável; a idempotência é garantida por upsert.

---

## 12. Limitações conhecidas e próximos passos

Esta é uma prova de conceito local. Num ambiente de produção, os próximos passos seriam:

| Limitação atual | Em produção |
|---|---|
| O `terraform.tfstate` fica local e guarda segredos em texto puro (por isso nunca é versionado) | Backend remoto e criptografado (S3 + KMS, Azure Storage) |
| Secrets do Kubernetes em base64, sem criptografia em repouso no Kind | Cofre de segredos (Vault, Key Vault) com External Secrets |
| Todos os componentes usam o mesmo usuário do Postgres | Usuários por função: carga (escreve no raw), transformação (lê raw, escreve staging/marts) e leitura (só marts) |
| A senha do usuário do MinIO fica no state | Atributo write-only (`secret_wo`) |
| O provider do MinIO depende do MinIO criado pelo próprio Terraform (daí o `apply` em duas etapas) | Separar em duas camadas de Terraform: plataforma e configuração |
| As notas do chart do Airflow exibem a senha do admin na saída do `plan` | Autenticação via SSO/OIDC, sem usuário local |
| Logs gravados com a mesma credencial do pipeline | Usuário dedicado ao bucket de logs |
| Script de entrega do ERP apenas em PowerShell | Script multiplataforma |

---

## 13. Solução de problemas

| Sintoma | Causa e solução |
|---|---|
| `kind load docker-image` falha com `content digest ... not found` | Imagem multiplataforma no Docker Desktop. Use `docker save` + `kind load image-archive` (passo 3) ou `docker exec banvic-control-plane crictl pull <imagem>` |
| `terraform apply` do Airflow passa de 15 min | Veja `kubectl get pods -n orchestration`. Pod em `CrashLoopBackOff`: confira os logs do container `git-sync` (branch inexistente?) |
| `another operation (install/upgrade/rollback) is in progress` | Um `apply` foi interrompido. `helm history airflow -n orchestration` e `helm rollback airflow <última revisão boa> -n orchestration` |
| `airflow-triggerer-0` continua quebrado após corrigir a configuração | StatefulSets não substituem pods quebrados: `kubectl delete pod airflow-triggerer-0 -n orchestration` |
| A primeira task falha após religar a máquina (`Could not resolve host`) | DNS do cluster ainda subindo; o retry automático resolve |
| Execução manual fica "Executando" com tasks sem status | Data lógica no futuro. Use uma data passada |
| DAG nova não aparece | O Airflow procura arquivos novos a cada 30 s; confirme que o commit está na branch sincronizada |
| `SignatureDoesNotMatch` no `terraform apply`, ou `invalid login` no MinIO/Airflow | O cluster foi criado com senhas diferentes das que estão hoje no `terraform.tfvars` (ex.: arquivo não salvo antes do primeiro `apply`). Salve o arquivo, rode `kind delete cluster --name banvic`, apague `terraform.tfstate*` e refaça a partir do passo 2 |
| `.\scripts\entrega_erp.ps1` não é reconhecido | O terminal não está na raiz do repositório (ex.: ficou em `infra/terraform`). Volte com `cd` para a raiz |

---

## 14. Estrutura do repositório

```
banvic-data-platform/
├── .github/workflows/ci.yml      CI (GitHub Actions)
├── analysis/                     Análise estatística das alavancas (Python)
├── dags/                         DAGs do Airflow
├── data/source/                  Export de exemplo do ERP (banvic_data.zip)
├── dbt/                          Projeto dbt (staging, marts, testes, macros)
├── docker/Dockerfile             Imagem banvic-pipeline (Meltano + dbt)
├── docs/                         Evidências, notas e documentação do dashboard
├── infra/
│   ├── kind/kind-config.yaml     Cluster local
│   └── terraform/                Toda a plataforma (+ módulo postgres e values do Airflow)
├── meltano/meltano.yml           Extração e carga
├── powerbi/                      Dashboard (banvic_power_bi.pbix), tema e ícones
├── scripts/entrega_erp.ps1       Simulação do ERP
├── tests/dags/                   Testes de integridade das DAGs
├── .env.example                  Modelo de variáveis locais
└── README.md
```

---

## Autor

**Francisco Taveira** · [github.com/ftaveira-data](https://github.com/ftaveira-data)
