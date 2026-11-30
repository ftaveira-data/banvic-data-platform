-- Transacoes do ERP: tipagem e categorizacao, sem regra de negocio
with fonte as (
    select * from {{ source('banvic_raw', 'transacoes') }}
)

select
    cast(cod_transacao as bigint)                          as cod_transacao,
    cast(num_conta as bigint)                              as num_conta,
    -- O ERP grava "2020-05-22 03:15:21 UTC": removemos o sufixo e tipamos
    cast(replace(data_transacao, ' UTC', '') as timestamp) as transacao_em_utc,
    nome_transacao                                         as tipo_transacao,
    case
        when nome_transacao = 'Pix Saque'             then 'Saques'
        when nome_transacao like 'Pix%'               then 'Pix'
        when nome_transacao like 'Compra%'            then 'Compras'
        when nome_transacao = 'Saque'                 then 'Saques'
        when nome_transacao like 'TED%'
          or nome_transacao like 'DOC%'
          or nome_transacao like 'Transfer%'          then 'Transferencias'
        when nome_transacao like 'Dep%'               then 'Depositos'
        when nome_transacao like 'Pagamento%'         then 'Pagamentos'
        when nome_transacao like 'Estorno%'           then 'Estornos'
        else 'Outros'
    end                                                    as categoria_transacao,
    cast(valor_transacao as numeric(18, 2))                as valor_transacao,
    _sdc_batched_at                                        as carregado_em
from fonte