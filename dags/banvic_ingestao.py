"""
Ingestao diaria do export do ERP do BanVic.

Fluxo:
    1. espera o zip do dia em s3://landing/banvic/dt=<ds>/banvic_data.zip
    2. valida o contrato (7 tabelas) e grava cada CSV em
       s3://raw/banvic/dt=<ds>/<tabela>.csv, sobrescrevendo a particao inteira
    3. marca o inicio da carga
    4. roda o Meltano (imagem banvic-pipeline) num pod dedicado:
       MinIO raw -> Postgres schema raw, com upsert por chave primaria
    5. valida que cada tabela recebeu exatamente as linhas do arquivo
"""

from __future__ import annotations

import csv
import io
import logging
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import PurePosixPath

from airflow.providers.amazon.aws.hooks.s3 import S3Hook
from airflow.providers.amazon.aws.sensors.s3 import S3KeySensor
from airflow.providers.cncf.kubernetes.operators.pod import KubernetesPodOperator
from airflow.providers.postgres.hooks.postgres import PostgresHook
from airflow.sdk import dag, task
from kubernetes.client import models as k8s

log = logging.getLogger(__name__)

MINIO_CONN_ID = "minio_default"
WAREHOUSE_CONN_ID = "warehouse_default"
BUCKET_LANDING = "landing"
BUCKET_RAW = "raw"
PREFIXO = "banvic"

# Imagem do pipeline (carregada no cluster com kind load)
IMAGEM_PIPELINE = "banvic-pipeline:0.4.0"

# Contrato de dados: o export do ERP deve conter exatamente estas tabelas
TABELAS_ESPERADAS = {
    "agencias",
    "clientes",
    "colaborador_agencia",
    "colaboradores",
    "contas",
    "propostas_credito",
    "transacoes",
}

default_args = {
    "owner": "engenharia-dados",
    "retries": 3,
    "retry_delay": timedelta(minutes=2),
    "retry_exponential_backoff": True,
}


