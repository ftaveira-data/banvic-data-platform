-- Propostas de credito: valores, condicoes e status do funil
with fonte as (
    select * from {{ source('banvic_raw', 'propostas_credito') }}
)

select
    cast(cod_proposta as bigint)                             as cod_proposta,
    cast(cod_cliente as bigint)                              as cod_cliente,
    cast(cod_colaborador as bigint)                          as cod_colaborador,
    {{ to_timestamp_utc('data_entrada_proposta') }}          as entrada_em_utc,
    -- Taxa e mantida com 4 casas: 0.0194 = 1,94% ao mes
    cast(taxa_juros_mensal as numeric(8, 4))                 as taxa_juros_mensal,
    cast(valor_proposta as numeric(18, 2))                   as valor_proposta,
    cast(valor_financiamento as numeric(18, 2))              as valor_financiamento,
    cast(valor_entrada as numeric(18, 2))                    as valor_entrada,
    cast(valor_prestacao as numeric(18, 2))                  as valor_prestacao,
    cast(quantidade_parcelas as integer)                     as quantidade_parcelas,
    cast(carencia as integer)                                as carencia_meses,
    trim(status_proposta)                                    as status_proposta
from fonte