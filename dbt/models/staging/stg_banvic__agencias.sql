-- Agencias do BanVic: tipagem e padronizacao
with fonte as (
    select * from {{ source('banvic_raw', 'agencias') }}
)

select
    cast(cod_agencia as bigint)                      as cod_agencia,
    trim(nome)                                       as nome_agencia,
    trim(endereco)                                   as endereco,
    trim(cidade)                                     as cidade,
    upper(trim(uf))                                  as uf,
    cast({{ to_timestamp_utc('data_abertura') }} as date) as data_abertura,
    trim(tipo_agencia)                               as tipo_agencia
from fonte