-- Fato de propostas de credito. Grao: uma linha por proposta.
-- etapa_funil: ordem das etapas, para o grafico de funil no Power BI.
-- A agencia vem do colaborador responsavel pela proposta.
with propostas as (
    select * from {{ ref('stg_banvic__propostas_credito') }}
),

vinculo as (
    select * from {{ ref('stg_banvic__colaborador_agencia') }}
)

select
    propostas.cod_proposta,
    propostas.cod_cliente,
    propostas.cod_colaborador,
    vinculo.cod_agencia,
    {{ to_local('propostas.entrada_em_utc') }}::date  as data_entrada,
    propostas.taxa_juros_mensal,
    propostas.valor_proposta,
    propostas.valor_financiamento,
    propostas.valor_entrada,
    propostas.valor_prestacao,
    propostas.quantidade_parcelas,
    propostas.carencia_meses,
    propostas.status_proposta,
    case propostas.status_proposta
        when 'Enviada'              then 1
        when 'Em análise'           then 2
        when 'Validação documentos' then 3
        when 'Aprovada'             then 4
    end                                               as etapa_funil,
    propostas.status_proposta = 'Aprovada'            as aprovada
from propostas
left join vinculo using (cod_colaborador)