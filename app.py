"""Demonstração autônoma. Estado limitado à sessão Streamlit."""
import base64
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from time import time
from zoneinfo import ZoneInfo

import streamlit as st
from pedidos import CATALOG, import_samples, labels, sample, split_rows

st.set_page_config(page_title="Unicam Log · Demonstração", page_icon="📦")
logo = base64.b64encode(Path(__file__).with_name("Logo_unicammodas.PNG").read_bytes()).decode()
st.markdown(f"""
<div style="display:flex;align-items:center;gap:16px;background:#10234b;
border-radius:16px;padding:18px;color:white">
<img alt="Unicam" width="68" src="data:image/png;base64,{logo}">
<div><strong style="font-size:clamp(18px,4vw,26px)">UNICAM LOG</strong>
<div style="color:#badbff">V4.0 · DEMONSTRAÇÃO</div>AQUI SOMOS VOCÊ!</div></div>
""", unsafe_allow_html=True)
st.caption("Dados e tarifas fictícios · Sem envio real · Atualizar ou fechar a página pode apagar esta sessão.")

DEST = ("Vila Modelo / ZZ", "Cidade Exemplo / ZZ")
STEPS = ("Pedido recebido", "Coleta simulada", "Em trânsito", "Saiu para entrega", "Entregue")
s = st.session_state
saved = s.setdefault("saved", {})
s.setdefault("sequence", 0)


def activate(data):
    s.active = deepcopy(data)
    s.view = s.get("view", 0) + 1
    st.rerun()


def clock(ts):
    return datetime.fromtimestamp(ts, ZoneInfo("America/Sao_Paulo")).strftime("%H:%M:%S")


def money(value):
    return f"R$ {value:.2f}".replace(".", ",")


offline = st.toggle("Simular perda de conexão", key="offline")
if offline:
    st.warning("Sincronização pausada. Mantenha a sessão aberta e desative a simulação para salvar.")
full = len(saved) + int("active" in s and s.active["id"] not in saved) >= 10
with st.expander("Pedidos de exemplo", expanded="active" not in s):
    st.write("Selecione um ou mais PDFs da Loja Modelo para iniciar uma cotação.")
    choices = {code: f"{code} · {q} × {p}" for code, (p, q) in CATALOG.items()}
    selected = st.multiselect("Pedidos disponíveis", list(choices), default=["D01"],
                              format_func=choices.get, key="samples")
    codes = [k for k in CATALOG if k in selected]
    for code in codes:
        st.download_button(f"Conferir PDF {code}", sample(code), f"{code}.pdf", "application/pdf")
    if full:
        st.info("Limite de dez rascunhos. Descarte um para liberar espaço.")
    if st.button("Importar e iniciar cotação", type="primary", key="start",
                 disabled=offline or not codes or full) and not full and codes and not offline:
        s.sequence += 1
        activate(dict(id=s.sequence, rows=import_samples(codes), dest=DEST[0], step=0))

drafts_panel = st.container()
if "active" not in s:
    st.stop()
d = s.active
n = d["id"]
st.subheader(f"D{n:03} · Loja Modelo")
d["dest"] = st.selectbox("Destino fictício", DEST, index=DEST.index(d["dest"]), key=f"dest{s.view}")
qty = []
for i, row in enumerate(d["rows"]):
    count = row["Quantidade"]
    qty.append(st.number_input(row["Produto"], 1, count, d["qty"][i] if "qty" in d else count,
                               key=f"qty{s.view}_{i}"))
d["qty"] = qty
pieces = sum(qty)
# Parâmetros ilustrativos sem vínculo com a tabela comercial.
weight = pieces * .5
volumes = (pieces + 19) // 20
parts = split_rows({r["Categoria"]: q for r, q in zip(d["rows"], qty)}, volumes)
st.info(f"{pieces} peças · {weight:g} kg · {volumes} vol. · NF simulada {money(pieces*10)}")
status = st.empty()
quote, label, track = st.tabs(["Cotação", "Etiquetas", "Rastreio"])
with quote:
    signature = (d["dest"], *qty)
    if st.button("Calcular frete", key="calculate", type="primary", disabled=offline):
        base = 12 + weight + 3*volumes + 5*DEST.index(d["dest"])
        d["offer"] = (signature, time() + 1800, base)
    if "offer" in d:
        original, expiry, base = d["offer"]
        if time() >= expiry or signature != original:
            st.warning("Tarifas vencidas ou pedido alterado. Calcule novamente.")
        else:
            st.caption(f"Válido até {clock(expiry)} SP · Preços ilustrativos")
            services = ["Modelo Econômico", "Modelo Expresso"]
            d["service"] = st.radio("Transportadora fictícia", services,
                index=services.index(d.get("service", services[0])), key=f"mode{s.view}")
            fast = d["service"] == services[1]
            st.code(f"Simulação • {pieces} peças\n{d['service']} • {money(base + 8*fast)}\n"
                    f"Prazo de {2 if fast else 5} dias úteis", language=None)
            if st.button("Simular compartilhamento", disabled=offline):
                if time() < expiry:
                    st.success("Simulação concluída. Nenhuma mensagem enviada.")
                else:
                    st.warning("Recalcule o frete.")
with label:
    st.write("Etiquetas 10 × 15 cm · Sem valor postal")
    for i, part in enumerate(parts, 1):
        st.write(f"Volume {i} · {sum(part.values())} peças")
    st.download_button("Baixar etiquetas PDF", labels(n, d["dest"], parts), "demo.pdf", "application/pdf")
with track:
    st.caption(f"Objeto fictício DEMO-{n:03}")
    if st.button("Avançar rastreio", key="advance", disabled=offline or d["step"] == len(STEPS)-1):
        d["step"] += 1
    st.progress((d["step"]+1)/len(STEPS))
    for event in reversed(STEPS[:d["step"]+1]):
        st.write("✓ " + event)

if not offline:
    if saved.get(n) != d:
        d["updated"] = time()
        saved[n] = deepcopy(d)
    status.caption(f"Rascunho salvo nesta sessão · {clock(d['updated'])} SP")

with drafts_panel, st.expander(f"Rascunhos da sessão · {len(saved)}/10"):
    for number, item in reversed(list(saved.items())):
        st.write(f"D{number:03} · {item['dest']} · {sum(item['qty'])} peças · {clock(item['updated'])} SP")
        if st.button("Continuar cotação", key=f"resume{number}", disabled=offline):
            activate(item)
        if st.checkbox("Confirmar descarte", key=f"check{number}", disabled=offline):
            if st.button("Descartar", key=f"delete{number}", disabled=offline):
                del saved[number]
                if s.active["id"] == number:
                    del s["active"]
                    if saved:
                        activate(saved[max(saved)])
                st.rerun()
