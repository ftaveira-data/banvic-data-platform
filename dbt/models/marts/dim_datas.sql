-- Calendario: um dia por linha, anos completos (exigencia da inteligencia de tempo do Power BI)
-- mes_parcial: identifica o mes em que a data de corte caiu (ex.: jan/2023 com 15 dias)
with limites as (
    select
        date_trunc('year', min({{ to_local('transacao_em_utc') }}))::date as inicio,
        {{ data_corte() }}                                                as corte
    from {{ ref('stg_banvic__transacoes') }}
),

dias as (
    select
        generate_series(
            inicio,
            (date_trunc('year', corte) + interval '1 year - 1 day')::date,
            interval '1 day'
        )::date as data,
        corte
    from limites
)

select
    data,
    extract(year from data)::int                                         as ano,
    extract(quarter from data)::int                                      as trimestre,
    extract(month from data)::int                                        as mes,
    (array['Janeiro','Fevereiro','Março','Abril','Maio','Junho','Julho',
           'Agosto','Setembro','Outubro','Novembro','Dezembro'])[extract(month from data)::int] as nome_mes,
    to_char(data, 'YYYY-MM')                                             as ano_mes,
    date_trunc('month', data)::date                                      as inicio_mes,
    extract(isodow from data)::int                                       as dia_semana,
    (array['Segunda','Terça','Quarta','Quinta','Sexta','Sábado','Domingo'])[extract(isodow from data)::int] as nome_dia_semana,
    extract(isodow from data) in (6, 7)                                  as fim_de_semana,
    data > corte                                                         as apos_data_corte,
    date_trunc('month', data) = date_trunc('month', corte)
        and (date_trunc('month', corte) + interval '1 month - 1 day')::date > corte as mes_parcial
from dias