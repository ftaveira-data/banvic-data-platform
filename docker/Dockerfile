# Imagem do pipeline BanVic: Meltano (extracao e carga)
# Base fixada por digest: mesma imagem byte a byte em qualquer maquina
FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    MELTANO_PROJECT_ROOT=/project \
    MELTANO_SEND_ANONYMOUS_USAGE_STATS=false

# git: necessario para instalar o tap a partir do GitHub
RUN apt-get update \
    && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir "meltano==4.4.1"

WORKDIR /project
COPY meltano/meltano.yml ./meltano.yml

# Instala os plugins NA CONSTRUCAO da imagem, nao na execucao:
# o pod sobe pronto, sem baixar nada da internet
RUN meltano install

# dbt em ambiente Python isolado: evita conflito de dependencias com o Meltano
RUN python -m venv /opt/dbt \
    && /opt/dbt/bin/pip install --no-cache-dir "dbt-core==1.12.7" "dbt-postgres==1.11.0"

ENV DBT_PROFILES_DIR=/project/dbt \
    DBT_PROJECT_DIR=/project/dbt
COPY dbt/ ./dbt/

# Execucao como usuario nao-root
RUN useradd --uid 1000 --create-home pipeline \
    && chown -R pipeline:pipeline /project
USER pipeline

ENTRYPOINT ["meltano"]
CMD ["--help"]