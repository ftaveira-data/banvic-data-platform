-- Vinculo colaborador x agencia (tabela associativa)
with fonte as (
    select * from {{ source('banvic_raw', 'colaborador_agencia') }}
)

select
    cast(cod_colaborador as bigint) as cod_colaborador,
    cast(cod_agencia as bigint)     as cod_agencia
from fonte