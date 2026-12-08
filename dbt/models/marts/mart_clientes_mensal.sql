-- Situacao de cada cliente em cada mes. Grao: cliente x mes.
--
-- Regra de negocio (definida com a area comercial):
--   dias sem transacao < 30  -> Ativo
--   30 a 59                  -> Em risco
--   60 ou mais               -> Churn
--
-- A referencia de cada mes e o seu ultimo dia, ou a data de corte no mes
-- parcial. Meses SEM transacao tambem geram linha: sao eles que mostram o
-- cliente esfriando. A serie de cada cliente comeca na sua primeira transacao.
with transacoes as (
    select * from {{ ref('fct_transacoes') }}
),

meses as (
    select
        inicio_mes,
        bool_or(mes_parcial) as mes_parcial
    from {{ ref('dim_datas') }}
    where not apos_data_corte
    group by inicio_mes
),

primeira_transacao as (
    select
        cod_cliente,
        date_trunc('month', min(data_transacao))::date as primeiro_mes
    from transacoes
    group by cod_cliente
),

-- Agencia do cliente: a da sua conta. Hoje cada cliente tem uma unica conta;
-- se passar a ter mais de uma, vale a mais antiga.
agencia_cliente as (
    select distinct on (cod_cliente)
        cod_cliente,
        cod_agencia
    from {{ ref('stg_banvic__contas') }}
    order by cod_cliente, aberta_em_utc
),

-- Grade completa: todo cliente em todo mes desde a sua primeira transacao
grade as (
    select
        primeira_transacao.cod_cliente,
        agencia_cliente.cod_agencia,
        meses.inicio_mes,
        meses.mes_parcial,
        least(
            (meses.inicio_mes + interval '1 month - 1 day')::date,
            {{ data_corte() }}
        ) as data_referencia
    from primeira_transacao
    inner join meses
        on meses.inicio_mes >= primeira_transacao.primeiro_mes
    left join agencia_cliente
        on agencia_cliente.cod_cliente = primeira_transacao.cod_cliente
),

movimento_mensal as (
    select
        cod_cliente,
        date_trunc('month', data_transacao)::date as inicio_mes,
        count(*)                                  as qtd_transacoes,
        sum(valor_absoluto)                       as valor_movimentado,
        max(data_transacao)                       as ultima_no_mes
    from transacoes
    group by 1, 2
),

acumulado as (
    select
        grade.*,
        coalesce(movimento_mensal.qtd_transacoes, 0)    as qtd_transacoes,
        coalesce(movimento_mensal.valor_movimentado, 0) as valor_movimentado,
        -- Ultima transacao ate este mes (carrega o valor dos meses sem movimento)
        max(movimento_mensal.ultima_no_mes) over (
            partition by grade.cod_cliente
            order by grade.inicio_mes
            rows between unbounded preceding and current row
        ) as ultima_transacao
    from grade
    left join movimento_mensal using (cod_cliente, inicio_mes)
)

select
    cod_cliente || '_' || to_char(inicio_mes, 'YYYYMM')  as id_cliente_mes,
    cod_cliente,
    cod_agencia,
    inicio_mes,
    mes_parcial,
    inicio_mes = date_trunc('month', {{ data_corte() }})::date as mes_da_data_corte,
    data_referencia,
    qtd_transacoes,
    valor_movimentado,
    ultima_transacao,
    data_referencia - ultima_transacao                   as dias_sem_transacao,
    case
        when data_referencia - ultima_transacao < 30 then 'Ativo'
        when data_referencia - ultima_transacao < 60 then 'Em risco'
        else 'Churn'
    end                                                  as status_cliente
from acumulado