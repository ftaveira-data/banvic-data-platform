"""
Ranking de alavancas de retencao - BanVic
Pergunta da CEO: o que mais move a chance de um cliente continuar ativo?

Desenho (sem vazamento de informacao):
  - Fotos mensais (ultimo dia de cada mes, 2016-01 a 2022-09).
  - Em cada foto, entram os clientes que NAO estao em churn (ultima transacao ha < 60 dias).
  - Fatores medidos so com o historico ATE a foto.
  - Resultado: o cliente esta Ativo (< 30 dias sem transacao) 90 dias depois da foto.
  - Mesmas regras do pipeline: horario de Sao Paulo e transacoes atipicas (29/12/2022 20h-24h) fora.
Modelo: regressao logistica com efeito fixo de trimestre (compara clientes da MESMA epoca);
efeito marginal medio em pontos percentuais com IC 95%; erros-padrao agrupados por cliente
(o mesmo cliente aparece em varias fotos).

Uso (na raiz do repositorio):
  pip install pandas statsmodels scikit-learn
  python analysis/alavancas.py data/source/banvic_data.zip              # periodo todo (principal)
  INICIO=2021-01-01 SAIDA=analysis/ranking_alavancas_era_pix.csv python analysis/alavancas.py data/source/banvic_data.zip
"""
import os, sys, zipfile, numpy as np, pandas as pd, statsmodels.api as sm
from sklearn.metrics import roc_auc_score
FONTE = sys.argv[1] if len(sys.argv) > 1 else "data/source/banvic_data.zip"
_z = zipfile.ZipFile(FONTE) if FONTE.endswith(".zip") else None
def ler(nome):
    if _z: return pd.read_csv(_z.open([n for n in _z.namelist() if n.endswith(nome)][0]))
    return pd.read_csv(os.path.join(FONTE, nome))
TZ = "America/Sao_Paulo"
def utc(s): return pd.to_datetime(s.str.replace(" UTC", "", regex=False), format="ISO8601").dt.tz_localize("UTC").dt.tz_convert(TZ).dt.tz_localize(None)

tx = ler("transacoes.csv"); ct = ler("contas.csv")
cl = ler("clientes.csv"); ag = ler("agencias.csv"); pr = ler("propostas_credito.csv")
tx["ts"] = utc(tx["data_transacao"]); tx["dia"] = tx["ts"].dt.normalize()
n = tx["nome_transacao"]
tx["cat"] = np.select([n.eq("Pix Saque"), n.str.startswith("Pix"), n.str.startswith("Compra"), n.eq("Saque"),
    n.str.match(r"^(TED|DOC|Transfer)"), n.str.startswith("Dep"), n.str.startswith("Pagamento"), n.str.startswith("Estorno")],
    ["Saques","Pix","Compras","Saques","Transferencias","Depositos","Pagamentos","Estornos"], "Outros")
atip = (tx["ts"] >= "2022-12-29 20:00") & (tx["ts"] < "2022-12-30 00:00")
print("transacoes atipicas removidas:", int(atip.sum()))
tx = tx[~atip].merge(ct[["num_conta","cod_cliente","cod_agencia"]], on="num_conta")
tx["valor_abs"] = tx["valor_transacao"].abs()
corte = utc(ler("transacoes.csv")["data_transacao"]).dt.normalize().max()
print("data de corte:", corte.date())

cl["nasc"] = pd.to_datetime(cl["data_nascimento"]); cl["inclusao"] = utc(cl["data_inclusao"]).dt.normalize()
digital = ct.merge(ag[["cod_agencia","tipo_agencia"]], on="cod_agencia").assign(digital=lambda d: (d.tipo_agencia=="Digital").astype(int))[["cod_cliente","digital"]]
pr["entrada"] = utc(pr["data_entrada_proposta"])

fotos = pd.date_range("2016-01-31", "2022-09-30", freq="ME")
linhas = []
for s in fotos:
    h = tx[tx["dia"] <= s]
    ult = h.groupby("cod_cliente")["dia"].max()
    base = ult[(s - ult).dt.days < 60].index          # nao esta em churn na foto
    if len(base) == 0: continue
    h12 = h[(h["dia"] > s - pd.Timedelta(days=365)) & h["cod_cliente"].isin(base)]
    h6  = h[(h["dia"] > s - pd.Timedelta(days=182)) & h["cod_cliente"].isin(base)]
    f = pd.DataFrame(index=base)
    f["dias_sem_transacao"] = (s - ult[base]).dt.days
    f["transacoes_mes"] = h6.groupby("cod_cliente").size().reindex(base, fill_value=0) / 6
    f["categorias_usadas"] = h12.groupby("cod_cliente")["cat"].nunique().reindex(base, fill_value=0)
    f["usa_pix"] = h12[h12["cat"]=="Pix"].groupby("cod_cliente").size().reindex(base, fill_value=0).gt(0).astype(int)
    f["ticket_medio"] = h12.groupby("cod_cliente")["valor_abs"].mean().reindex(base)
    f["propostas_credito"] = pr[pr["entrada"] <= s].groupby("cod_cliente").size().reindex(base, fill_value=0)
    # resultado: Ativo 90 dias depois
    alvo = s + pd.Timedelta(days=90)
    ult_f = tx[tx["dia"] <= alvo].groupby("cod_cliente")["dia"].max().reindex(base)
    f["ativo_90d"] = ((alvo - ult_f).dt.days < 30).astype(int)
    f["foto"] = s
    linhas.append(f.reset_index())
