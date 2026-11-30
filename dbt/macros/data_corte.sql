{#
    Data de corte: o "hoje" dos dados = dia (horario de Sao Paulo) da ultima
    transacao registrada. Calculada, nao fixa: avanca sozinha com novos exports.
#}
{% macro data_corte() -%}
    (select max({{ to_local('transacao_em_utc') }})::date from {{ ref('stg_banvic__transacoes') }})
{%- endmacro %}