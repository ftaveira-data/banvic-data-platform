-- Colaboradores do BanVic: tipagem e nome completo
-- ATENCAO (LGPD): contem dados pessoais (CPF, e-mail, endereco).
with fonte as (
    select * from {{ source('banvic_raw', 'colaboradores') }}
)

select
    cast(cod_colaborador as bigint)                          as cod_colaborador,
    trim(primeiro_nome) || ' ' || trim(ultimo_nome)          as nome_colaborador,
    lower(trim(email))                                       as email,
    trim(cpf)                                                as cpf,
    cast({{ to_timestamp_utc('data_nascimento') }} as date)  as data_nascimento,
    trim(endereco)                                           as endereco,
    trim(cast(cep as text))                                  as cep
from fonte