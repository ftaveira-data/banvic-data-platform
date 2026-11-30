-- Clientes do BanVic: tipagem, nome completo e UF extraida do endereco
-- ATENCAO (LGPD): contem dados pessoais (CPF/CNPJ, e-mail, endereco).
-- Eles ficam restritos a camada staging e NAO seguem para os marts.
with fonte as (
    select * from {{ source('banvic_raw', 'clientes') }}
)

select
    cast(cod_cliente as bigint)                              as cod_cliente,
    trim(primeiro_nome) || ' ' || trim(ultimo_nome)          as nome_cliente,
    lower(trim(email))                                       as email,
    upper(trim(tipo_cliente))                                as tipo_cliente,
    {{ to_timestamp_utc('data_inclusao') }}                  as incluido_em_utc,
    trim(cpfcnpj)                                            as cpf_cnpj,
    cast({{ to_timestamp_utc('data_nascimento') }} as date)  as data_nascimento,
    trim(endereco)                                           as endereco,
    -- O endereco termina com "Cidade / UF": extraimos a UF para analises regionais
    substring(trim(endereco) from '/ ([A-Z]{2})$')           as uf,
    trim(cast(cep as text))                                  as cep
from fonte