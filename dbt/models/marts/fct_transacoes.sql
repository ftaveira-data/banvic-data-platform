-- Fato de transacoes. Grao: uma linha por transacao.
-- As chaves de cliente, agencia e gerente sao trazidas da conta UMA vez aqui,
-- para o Power BI ligar a fato direto em cada dimensao (modelo estrela).
with transacoes as (
    select * from {{ ref('stg_banvic__transacoes') }}
),

contas as (
    select * from {{ ref('stg_banvic__contas') }}
)

select
    transacoes.cod_transacao,
    transacoes.num_conta,
    contas.cod_cliente,
    contas.cod_agencia,
    contas.cod_colaborador,
    {{ to_local('transacoes.transacao_em_utc') }}          as transacao_em,
    {{ to_local('transacoes.transacao_em_utc') }}::date    as data_transacao,
    transacoes.tipo_transacao,
    transacoes.categoria_transacao,
    transacoes.valor_transacao,
    case when transacoes.valor_transacao >= 0 then 'Entrada' else 'Saída' end as sentido,
    abs(transacoes.valor_transacao)                        as valor_absoluto
from transacoes
left join contas using (num_conta)