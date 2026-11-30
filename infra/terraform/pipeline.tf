# ---------------------------------------------------------------------------
# Credenciais do pod Meltano (KubernetesPodOperator), em formato de variaveis
# de ambiente que o Meltano reconhece pelo nome do plugin
# ---------------------------------------------------------------------------
resource "kubernetes_secret_v1" "pipeline_env" {
  metadata {
    name      = "banvic-pipeline-env"
    namespace = local.airflow_namespace
    labels    = merge(local.common_labels, { "app.kubernetes.io/name" = "banvic-pipeline" })
  }

  data = {
    TAP_S3_CSV_AWS_ACCESS_KEY_ID     = minio_iam_user.pipeline.name
    TAP_S3_CSV_AWS_SECRET_ACCESS_KEY = var.minio_pipeline_password
    TARGET_POSTGRES_USER             = module.warehouse.username
    TARGET_POSTGRES_PASSWORD         = var.warehouse_db_password
    DBT_USER                         = module.warehouse.username
    DBT_PASSWORD                     = var.warehouse_db_password
  }
}

# ---------------------------------------------------------------------------
# Connection do Airflow com o warehouse (usada pela task de validacao)
# ---------------------------------------------------------------------------
resource "kubernetes_secret_v1" "airflow_conn_warehouse" {
  metadata {
    name      = "banvic-airflow-conn-warehouse"
    namespace = local.airflow_namespace
    labels    = local.airflow_labels
  }

  data = {
    AIRFLOW_CONN_WAREHOUSE_DEFAULT = jsonencode({
      conn_type = "postgres"
      host      = module.warehouse.host
      port      = module.warehouse.port
      login     = module.warehouse.username
      password  = var.warehouse_db_password
      schema    = module.warehouse.database # na Connection de Postgres, "schema" e o banco
    })
  }
}