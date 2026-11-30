-- Dimensao de agencias
select
    cod_agencia,
    nome_agencia,
    cidade,
    uf,
    tipo_agencia,
    data_abertura
from {{ ref('stg_banvic__agencias') }}