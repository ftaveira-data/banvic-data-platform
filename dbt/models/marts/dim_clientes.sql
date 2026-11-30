-- Dimensao de clientes
-- LGPD (minimizacao): CPF, e-mail e endereco NAO entram nesta camada.
-- O nome permanece porque a area comercial precisa saber QUEM reativar.
-- Membro desconhecido: clientes presentes em contas, mas ausentes do cadastro
-- (achado de qualidade: cod_cliente 528), entram como "Cliente nao cadastrado"
-- para que nenhuma transacao seja perdida na fato.
with clientes as (
    select * from {{ ref('stg_banvic__clientes') }}
),

contas as (
    select * from {{ ref('stg_banvic__contas') }}
),

cadastrados as (
    select
        cod_cliente,
        nome_cliente,
        tipo_cliente,
        uf,
        cast(incluido_em_utc as date)                                        as data_inclusao,
        date_part('year', age({{ data_corte() }}, data_nascimento))::int     as idade,
        date_part('year', age({{ data_corte() }}, incluido_em_utc::date))::int as anos_de_relacionamento,
        true                                                                 as cliente_cadastrado
    from clientes
),

nao_cadastrados as (
    select distinct
        contas.cod_cliente,
        'Cliente não cadastrado'  as nome_cliente,
        cast(null as text)        as tipo_cliente,
        cast(null as text)        as uf,
        cast(null as date)        as data_inclusao,
        cast(null as int)         as idade,
        cast(null as int)         as anos_de_relacionamento,
        false                     as cliente_cadastrado
    from contas
    left join clientes using (cod_cliente)
    where clientes.cod_cliente is null
),

unidos as (
    select * from cadastrados
    union all
    select * from nao_cadastrados
)

select
    *,
    case
        when idade is null then 'Não informado'
        when idade < 25    then '18 a 24'
        when idade < 35    then '25 a 34'
        when idade < 45    then '35 a 44'
        when idade < 60    then '45 a 59'
        else '60 ou mais'
    end as faixa_etaria
from unidos