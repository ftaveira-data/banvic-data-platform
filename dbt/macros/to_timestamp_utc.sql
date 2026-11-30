{#
    Converte as datas do ERP para timestamp.
    Aceita "2017-04-03 16:11:00 UTC", "2015-08-01" e valores ja tipados.
    O cast para texto primeiro torna a macro segura mesmo se o loader
    tiver inferido a coluna como data.
#}
{% macro to_timestamp_utc(coluna) -%}
    cast(nullif(replace(cast({{ coluna }} as text), ' UTC', ''), '') as timestamp)
{%- endmacro %}