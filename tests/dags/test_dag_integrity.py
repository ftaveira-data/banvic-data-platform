"""
Testes de integridade das DAGs: rodam no CI, sem cluster.

Garantem que as DAGs importam sem erro e que propriedades das quais o
pipeline depende (retries, ordem das tasks, sensor nao-bloqueante) nao
sejam removidas por engano em uma alteracao futura.
"""

from pathlib import Path

import pytest

try:  # Airflow 3.x moveu o DagBag de lugar entre versoes
    from airflow.dag_processing.dagbag import DagBag
except ImportError:  # pragma: no cover
    from airflow.models.dagbag import DagBag

PASTA_DAGS = Path(__file__).resolve().parents[2] / "dags"


@pytest.fixture(scope="session")
def dagbag():
    return DagBag(dag_folder=str(PASTA_DAGS), include_examples=False)


def test_dags_importam_sem_erro(dagbag):
    assert dagbag.import_errors == {}, f"Erros de import: {dagbag.import_errors}"


def test_dags_esperadas_existem(dagbag):
    assert {"banvic_ingestao", "banvic_smoke_test"} <= set(dagbag.dag_ids)


def test_ingestao_tem_as_tasks_na_ordem_certa(dagbag):
    dag = dagbag.get_dag("banvic_ingestao")
    ordem = [
        "espera_export_erp",
        "descompacta_para_raw",
        "marca_inicio_carga",
        "carrega_warehouse",
        "valida_carga",
        "transforma_dbt",
    ]
    assert set(dag.task_ids) == set(ordem)
    for anterior, seguinte in zip(ordem, ordem[1:]):
        assert seguinte in dag.get_task(anterior).downstream_task_ids, (
            f"{anterior} deveria preceder {seguinte}"
        )


def test_ingestao_tem_retries(dagbag):
    dag = dagbag.get_dag("banvic_ingestao")
    for task in dag.tasks:
        assert task.retries >= 1, f"{task.task_id} sem retries"


def test_ingestao_nao_permite_execucoes_concorrentes(dagbag):
    assert dagbag.get_dag("banvic_ingestao").max_active_runs == 1


def test_sensor_nao_bloqueia_worker(dagbag):
    sensor = dagbag.get_dag("banvic_ingestao").get_task("espera_export_erp")
    assert sensor.mode == "reschedule"