@dag(
    dag_id="banvic_ingestao",
    description="Ingestao diaria do export do ERP: landing -> raw (MinIO) -> raw (Postgres)",
    schedule="0 5 * * *",  # todo dia as 05:00
    start_date=datetime(2026, 11, 25),
    catchup=False,
    max_active_runs=1,
    default_args=default_args,
    tags=["banvic", "ingestao"],
)
def banvic_ingestao():
    espera_export = S3KeySensor(
        task_id="espera_export_erp",
        aws_conn_id=MINIO_CONN_ID,
        bucket_name=BUCKET_LANDING,
        bucket_key=PREFIXO + "/dt={{ ds }}/banvic_data.zip",
        mode="reschedule",
        poke_interval=60,
        timeout=60 * 60 * 6,
    )

    @task
    def descompacta_para_raw(ds: str | None = None) -> dict[str, int]:
        hook = S3Hook(aws_conn_id=MINIO_CONN_ID)
        chave_zip = f"{PREFIXO}/dt={ds}/banvic_data.zip"
        prefixo_raw = f"{PREFIXO}/dt={ds}/"

        conteudo = hook.get_key(chave_zip, bucket_name=BUCKET_LANDING).get()["Body"].read()
        with zipfile.ZipFile(io.BytesIO(conteudo)) as zf:
            csvs = {
                PurePosixPath(nome).name: zf.read(nome)
                for nome in zf.namelist()
                if nome.lower().endswith(".csv")
            }

        tabelas = {PurePosixPath(nome).stem for nome in csvs}
        faltando = TABELAS_ESPERADAS - tabelas
        inesperadas = tabelas - TABELAS_ESPERADAS
        if faltando:
            raise ValueError(f"Export de {ds} incompleto. Tabelas ausentes: {sorted(faltando)}")
        if inesperadas:
            log.warning("Tabelas nao previstas no contrato serao ignoradas: %s", sorted(inesperadas))

        existentes = hook.list_keys(bucket_name=BUCKET_RAW, prefix=prefixo_raw)
        if existentes:
            hook.delete_objects(bucket=BUCKET_RAW, keys=existentes)
            log.info("Particao %s limpa: %d objetos removidos", prefixo_raw, len(existentes))

        linhas_por_tabela: dict[str, int] = {}
        for nome, dados in csvs.items():
            tabela = PurePosixPath(nome).stem
            if tabela not in TABELAS_ESPERADAS:
                continue
            hook.load_bytes(dados, key=prefixo_raw + nome, bucket_name=BUCKET_RAW, replace=True)
            linhas = sum(1 for _ in csv.reader(io.StringIO(dados.decode("utf-8")))) - 1
            linhas_por_tabela[tabela] = linhas
            log.info("%s: %d linhas gravadas em s3://%s/%s%s", tabela, linhas, BUCKET_RAW, prefixo_raw, nome)

        return linhas_por_tabela

    @task
    def marca_inicio_carga() -> str:
        # UTC sem fuso, no mesmo formato da coluna _sdc_batched_at do target
        inicio = datetime.now(timezone.utc).replace(tzinfo=None).isoformat()
        log.info("Inicio da carga: %s (UTC)", inicio)
        return inicio

    carrega_warehouse = KubernetesPodOperator(
        task_id="carrega_warehouse",
        name="banvic-meltano",
        namespace="orchestration",
        image=IMAGEM_PIPELINE,
        image_pull_policy="IfNotPresent",  # a imagem e local: nunca buscar no Docker Hub
        cmds=["meltano"],
        arguments=["run", "tap-s3-csv", "target-postgres", "--full-refresh"],
        # Configuracao nao secreta (templated: {{ ds }} vira a data da execucao)
        env_vars={
            "BANVIC_DT": "{{ ds }}",
            "TAP_S3_CSV_AWS_ENDPOINT_URL": "http://minio.storage.svc.cluster.local:9000",
            "TARGET_POSTGRES_HOST": "warehouse.warehouse.svc.cluster.local",
            "TARGET_POSTGRES_PORT": "5432",
        },
        # Credenciais: todas as chaves do Secret viram variaveis de ambiente
        env_from=[k8s.V1EnvFromSource(secret_ref=k8s.V1SecretEnvSource(name="banvic-pipeline-env"))],
        container_resources=k8s.V1ResourceRequirements(
            requests={"cpu": "250m", "memory": "512Mi"},
            limits={"memory": "1Gi"},
        ),
        get_logs=True,  # o log do Meltano aparece no log da task (e vai para o MinIO)
        on_finish_action="delete_succeeded_pod",  # pods com falha ficam para investigacao
    )

    transforma_dbt = KubernetesPodOperator(
        task_id="transforma_dbt",
        name="banvic-dbt",
        namespace="orchestration",
        image=IMAGEM_PIPELINE,
        image_pull_policy="IfNotPresent",
        cmds=["/opt/dbt/bin/dbt"],
        # build = roda os modelos E os testes, na ordem do grafo de dependencias
        arguments=["build"],
        env_vars={
            "DBT_HOST": "warehouse.warehouse.svc.cluster.local",
            "DBT_PORT": "5432",
        },
        env_from=[k8s.V1EnvFromSource(secret_ref=k8s.V1SecretEnvSource(name="banvic-pipeline-env"))],
        container_resources=k8s.V1ResourceRequirements(
            requests={"cpu": "250m", "memory": "512Mi"},
            limits={"memory": "1Gi"},
        ),
        get_logs=True,
        on_finish_action="delete_succeeded_pod",
    )        

    @task
    def valida_carga(linhas_arquivo: dict[str, int], inicio_carga: str) -> None:
        hook = PostgresHook(postgres_conn_id=WAREHOUSE_CONN_ID)
        divergencias = {}

        for tabela, esperado in sorted(linhas_arquivo.items()):
            # O nome da tabela vem do contrato (lista fechada), nunca de entrada externa
            if tabela not in TABELAS_ESPERADAS:
                raise ValueError(f"Tabela fora do contrato: {tabela}")
            carregado = hook.get_first(
                f"SELECT COUNT(*) FROM raw.{tabela} WHERE _sdc_batched_at >= %s",
                parameters=(inicio_carga,),
            )[0]
            situacao = "OK" if carregado == esperado else "DIVERGENTE"
            log.info("%-20s arquivo=%7d  carregado=%7d  %s", tabela, esperado, carregado, situacao)
            if carregado != esperado:
                divergencias[tabela] = {"arquivo": esperado, "carregado": carregado}

        if divergencias:
            raise ValueError(f"Carga divergente do arquivo de origem: {divergencias}")
        log.info("Validacao concluida: %d tabelas conferidas, nenhuma divergencia.", len(linhas_arquivo))

    linhas = descompacta_para_raw()
    inicio = marca_inicio_carga()
    validacao = valida_carga(linhas, inicio)

    espera_export >> linhas >> inicio >> carrega_warehouse >> validacao >> transforma_dbt


banvic_ingestao()