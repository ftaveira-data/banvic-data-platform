-- Contas correntes: ligam cada transacao ao cliente, agencia e gerente
with fonte as (
    select * from {{ source('banvic_raw', 'contas') }}
)

select
    cast(num_conta as bigint)                                as num_conta,
    cast(cod_cliente as bigint)                              as cod_cliente,
    cast(cod_agencia as bigint)                              as cod_agencia,
    cast(cod_colaborador as bigint)                          as cod_colaborador,
    upper(trim(tipo_conta))                                  as tipo_conta,
    {{ to_timestamp_utc('data_abertura') }}                  as aberta_em_utc,
    cast(saldo_total as numeric(18, 2))                      as saldo_total,
    cast(saldo_disponivel as numeric(18, 2))                 as saldo_disponivel,
    {{ to_timestamp_utc('data_ultimo_lancamento') }}         as ultimo_lancamento_em_utc
from fonte