{# Converte um timestamp em UTC para o horario de Sao Paulo #}
{% macro to_local(coluna) -%}
    ({{ coluna }} at time zone 'UTC' at time zone 'America/Sao_Paulo')
{%- endmacro %}