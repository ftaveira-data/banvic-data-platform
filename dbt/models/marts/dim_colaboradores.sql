-- Dimensao de colaboradores, com a agencia em que cada um trabalha
-- LGPD (minimizacao): CPF, e-mail e endereco NAO entram nesta camada.
with colaboradores as (
    select * from {{ ref('stg_banvic__colaboradores') }}
),

vinculo as (
    select * from {{ ref('stg_banvic__colaborador_agencia') }}
),

agencias as (
    select * from {{ ref('stg_banvic__agencias') }}
)

select
    colaboradores.cod_colaborador,
    colaboradores.nome_colaborador,
    vinculo.cod_agencia,
    agencias.nome_agencia
from colaboradores
left join vinculo  using (cod_colaborador)
left join agencias using (cod_agencia)