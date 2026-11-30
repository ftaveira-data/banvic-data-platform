-- Alerta de qualidade: clientes com conta, mas ausentes do cadastro.
-- Nao bloqueia o pipeline (as transacoes entram via membro desconhecido),
-- mas sinaliza o problema para a area dona do cadastro.
{{ config(severity='warn') }}

select cod_cliente
from {{ ref('dim_clientes') }}
where not cliente_cadastrado