df = pd.concat(linhas, ignore_index=True)
df = df.merge(cl[["cod_cliente","nasc","inclusao"]], on="cod_cliente", how="left").merge(digital, on="cod_cliente", how="left")
df["idade"] = (df["foto"] - df["nasc"]).dt.days / 365.25
df["anos_relacionamento"] = (df["foto"] - df["inclusao"]).dt.days / 365.25
df["log_ticket"] = np.log1p(df["ticket_medio"])
df = df.dropna(subset=["idade","anos_relacionamento","log_ticket","digital"])
df = df[df["anos_relacionamento"] >= 0]
print("observacoes (cliente x foto):", len(df), "| clientes:", df.cod_cliente.nunique(), "| fotos:", df.foto.nunique())
print("taxa base de continuar ativo em 90 dias: %.1f%%" % (100*df.ativo_90d.mean()))

X_cols = ["transacoes_mes","categorias_usadas","usa_pix","log_ticket","propostas_credito","digital","idade","anos_relacionamento","dias_sem_transacao"]
cont = [c for c in X_cols if c not in ("usa_pix","digital")]
Z = df[X_cols].copy(); sd = Z[cont].std()
Z[cont] = (Z[cont] - Z[cont].mean()) / sd
INICIO = os.environ.get("INICIO")
if INICIO:
    keep = df.foto >= INICIO; df = df[keep].reset_index(drop=True); Z = Z[keep.values].reset_index(drop=True)
    print("recorte a partir de", INICIO, "->", len(df), "observacoes; taxa base %.1f%%" % (100*df.ativo_90d.mean()))
fe = pd.get_dummies(df["foto"].dt.to_period("Q").astype(str), prefix="tri", drop_first=True, dtype=float)
Z = sm.add_constant(pd.concat([Z, fe], axis=1))
m = sm.Logit(df["ativo_90d"], Z).fit(disp=0, cov_type="cluster", cov_kwds={"groups": df["cod_cliente"]})
me = m.get_margeff(at="overall", dummy=True).summary_frame().loc[X_cols]
print(m.summary2().tables[1].loc[X_cols].round(3))

# validacao fora do tempo: treina ate 2020, testa 2021-2022
tr = (df.foto < "2021-01-01").values
cols=["const"]+X_cols
auc=float("nan")
if tr.any() and (~tr).any():
    mt = sm.Logit(df.loc[tr,"ativo_90d"], Z.loc[tr,cols]).fit(disp=0)
    auc = roc_auc_score(df.loc[~tr,"ativo_90d"], mt.predict(Z.loc[~tr,cols]))
print("AUC fora do tempo (2021-2022): %.3f" % auc)

rot = {"transacoes_mes":"Frequência de uso (transações/mês)","categorias_usadas":"Variedade de produtos usados",
       "usa_pix":"Usa Pix","log_ticket":"Ticket médio","propostas_credito":"Propostas de crédito",
       "digital":"Conta na Agência Digital","idade":"Idade","anos_relacionamento":"Tempo de relacionamento",
       "dias_sem_transacao":"Dias desde a última transação (controle)"}
unid = {c: ("+1 desvio-padrão (≈ %.2f)" % sd[c]) for c in cont}
unid.update({"usa_pix":"sim vs. não","digital":"sim vs. não","log_ticket":"+1 desvio-padrão (escala log)"})
res = pd.DataFrame({"fator":[rot[i] for i in me.index], "variavel":me.index, "mudanca":[unid[i] for i in me.index],
    "efeito_pp":100*me["dy/dx"], "ic_inf_pp":100*me["Conf. Int. Low"], "ic_sup_pp":100*me["Cont. Int. Hi."], "p_valor":me["Pr(>|z|)"]})
res["significativo"] = (res.ic_inf_pp > 0) | (res.ic_sup_pp < 0)
res["tipo"] = np.where(res.variavel=="dias_sem_transacao","controle", np.where(res.variavel.isin(["idade","anos_relacionamento"]),"perfil","alavanca"))
res = res.reindex(res.efeito_pp.abs().sort_values(ascending=False).index).reset_index(drop=True)
res.insert(0,"ranking", range(1,len(res)+1))
df["faixa_casa"]=pd.cut(df.anos_relacionamento,[0,1,3,5,8,99],labels=["<1 ano","1-3","3-5","5-8","8+"],right=False)
print(df.groupby("faixa_casa",observed=True).ativo_90d.agg(["mean","size"]).round(3))
print(df.groupby("digital").agg(ativo=("ativo_90d","mean"),casa=("anos_relacionamento","mean"),n=("ativo_90d","size")).round(3))
pd.set_option("display.width",250); print(res.round(3).to_string())
res.round(4).to_csv(os.environ.get("SAIDA","analysis/ranking_alavancas.csv"), index=False, encoding="utf-8")
print("taxa_base", df.ativo_90d.mean(), "auc", auc, "n", len(df))
