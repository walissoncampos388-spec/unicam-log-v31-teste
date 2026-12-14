import base64
import drafts
from lab_config import lab
import os
import html
from pathlib import Path
from st_copy_to_clipboard import st_copy_to_clipboard
ROOT = Path(__file__).resolve().parent
import math
import re
import urllib.parse
import pandas as pd
import requests
import streamlit as st

# Configurações do Token e CEPs de Origem
try:
    FRENET_TOKEN = st.secrets.get("FRENET_TOKEN", os.getenv("FRENET_TOKEN", ""))
except FileNotFoundError:
    FRENET_TOKEN = os.getenv("FRENET_TOKEN", "")
FRENET_CEP_JARAGUA = "76320464"  # CEP de Origem Jaraguá - GO
FRENET_CEP_GOIANIA = "74000000"  # CEP de Origem Goiânia - GO (Para Jadlog)

# 1. Configuração de Design da Página
st.set_page_config(
    page_title="UNICAM LOG | Central de Logística",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# Isolate customer route before any internal state, data or navigation.
if lab() and 'entrega' in st.query_params:
    st.stop()
if 'entrega' in st.query_params:
    from public_tracking import render
    render()
    st.stop()

# VERIFICAÇÃO DE QUERY PARAMS (SE O CLIENTE CLICOU NO LINK DIRETO)
query_params = st.query_params
rastreio_param = ""  # Acesso público desativado nesta versão de teste.
transp_param = query_params.get("transp", "J&T Express")
cliente_param = query_params.get("cliente", "")  # PARAMETRO NOME DO CLIENTE

# CONTROLE DE NAVEGAÇÃO
if "tela_ativa" not in st.session_state:
    if rastreio_param:
        st.session_state.tela_ativa = "rastreio"
    else:
        st.session_state.tela_ativa = "inicio"

if not lab() and not os.getenv("UNICAM_DRAFT_DIR") and "cidade_input_fiel" not in st.session_state:
    st.session_state["cidade_input_fiel"] = ""
if not lab() and not os.getenv("UNICAM_DRAFT_DIR") and "uf_input_fiel" not in st.session_state:
    st.session_state["uf_input_fiel"] = ""
if "rastreio_gerado" not in st.session_state:
    st.session_state["rastreio_gerado"] = True if rastreio_param else False


# FUNÇÕES PARA LIMPAR OS TEXTOS DE PRE-VISUALIZACAO
def resetar_texto_whatsapp():
    if "txt_area_print" in st.session_state:
        del st.session_state["txt_area_print"]


def resetar_texto_rastreio():
    if "txt_area_rastreio" in st.session_state:
        del st.session_state["txt_area_rastreio"]


# Funções para alternar de tela e limpar rastreios antigos
def mudar_para_cotacao():
    st.session_state.tela_ativa = "cotacao"


def mudar_para_rastreio():
    st.session_state.tela_ativa = "rastreio"
    st.session_state["campo_codigo_estavel"] = ""
    st.session_state["rastreio_gerado"] = False
    resetar_texto_rastreio()


# Função de cotação via API da Frenet
@st.cache_data(ttl=300, show_spinner=False)
def cotar_frenet(
    cep_destino, peso, comp, larg, alt, valor_declarado, num_volumes=1
):
    if not FRENET_TOKEN or FRENET_TOKEN == "SEU_TOKEN_FRENET_AQUI":
        return [], "Token não configurado"

    url = "https://api.frenet.com.br/shipping/quote"
    headers = {
        "Content-Type": "application/json",
        "token": FRENET_TOKEN,
    }

    peso_envio = max(float(peso) / float(num_volumes), 0.3)
    valor_declarado_envio = (
        float(valor_declarado)
        if valor_declarado > 0
        else 0.0
    )

    comp_envio = max(int(comp), 16)
    larg_envio = max(int(larg), 11)
    alt_envio = max(int(alt), 4)

    servicos = []
    erros_retornados = []

    # --- 1. COTAÇÃO ORIGEM JARAGUÁ (Correios, J&T, etc.) ---
    payload_jaragua = {
        "SellerCEP": FRENET_CEP_JARAGUA,
        "RecipientCEP": str(cep_destino).replace("-", "").replace(" ", ""),
        "ShipmentInvoiceValue": valor_declarado_envio,
        "ShippingItemArray": [
            {
                "Weight": peso_envio,
                "Length": comp_envio,
                "Height": alt_envio,
                "Width": larg_envio,
                "Quantity": int(num_volumes),
            }
        ],
    }

    try:
        res1 = requests.post(
            url, json=payload_jaragua, headers=headers, timeout=15
        )
        if res1.status_code == 200:
            dados1 = res1.json()
            for op in dados1.get("ShippingSevicesArray", []):
                if str(op.get("Error", False)).lower() in ("false", "0", "none", ""):
                    nome_transp = op.get("Carrier", "").upper()
                    if not any(x in nome_transp for x in ("JADLOG", "CORREIO", "SEDEX")) and nome_transp.strip() != "PAC":
                        nome_servico = op.get("ServiceDescription", "")
                        preco_raw = op.get("ShippingPrice")
                        if preco_raw is None:
                            continue
                        prazo = op.get("DeliveryTime", "-")

                        try:
                            preco_total = float(
                                str(preco_raw).replace(",", ".").strip()
                            )
                            preco_fmt = f"{preco_total:.2f}".replace(".", ",")

                            if num_volumes > 1:
                                preco_por_volume = preco_total / float(
                                    num_volumes
                                )
                                preco_vol_fmt = f"{preco_por_volume:.2f}".replace(
                                    ".", ","
                                )
                                detalhe_vol = (
                                    f"Envio estimado em"
                                    f" {int(num_volumes)} volumes (regra selecionada; não limite universal de 30"
                                    f" kg)\n📦 Valor por volume: R$"
                                    f" {preco_vol_fmt}\n💵 Total somado"
                                    f" ({int(num_volumes)} vol.): R$"
                                    f" {preco_fmt}"
                                )
                            else:
                                detalhe_vol = ""
                        except (ValueError, TypeError):
                            continue

                        servicos.append({
                            "TRANSPORTADORA": f"{nome_transp} ({nome_servico})",
                            "VALOR_MINIMO": preco_fmt,
                            "PRAZO": f"{prazo} Dias",
                            "ROTA_ENVIO": "Origem Jaraguá - GO",
                            "FONE": "Atendimento Online",
                            "EXIGE_NF": "Sim",
                            "DETALHE_TRANSPORTE": detalhe_vol,
                        })
                else:
                    erros_retornados.append(
                        f"{op.get('Carrier')}: {op.get('Msg')}"
                    )
    except Exception as e:
        erros_retornados.append(f"Erro Jaraguá: {str(e)}")

    # --- 2. COTAÇÃO ORIGEM GOIÂNIA (Jadlog + Transbessa R$ 30,00 por Volume) ---
    payload_goiania = {
        "SellerCEP": FRENET_CEP_GOIANIA,
        "RecipientCEP": str(cep_destino).replace("-", "").replace(" ", ""),
        "ShipmentInvoiceValue": valor_declarado_envio,
        "ShippingItemArray": [
            {
                "Weight": peso_envio,
                "Length": comp_envio,
                "Height": alt_envio,
                "Width": larg_envio,
                "Quantity": int(num_volumes),
            }
        ],
    }

    try:
        res2 = requests.post(
            url, json=payload_goiania, headers=headers, timeout=15
        )
        if res2.status_code == 200:
            dados2 = res2.json()
            for op in dados2.get("ShippingSevicesArray", []):
                if str(op.get("Error", False)).lower() in ("false", "0", "none", ""):
                    nome_transp = op.get("Carrier", "").upper()
                    if "JADLOG" in nome_transp:
                        nome_servico = op.get("ServiceDescription", "")
                        preco_raw = op.get("ShippingPrice")
                        if preco_raw is None:
                            continue
                        prazo_raw = op.get("DeliveryTime", 0)

                        try:
                            val_jadlog_total = float(
                                str(preco_raw).replace(",", ".").strip()
                            )
                            taxa_transbessa_total = 30.0 * float(num_volumes)
                            total_soma_frete = (
                                val_jadlog_total + taxa_transbessa_total
                            )

                            preco_fmt = f"{total_soma_frete:.2f}".replace(
                                ".", ","
                            )

                            try:
                                prazo_total = int(prazo_raw) + 1
                            except (ValueError, TypeError):
                                prazo_total = f"{prazo_raw} + 1"

                            if num_volumes > 1:
                                val_jadlog_vol = val_jadlog_total / float(
                                    num_volumes
                                )
                                val_total_vol = val_jadlog_vol + 30.0

                                val_jadlog_vol_fmt = (
                                    f"{val_jadlog_vol:.2f}".replace(".", ",")
                                )
                                val_total_vol_fmt = (
                                    f"{val_total_vol:.2f}".replace(".", ",")
                                )

                                detalhe_transbessa = (
                                    f"Envio estimado em"
                                    f" {int(num_volumes)} volumes (regra selecionada; não limite universal de 30"
                                    " kg)\n📦 Jadlog por vol.: R$"
                                    f" {val_jadlog_vol_fmt} | Transbessa por"
                                    " vol.: R$ 30,00 ➔ Total por volume: R$"
                                    f" {val_total_vol_fmt}\n💵 Total Geral"
                                    f" Somado ({int(num_volumes)} vol.): R$"
                                    f" {preco_fmt}"
                                )
                            else:
                                val_jadlog_fmt = (
                                    f"{val_jadlog_total:.2f}".replace(".", ",")
                                )
                                detalhe_transbessa = (
                                    f"📦 Cotação Jadlog: R$ {val_jadlog_fmt}\n🚚"
                                    " Transbessa (Jaraguá ➔ Goiânia): R$"
                                    " 30,00 (1 vol. x R$ 30,00 | Prazo: 1 dia)"
                                )
                        except (ValueError, TypeError):
                            continue

                        servicos.append({
                            "TRANSPORTADORA": (
                                f"{nome_transp} ({nome_servico}) - via Goiânia"
                            ),
                            "VALOR_MINIMO": preco_fmt,
                            "PRAZO": f"{prazo_total} Dias",
                            "ROTA_ENVIO": "Jaraguá ➔ Goiânia ➔ Destino",
                            "FONE": "Atendimento Online",
                            "EXIGE_NF": "Sim",
                            "DETALHE_TRANSPORTE": detalhe_transbessa,
                        })
    except Exception as e:
        erros_retornados.append(f"Erro Goiânia: {str(e)}")

    servicos.sort(key=lambda x: float(x["VALOR_MINIMO"].replace(",", ".")))
    msg_status = (
        "OK"
        if servicos
        else (
            "; ".join(erros_retornados)
            if erros_retornados
            else "Nenhum serviço retornado pela Frenet"
        )
    )
    return servicos, msg_status


# Estilização CSS
st.markdown(
    """
    <style>
        @import url('https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap');
        .stDeployButton {display:none;}
        footer {visibility: hidden;}
        
        html, body, [data-testid="stAppViewContainer"] {
            background-color: #f8fafc !important;
            font-family: 'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, sans-serif !important;
            color: #0f172a;
        }
        .block-container {
            padding-top: 2rem !important;
            padding-bottom: 3rem !important;
            max-width: 1140px !important;
        }
        .bloco-etapa {
            background-color: #ffffff;
            padding: 28px;
            border-radius: 16px;
            box-shadow: 0 4px 20px -2px rgba(15, 23, 42, 0.05);
            margin-bottom: 24px;
            border: 1px solid #e2e8f0;
            position: relative;
            overflow: hidden;
        }
        .bloco-etapa::before {
            content: '';
            position: absolute;
            top: 0; left: 0; width: 100%; height: 4px;
            background: linear-gradient(90deg, #1e3a8a 0%, #3b82f6 100%);
        }
        .titulo-etapa {
            color: #0f172a; font-size: 16px; font-weight: 700;
            margin-bottom: 20px; text-transform: uppercase; letter-spacing: 0.6px;
        }
        button[data-testid="stBaseButton-primary"] {background:#10234b !important;color:white !important;border-color:#10234b !important;}
        .card-frete {
            background-color: #ffffff; padding: 20px 24px; border-radius: 14px;
            box-shadow: 0 4px 12px rgba(0,0,0,0.03); margin-bottom: 14px;
            display: flex; justify-content: space-between; align-items: center;
            border: 1px solid #e2e8f0;
        }
        div.stButton > button[key="trigger_calculo"], div.stButton > button[key="action_processar_rastreio"] {
            background: linear-gradient(135deg, #1e3a8a 0%, #2563eb 100%) !important;
            color: white !important; font-weight: 700 !important; font-size: 16px !important;
            padding: 16px 28px !important; border-radius: 12px !important; border: none !important;
        }
        div.stButton > button[key="btn_pure_copy_frete"], div.stButton > button[key="btn_pure_copy_rastreio"] {
            background-color: #0f172a !important;
            color: #ffffff !important;
            font-weight: 600 !important;
            font-size: 15px !important;
            padding: 14px !important;
            border-radius: 10px !important;
            border: none !important;
            width: 100% !important;
            margin-top: 8px !important;
        }

        @media (max-width: 640px) {
          .block-container {padding: 3.4rem .85rem 1.5rem !important;}
          [data-testid="stVerticalBlock"] {gap:.65rem !important;}
          [data-testid="stHorizontalBlock"] {gap:.5rem !important; flex-wrap:wrap !important;}
          [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] [data-testid="stMetric"]) > [data-testid="stColumn"],
          [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] .ulog-kpi) > [data-testid="stColumn"] {flex: 1 1 calc(50% - .5rem) !important; width:calc(50% - .5rem) !important; min-width:0 !important;}
          [data-testid="stMetric"] {padding:.55rem .65rem;border:1px solid #dce5ef;border-radius:10px;background:white;}
          [data-testid="stMetricValue"] {font-size:clamp(1.1rem,5vw,1.65rem) !important;white-space:normal !important;overflow-wrap:anywhere;}
          [data-testid="stMetricLabel"] {white-space:normal !important;}
          h1 {font-size:1.65rem !important;line-height:1.2 !important;}
          h2 {font-size:1.35rem !important;} h3 {font-size:1.15rem !important;}
          h1,h2,h3,p {overflow-wrap:anywhere;}
          [data-testid="stMarkdownContainer"] hr {margin:.6rem 0 !important;}
          .ulog-brand {padding:12px !important;gap:10px !important;}
          .ulog-brand img {width:62px !important;}
          .ulog-brand-title {font-size:20px !important;line-height:1.2;}
          .ulog-brand small {font-size:11px;}
          .bloco-etapa,.card-frete {padding:12px !important;margin-bottom:8px !important;}
          .card-frete {gap:8px;overflow-wrap:anywhere;}
          .card-frete > * {min-width:0;}
          .titulo-etapa {margin-bottom:8px !important;font-size:14px !important;}
          [data-testid="stButton"] button,[data-testid="stDownloadButton"] button,[data-testid="stLinkButton"] a {min-height:44px;white-space:normal;}
          [data-testid="stCodeBlock"] pre,[data-testid="stCodeBlock"] code {white-space:pre-wrap !important;overflow-wrap:anywhere !important;word-break:break-word !important;font-size:12px !important;}
          [data-testid="stFileUploaderDropzone"] {padding:.65rem !important;flex-wrap:wrap;}
          [data-testid="stFileUploaderDropzone"] small {font-size:11px;}
          .ulog-kpi {padding:7px 10px !important;}
          .ulog-actions a {min-width:0 !important;font-size:13px;padding:10px 6px !important;}
          .ulog-step {font-size:10px !important;}
          .ulog-shipment {overflow-wrap:anywhere;}
        }
    </style>
""",
    unsafe_allow_html=True,
)


st.markdown('<style>\n:root {color-scheme:light;}\n[data-testid="stApp"],[data-testid="stAppViewContainer"],[data-testid="stHeader"] {background:#f5f7fa!important;color:#17233e;}\n[data-testid="stSidebar"] {background:#fff!important;}\n[data-testid="stCaptionContainer"] p {color:#52647a!important;}\n[data-testid="stVerticalBlockBorderWrapper"] {border-color:#dce4ee!important;border-radius:14px;background:white;}\n[data-baseweb="input"],[data-baseweb="textarea"],[data-baseweb="select"] > div {background:#fff!important;border-color:#cbd5e1!important;}\ninput,textarea {color:#17233e!important;-webkit-text-fill-color:#17233e!important;}\ninput::placeholder,textarea::placeholder {color:#64748b!important;-webkit-text-fill-color:#64748b!important;}\n[data-baseweb="select"] {color:#17233e!important;}\n[data-testid="stButton"] button,[data-testid="stDownloadButton"] button {border-radius:11px!important;}\n[data-testid="stMetric"] {background:#fff;border:1px solid #dce4ee;border-radius:12px;padding:12px;}\n.ulog-brand {background:#10234b!important;color:white!important;}\n.ulog-home-kpis {display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px;margin:8px 0 12px;}\n.ulog-home-kpis div {background:#fff;border:1px solid #dce4ee;border-radius:12px;padding:12px;}\n.ulog-home-kpis strong {display:block;font-size:25px;line-height:1.2;} .ulog-home-kpis small {color:#52647a;font-size:12px;}\n.ulog-greeting {font-size:24px;font-weight:800;margin:8px 0 2px;} .ulog-sub {color:#52647a;font-size:13px;}\n[class*="st-key-home_grid"] [data-testid="stButton"] button {min-height:88px;white-space:pre-line!important;text-align:center;padding:10px!important;background:#fff!important;color:#10234b!important;border:1px solid #dce4ee!important;}\n[class*="st-key-home_grid"] [data-testid="stButton"] button p {white-space:pre-line!important;font-size:14px;line-height:1.4;}\n[class*="st-key-bottom_nav"] {background:#fff;padding:10px;border:1px solid #dce4ee;border-radius:12px;}\n[class*="st-key-bottom_nav"] button {min-height:44px;padding:4px!important;white-space:normal;}\n@media(max-width:768px){\n.block-container {padding:3.5rem .85rem 4rem!important;}\n[class*="st-key-home_grid"] [data-testid="stHorizontalBlock"], [class*="st-key-product_grid"] [data-testid="stHorizontalBlock"], [class*="st-key-bottom_nav"] [data-testid="stHorizontalBlock"] {flex-wrap:nowrap!important;gap:8px!important;}\n[class*="st-key-home_grid"] [data-testid="stColumn"], [class*="st-key-product_grid"] [data-testid="stColumn"], [class*="st-key-bottom_nav"] [data-testid="stColumn"] {flex:1 1 0!important;width:0!important;min-width:0!important;}\n[class*="st-key-product_grid"] [data-testid="stWidgetLabel"] p {font-size:12px!important;}\n[class*="st-key-product_grid"] [data-testid="stNumberInput"] button {width:30px!important;min-width:30px!important;}\n[class*="st-key-bottom_nav"] button p {font-size:11px!important;}\n.ulog-home-kpis div {padding:9px 7px;} .ulog-home-kpis small {font-size:11px;}\n[data-testid="stDataFrame"] {max-width:100%;}\n}\n</style>', unsafe_allow_html=True)

st.session_state['_table_seq']=0
st.markdown("""<style>
.ulog-mobile-table {display:none;}
[class*="st-key-bottom_nav"] {display:none;}
@media(max-width:768px){
[class*="st-key-desktop_table_"] {display:none!important;}
.ulog-mobile-table {display:grid;gap:10px;}
.ulog-mobile-table article {background:white;border:1px solid #dce4ee;border-radius:12px;padding:12px;display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;}
.ulog-mobile-table small,.ulog-mobile-table strong {display:block;overflow-wrap:anywhere;}
.ulog-mobile-table small {color:#52647a;font-size:11px;} .ulog-mobile-table strong {font-size:14px;color:#17233e;}
[class*="st-key-bottom_nav"] {display:block!important;position:fixed!important;bottom:0;left:0;right:0;width:100%!important;z-index:999;padding:8px 8px calc(8px + env(safe-area-inset-bottom))!important;border-radius:0!important;box-shadow:0 -3px 12px #10234b15;}
.block-container {padding-bottom:9rem!important;}
[class*="st-key-delivery_nav"] [data-testid="stHorizontalBlock"], [class*="st-key-delivery_kpis"] [data-testid="stHorizontalBlock"] {flex-wrap:nowrap!important;gap:10px!important;}
[class*="st-key-delivery_nav"] [data-testid="stColumn"], [class*="st-key-delivery_kpis"] [data-testid="stColumn"] {flex:1 1 0!important;width:0!important;min-width:0!important;}
[class*="st-key-delivery_kpis"] button {min-height:54px;}
.ulog-kpi-grid {gap:12px!important;} .ulog-kpi {margin:0!important;}
}
</style>""",unsafe_allow_html=True)

@st.cache_data(ttl=3600)
def carregar_e_limpar_dados():
    try:
        df = pd.read_excel(
            ROOT / "SISTEMA_DE_FRETES_AUTOMATIZADO.xlsx", sheet_name="Plan1"
        )
    except Exception:
        return pd.DataFrame()

    df.columns = [str(c).strip().upper() for c in df.columns]

    pares = [
        (
            "TRANSPORTADORA",
            "ENVIO",
            "FONE",
            "PRAZO",
            "FRETE",
            "NF",
            "VALOR MINIMO A PARTIR DE",
        ),
        (
            "TRANPORTADORA 2",
            "ENVIO 2",
            "FONE 2",
            "PRAZO 2",
            "FRETE 2",
            "NF 2",
            "VALOR MINIMO 2",
        ),
        (
            "TRANSPORTADORA 3",
            "ENVIO 3",
            "FONE 3",
            "PRAZO 3",
            "FRETE 3",
            "NF 3",
            "VALOR 3",
        ),
        (
            "TRANSPORTADORA 4",
            "ENVIO 4",
            "FONE 4",
            "PRAZO 4",
            "FRETE 4",
            "NF 4",
            "VALOR 4",
        ),
        (
            "TRANSPORTADORA 5",
            "ENVIO 5",
            "FONE 5",
            "PRAZO 5",
            "FRETE 5",
            "NF 5",
            "VALOR 5",
        ),
        (
            "TRANSPORTADORA 6",
            "ENVIO 6",
            "FONE2",
            "PRAZO 6",
            "FRETE 6",
            "NF 6",
            "VALOR 6",
        ),
        (
            "TRANSPORTADORA 7",
            "ENVIO 7",
            "FONE 7",
            "PRAZO 7",
            "FRETE 7",
            "NF 7",
            "VALOR MINIMO 7",
        ),
    ]

    cidade_col = (
        [c for c in df.columns if "CIDADE" in c][0]
        if any("CIDADE" in c for c in df.columns)
        else None
    )
    uf_col = (
        [c for c in df.columns if "UF" in c][0]
        if any("UF" in c for c in df.columns)
        else None
    )

    if not cidade_col or not uf_col:
        return pd.DataFrame()

    linhas = []
    for _, r in df.iterrows():
        cidade = str(r[cidade_col]).strip().upper()
        uf = str(r[uf_col]).strip().upper()
        if not cidade or cidade in ["NAN", "-", ""] or uf in ["NAN", "-", ""]:
            continue

        for t_col, env_col, fon_col, prz_col, frt_col, nf_col, val_col in pares:

            def buscar(nome):
                for c in df.columns:
                    if c.replace(" ", "") == nome.replace(" ", ""):
                        val = r[c]
                        return str(val).strip() if pd.notna(val) else "-"
                return "-"

            t_name = buscar(t_col)
            if t_name and t_name not in ["-", "0", "NAN", ""]:
                linhas.append({
                    "CIDADE": cidade,
                    "UF": uf,
                    "TRANSPORTADORA": t_name,
                    "ROTA_ENVIO": buscar(env_col),
                    "FONE": buscar(fon_col),
                    "PRAZO": buscar(prz_col),
                    "TIPO_FRETE": buscar(frt_col),
                    "EXIGE_NF": buscar(nf_col),
                    "VALOR_MINIMO": buscar(val_col),
                })
    return pd.DataFrame(linhas)


df_fretes_fixos = carregar_e_limpar_dados()


@st.cache_data(show_spinner=False)
def arrumar_imagem_local(caminho):
    try:
        with open(caminho, "rb") as image_file:
            return base64.b64encode(image_file.read()).decode()
    except Exception:
        return ""


img_base64 = arrumar_imagem_local(ROOT / "Logo_unicammodas.PNG")

# V3: painel compacto e navegação
from modules_ui import tools_page, scale_html
from logistics import brl
from datetime import datetime
from zoneinfo import ZoneInfo
st.markdown("""<style>@media(max-width:768px){
[class*="st-key-history_actions394_"] [data-testid="stHorizontalBlock"], .st-key-label_sources394 [data-testid="stHorizontalBlock"] {flex-wrap:nowrap!important;gap:8px!important;}
[class*="st-key-history_actions394_"] [data-testid="stColumn"], .st-key-label_sources394 [data-testid="stColumn"] {flex:1 1 0!important;width:0!important;min-width:0!important;}
.st-key-delivery_kpis button {min-height:34px!important;padding:3px 5px!important;border-radius:8px!important;}
.st-key-delivery_kpis button p {font-size:12px!important;line-height:1.1!important;}
.st-key-delivery_kpis [data-testid="stVerticalBlock"] {gap:4px!important;}
.st-key-delivery_kpis [data-testid="stHorizontalBlock"] {gap:5px!important;}
.st-key-delivery_nav button {min-height:44px!important;}
}</style>""",unsafe_allow_html=True)
st.markdown("<style>" + (ROOT / "mobile.css").read_text(encoding="utf-8") + "</style>", unsafe_allow_html=True)
st.markdown(f"""<div class='ulog-brand' style='display:flex;align-items:center;gap:20px;background:#10234b;padding:18px 24px;border-radius:16px;color:white'><img src='data:image/png;base64,{img_base64}' style='width:100px;max-width:25%'><div><div class='ulog-brand-title' style='font-size:28px;font-weight:800'>UNICAM LOG <span style='font-size:12px;color:#93c5fd'>V3.9.4</span></div><div style='color:#c4d8f3'>Central de Inteligência Logística</div><small>AQUI SOMOS VOCÊ!</small></div></div>""",unsafe_allow_html=True)
if not rastreio_param:
    from database import require_login
    profile, allowed = require_login()
    if lab():
        st.info("Homologação isolada · apenas dados fictícios · compartilhamento simulado")
        allowed = allowed & {"inicio", "historico", "pedido", "cotacao"}
    if receipt := st.session_state.pop("_draft_receipt", None):
        st.success(receipt)
    if st.session_state.tela_ativa not in allowed:
        st.session_state.tela_ativa = 'inicio'
    store = drafts.begin(profile, allowed)
    draft = drafts.current()
    pages={'inicio':'Início','cotacao':'Cotação','rastreio':'Rastreamento','pedido':'Importar PDF','embalagem':'Embalagem','etiqueta':'Etiquetas','historico':'Histórico'}
    with st.sidebar:
        st.title('UNICAM LOG')
        for key,label in pages.items():
            if key not in allowed: continue
            if st.button(label,key='nav_'+key,use_container_width=True,type='primary' if st.session_state.tela_ativa==key else 'secondary'):
                st.session_state.tela_ativa=key; st.rerun()
        st.caption('Ambiente de teste • V3.9.4')
    if st.session_state.tela_ativa=='inicio':
        st.markdown(f'<div class="ulog-greeting">Olá, {html.escape(str(profile.get("nome", ""))) }!</div><div class="ulog-sub">Visão geral das suas operações</div>',unsafe_allow_html=True)
        if 'rastreio' in allowed:
            try:
                from database import client
                from rastreamento_ui import group
                recent=client().table('rastreamentos').select('status').order('criado_em',desc=True).limit(500).execute().data
                counts=[len(recent),sum(group(r['status'])=='Em trânsito' for r in recent),sum(group(r['status'])=='Entregue' for r in recent)]
                st.markdown('<div class="ulog-home-kpis">'+''.join(f'<div><strong style="color:{c}">{n}</strong><small>{label}</small></div>' for n,label,c in zip(counts,['Envios','Em trânsito','Entregues'],['#10234b','#a45113','#15803d']))+'</div>',unsafe_allow_html=True)
                st.caption('Até 500 envios recentes disponíveis para seu perfil.')
            except Exception:
                st.caption('Indicadores temporariamente indisponíveis.')
        st.markdown('### Operações rápidas')
        cards=[('cotacao','▦  Cotação','Calcular fretes'),('rastreio','🚚  Rastreamento','Monitorar entregas'),('pedido','▤  Importar pedido','Unificar PDFs'),('embalagem','📦  Embalagem','Peso e medidas'),('etiqueta','▧  Etiquetas','Gerar e imprimir'),('historico','◷  Histórico','Consultar registros')]
        cards=[card for card in cards if card[0] in allowed]
        with st.container(key='home_grid'):
            for i in range(0,len(cards),2):
                for col,(key,title,desc) in zip(st.columns(2),cards[i:i+2]):
                    with col:
                        if st.button(title+'\n'+desc,key='home_'+key,use_container_width=True):
                            st.session_state.tela_ativa=key; st.rerun()
    elif st.session_state.tela_ativa == 'historico':
        from database import history_page
        history_page(profile)
    elif st.session_state.tela_ativa in ('pedido','embalagem','etiqueta'): tools_page(st.session_state.tela_ativa)
    if st.session_state.tela_ativa!='inicio' and st.button('← Voltar ao início'): st.session_state.tela_ativa='inicio'; st.rerun()

# TELA COTAÇÃO
if st.session_state.tela_ativa == "cotacao" and not rastreio_param:

    # PASSO 1
    st.markdown("---")
    st.markdown(
        '<div class="titulo-etapa">📍 PASSO 1: Destino do Pedido</div>',
        unsafe_allow_html=True,
    )
    col1, col2, col3 = st.columns([1.5, 2, 1])

    with col1:
        cep_input = st.text_input(
            "📬 Digite o CEP do Cliente:",
            placeholder="00000000",
            max_chars=9,
            key="cep_input_fiel",
        )

    desabilitar_campos = False
    cep_changed = cep_input != st.session_state.get("ultimo_cep")
    if cep_changed:
        st.session_state["cidade_input_fiel"] = ""
        st.session_state["uf_input_fiel"] = ""
        st.session_state["ultimo_cep"] = cep_input
    if not lab() and cep_input and (not draft or cep_changed):
        cep_limpo = cep_input.replace("-", "").replace(" ", "")
        if len(cep_limpo) == 8 and cep_limpo.isdigit():
            try:
                resposta = requests.get(
                    f"https://opencep.com/v1/{cep_limpo}", timeout=3
                ).json()
                if resposta.get("localidade"):
                    st.session_state["cidade_input_fiel"] = resposta.get(
                        "localidade", ""
                    ).upper()
                    st.session_state["uf_input_fiel"] = resposta.get(
                        "uf", ""
                    ).upper()
                    desabilitar_campos = True
            except Exception:
                pass

    with col2:
        st.text_input(
            "📍 Cidade Identificada:",
            disabled=desabilitar_campos,
            key="cidade_input_fiel",
        )
    with col3:
        st.text_input(
            "🏳️ UF:", disabled=desabilitar_campos, key="uf_input_fiel"
        )
    st.markdown("</div>", unsafe_allow_html=True)

    # PASSO 2
    st.markdown("---")
    st.markdown(
        '<div class="titulo-etapa">👖 PASSO 2: Produtos</div>',
        unsafe_allow_html=True,
    )
    with st.container(key="product_grid"):
        a, b = st.columns(2)
        with a: qtd_calcas = st.number_input('Calças', min_value=0, value=0, key='calc_un')
        with b: qtd_bermudas = st.number_input('Bermudas', min_value=0, value=0, key='berm_un')
        a, b = st.columns(2)
        with a: qtd_shorts = st.number_input('Shorts', min_value=0, value=0, key='shor_un')
        with b: qtd_camisas = st.number_input('Camisas', min_value=0, value=0, key='cam_un')
        a, b = st.columns(2)
        with a: qtd_saias = st.number_input('Saias', min_value=0, value=0, key='saia_un')
        with b: qtd_croppeds = st.number_input('Croppeds', min_value=0, value=0, key='crop_un')
        a, b = st.columns(2)
        with a: qtd_gola_o = st.number_input('Gola O', min_value=0, value=0, key='gola_un')
        with b: qtd_tshirt = st.number_input('T-Shirt', min_value=0, value=0, key='tsh_un')
        a, b = st.columns(2)
        with a: qtd_polo = st.number_input('Gola Polo', min_value=0, value=0, key='polo_un')
        with b: qtd_vestidos = st.number_input('Vestidos', min_value=0, value=0, key='vest_un')
        a, b = st.columns(2)
        with a: qtd_conjuntos = st.number_input('Conjuntos', min_value=0, value=0, key='conj_un')
        with b: qtd_bones = st.number_input('Bonés', min_value=0, value=0, key='bone_un')
        extras = {}
        a, b = st.columns(2)
        with a: extras['sacola_un'] = st.number_input('Sacolas', min_value=0, value=0, key='sacola_un')
        with b: extras['regata_un'] = st.number_input('Regatas', min_value=0, value=0, key='regata_un')
        a, b = st.columns(2)
        with a: extras['body_un'] = st.number_input('Bodys', min_value=0, value=0, key='body_un')
        with b: extras['outros_un'] = st.number_input('Outros', min_value=0, value=0, key='outros_un')
    peso_extra = sum(extras[k]*w for k,w in [("sacola_un",.06),("regata_un",.15),("body_un",.2),("outros_un",.3)])
    peso_pecas_puro = peso_extra + (
        (qtd_calcas * 0.60)
        + (qtd_bermudas * 0.40)
        + (qtd_shorts * 0.35)
        + (qtd_gola_o * 0.25)
        + (qtd_tshirt * 0.25)
        + (qtd_polo * 0.32)
        + (qtd_vestidos * 0.55)
        + (qtd_conjuntos * 0.50)
        + (qtd_bones * 0.10)
        + (qtd_camisas * 0.25)
        + (qtd_saias * 0.30)
        + (qtd_croppeds * 0.15)
    )
    peso_total_calculado = peso_pecas_puro + (
        0.4 if peso_pecas_puro > 0 else 0
    )
    total_pecas = sum(extras.values()) + (
        qtd_calcas
        + qtd_bermudas
        + qtd_shorts
        + qtd_gola_o
        + qtd_tshirt
        + qtd_polo
        + qtd_vestidos
        + qtd_conjuntos
        + qtd_bones
        + qtd_camisas
        + qtd_saias
        + qtd_croppeds
    )

    st.markdown("### Configuração do envio")
    with st.container(border=True):
        valor_manual_nf_txt = st.text_input(
            "✍️ Valor Real da NF (Opcional):", key="nf_manual_txt"
        ).strip()
        valor_manual_nf = 0.0
        if valor_manual_nf_txt:
            try:
                valor_manual_nf = float(
                    valor_manual_nf_txt.replace(".", "").replace(",", ".") if "," in valor_manual_nf_txt else valor_manual_nf_txt
                )
            except ValueError:
                st.warning("Valor inválido; será usada a estimativa de mercadoria.")

        meio_envio_selecionado = st.selectbox(
            "📦 Regra de Divisão:",
            [
                "Padrão (Dividir acima de 50 kg)",
                "Correios / J&T / Azul Cargo (Dividir acima de 30 kg)",
                "Não Dividir fardo",
            ],
            key="box_regra_divisao_fardo",
        )

        num_volumes = 1
        if total_pecas > 0:
            if (
                meio_envio_selecionado == "Padrão (Dividir acima de 50 kg)"
                and peso_total_calculado > 50.0
            ):
                num_volumes = math.ceil(peso_total_calculado / 50.0)
            elif (
                meio_envio_selecionado
                == "Correios / J&T / Azul Cargo (Dividir acima de 30 kg)"
                and peso_total_calculado > 30.0
            ):
                num_volumes = math.ceil(peso_total_calculado / 30.0)

        if total_pecas:
            limite = 30 if meio_envio_selecionado.startswith("Correios") else 50
            if meio_envio_selecionado != "Não Dividir fardo":
                num_volumes = max(1, math.ceil(peso_pecas_puro / (limite - 0.4)))
            if draft:
                if draft.data.get("auto_volumes", num_volumes) != num_volumes:
                    st.session_state["volumes_reais"] = num_volumes
                draft.data["auto_volumes"] = num_volumes
            num_volumes = int(st.number_input("Volumes (ajuste manual)", min_value=1, max_value=max(100, num_volumes), value=num_volumes, key="volumes_reais" if draft else None))
            peso_total_calculado = peso_pecas_puro + 0.4 * num_volumes
        peso_por_volume = (
            peso_total_calculado / num_volumes if num_volumes > 0 else 0
        )
        pecas_por_volume = (
            math.ceil(total_pecas / num_volumes) if num_volumes > 0 else 0
        )

        if total_pecas == 0:
            tipo_embalagem, comp, larg, alt, classificacao_tamanho = (
                "Nenhum produto",
                0,
                0,
                0,
                "Sem Carga",
            )
        elif pecas_por_volume <= 15:
            tipo_embalagem, comp, larg, alt, classificacao_tamanho = (
                "Caixa Pequena",
                40,
                30,
                20,
                "PP (Caixa Pequena)",
            )
        elif pecas_por_volume <= 30:
            tipo_embalagem, comp, larg, alt, classificacao_tamanho = (
                "Caixa Média",
                50,
                40,
                30,
                "P (Caixa Média)",
            )
        elif pecas_por_volume <= 60:
            tipo_embalagem, comp, larg, alt, classificacao_tamanho = (
                "Fardo Comercial",
                60,
                45,
                35,
                "M (Fardo Padrão)",
            )
        elif pecas_por_volume <= 120:
            tipo_embalagem, comp, larg, alt, classificacao_tamanho = (
                "Fardo Comercial",
                80,
                50,
                40,
                "G (Fardo Grande)",
            )
        else:
            tipo_embalagem, comp, larg, alt, classificacao_tamanho = (
                "Fardo Comercial",
                100,
                60,
                50,
                "XG (Fardo Master)",
            )

        if total_pecas and st.checkbox("Informar peso e medidas reais por volume", key="medidas_reais" if draft else None):
            peso_por_volume = st.number_input("Peso por volume (kg)", min_value=0.1, value=round(peso_por_volume, 2), key="peso_real" if draft else None)
            comp = st.number_input("Comprimento (cm)", min_value=1, value=comp, key="comprimento" if draft else None)
            larg = st.number_input("Largura (cm)", min_value=1, value=larg, key="largura" if draft else None)
            alt = st.number_input("Altura (cm)", min_value=1, value=alt, key="altura" if draft else None)
            peso_total_calculado = peso_por_volume * num_volumes
        st.caption(f"Cubagem estimada: {comp*larg*alt*num_volumes/1000000:.3f} m³. Confirme após embalar.")

        orientacao_texto = (
            "Fardo em Pé" if "G" in classificacao_tamanho else "Fardo Deitado"
        )

        valor_nf_calculado = (
            (qtd_calcas * 99.00)
            + (qtd_bermudas * 70.00)
            + (qtd_shorts * 79.50)
            + (qtd_camisas * 107.50)
            + (qtd_saias * 83.50)
            + (qtd_croppeds * 49.00)
            + (qtd_gola_o * 42.50)
            + (qtd_tshirt * 42.50)
            + (qtd_polo * 60.00)
            + (qtd_vestidos * 89.50)
            + (qtd_conjuntos * 110.00)
            + (qtd_bones * 47.50)
        )
        valor_para_seguro = (
            valor_manual_nf if valor_manual_nf > 0 else valor_nf_calculado
        )

        st.info(
            f"**📊 Resumo:** {total_pecas} un | {peso_total_calculado:.2f} kg |"
            f" Valor declarado estimado ou informado: R$ {valor_para_seguro:.2f}"
        )
    st.markdown("</div>", unsafe_allow_html=True)

    btn_calcular = st.button(
        "🚀 CALCULAR FRETE E GERAR WHATSAPP",
        type="primary",
        use_container_width=True,
        key="trigger_calculo",
        on_click=resetar_texto_whatsapp,
    )

    draft_record = None
    if draft:
        inputs = [cep_input, st.session_state.cidade_input_fiel, st.session_state.uf_input_fiel,
                  [st.session_state[k] for k in sorted(drafts.QUANTITIES)],
                  num_volumes, peso_total_calculado, comp, larg, alt, valor_para_seguro, meio_envio_selecionado]
        draft.data["summary"] = inputs
        if draft.stale(inputs):
            st.warning("Tarifas antigas ou dados alterados. Calcule novamente para revalidar antes de compartilhar.")
    reuse = bool(draft and not btn_calcular)
    if btn_calcular or (draft.data.get("result") if draft else st.session_state.get("frete_calculado_ok", False)):
        st.session_state["frete_calculado_ok"] = True
        cidade_busca = (
            st.session_state.get("cidade_input_fiel", "").strip().upper()
        )
        uf_busca = st.session_state.get("uf_input_fiel", "").strip().upper()

        if not cidade_busca or len(uf_busca) != 2 or total_pecas == 0:
            st.error(
                "❌ Preencha o CEP/Cidade e adicione produtos para calcular."
            )
        else:
            st.markdown("---")
            st.markdown(
                f'<div class="titulo-etapa">📐 Dimensões e Comparativo de'
                f" Escala ({orientacao_texto})</div>",
                unsafe_allow_html=True,
            )

            v_col1, v_col2 = st.columns([1, 1.2])

            with v_col1:
                txt_vol_detalhe = (
                    "<p style='margin: 0 0 8px 0; font-size: 14px; color:"
                    " #b45309; font-weight: 600;'>⚠️ Carga Dividida:"
                    f" {num_volumes} Volumes ({meio_envio_selecionado})</p>"
                    if num_volumes > 1
                    else ""
                )
                st.html(f"""
<div style="background-color: #f8fafc; padding: 20px; border-radius: 12px; border: 1px solid #e2e8f0; font-family: sans-serif;">
{txt_vol_detalhe}
<p style="margin: 0 0 8px 0; font-size: 14px; color: #334155;"><b>Quantidade Total de Volumes:</b> {num_volumes} volume(s)</p>
<p style="margin: 0 0 8px 0; font-size: 14px; color: #334155;"><b>Classificação (por volume):</b> {classificacao_tamanho}</p>
<p style="margin: 0 0 8px 0; font-size: 14px; color: #334155;"><b>Peso por Volume:</b> {peso_por_volume:.2f} kg</p>
<p style="margin: 0 0 8px 0; font-size: 14px; color: #334155;"><b>Comprimento:</b> {comp} cm</p>
<p style="margin: 0 0 8px 0; font-size: 14px; color: #334155;"><b>Largura:</b> {larg} cm</p>
<p style="margin: 0 0 0 0; font-size: 14px; color: #334155;"><b>Altura:</b> {alt} cm</p>
</div>
""")

            with v_col2:
                st.html(scale_html([(comp, larg, alt)] * num_volumes))
            st.markdown("</div>", unsafe_allow_html=True)

            opcoes_whatsapp = []
            cotacoes_api = []

            if not lab() and not reuse and cep_input and re.fullmatch(r"\d{8}", cep_input.replace("-", "").replace(" ", "")):
                cotacoes_api, status_frenet = cotar_frenet(
                    cep_input,
                    peso_total_calculado,
                    comp,
                    larg,
                    alt,
                    valor_para_seguro,
                    num_volumes,
                )

                from correios_api import cotar_correios
                correios, status_correios = cotar_correios(cep_input, peso_total_calculado, comp, larg, alt, valor_para_seguro, num_volumes)
                cotacoes_api.extend(correios)
                cotacoes_api.sort(key=lambda x: float(x["VALOR_MINIMO"].replace(",", ".")))
                if status_correios != "OK":
                    st.warning("Correios — " + status_correios)
                if status_frenet != "OK":
                    st.caption("Frenet: outras transportadoras podem estar indisponíveis.")
                if cotacoes_api:
                    st.markdown("### ⚡ Cotação Online")
                    for item in cotacoes_api:
                        txt_detalhe_item = (
                            f"\n_{item['DETALHE_TRANSPORTE']}_"
                            if item.get("DETALHE_TRANSPORTE")
                            else ""
                        )
                        opcoes_whatsapp.append(
                            f"🚛 *{item['TRANSPORTADORA']}*\n💰 Valor:"
                            f" {"Sob consulta" if str(item['VALOR_MINIMO']).strip().upper() in ("COTAR", "NAN", "NONE", "-") else "R$ " + str(item['VALOR_MINIMO'])}\n⏱️ Prazo:"
                            f" {item['PRAZO']}{txt_detalhe_item}\n"
                        )

                        html_detalhe = (
                            f'<br><span style="font-size:11px;'
                            f' color:#0284c7;">{item["DETALHE_TRANSPORTE"].replace(chr(10), "<br>")}</span>'
                            if item.get("DETALHE_TRANSPORTE")
                            else ""
                        )

                        st.markdown(
                            f"""
                        <div class="card-frete" style="border-left: 5px solid #2563eb;">
                            <div>
                                <strong style="font-size:16px; color:#0f172a;"><b>🚛 {item['TRANSPORTADORA']}</b></strong><br>
                                <span style="font-size:12px; color:#94a3b8;">⏱️ Prazo: {item['PRAZO']}</span>{html_detalhe}
                            </div>
                            <div style="text-align: right;"><span style="font-size:18px; font-weight:700; color:#0f172a;">{"Sob consulta" if str(item['VALOR_MINIMO']).strip().upper() in ("COTAR", "NAN", "NONE", "-") else "R$ " + str(item['VALOR_MINIMO'])}</span></div>
                        </div>
                        """,
                            unsafe_allow_html=True,
                        )
                else:
                    st.warning("Nenhuma cotação online disponível.")

            if not reuse and not df_fretes_fixos.empty:
                resultados_fixos = df_fretes_fixos[
                    (df_fretes_fixos["CIDADE"] == cidade_busca)
                    & (df_fretes_fixos["UF"] == uf_busca)
                ]

                if not resultados_fixos.empty:
                    transportadoras_online = [
                        item["TRANSPORTADORA"].upper() for item in cotacoes_api
                    ]

                    resultados_filtrados = []
                    for idx, row in resultados_fixos.iterrows():
                        nome_planilha = (
                            str(row["TRANSPORTADORA"]).upper().strip()
                        )
                        ja_existe_online = any(
                            transp_api in nome_planilha
                            or nome_planilha in transp_api
                            for transp_api in transportadoras_online
                        )
                        if not ja_existe_online and not any(x in nome_planilha for x in ("CORREIO", "SEDEX")) and nome_planilha != "PAC":
                            resultados_filtrados.append(row)

                    if resultados_filtrados:
                        st.markdown("### 🏁 Outras Transportadoras")
                        for row in resultados_filtrados:
                            nome_transp_raw = str(row["TRANSPORTADORA"]).upper().strip()
                            print_prazo = str(row["PRAZO"])
                            if (
                                "cotar" not in print_prazo.lower()
                                and "dias" not in print_prazo.lower()
                                and print_prazo != "-"
                            ):
                                print_prazo = f"{print_prazo} Dias"

                            if "CARVALIMA" in nome_transp_raw:
                                taxa_transbessa = 30.0 * float(num_volumes)

                                if peso_total_calculado <= 10.0:
                                    val_carvalima = 84.33
                                elif peso_total_calculado <= 30.0:
                                    val_carvalima = 138.39
                                elif peso_total_calculado <= 70.0:
                                    val_carvalima = 210.83
                                else:
                                    excesso_kg = peso_total_calculado - 70.0
                                    val_carvalima = 210.83 + (excesso_kg * 2.90)

                                total_bessa_carvalima = taxa_transbessa + val_carvalima

                                val_total_fmt = f"{total_bessa_carvalima:.2f}".replace(".", ",")
                                val_carvalima_fmt = f"{val_carvalima:.2f}".replace(".", ",")
                                val_bessa_fmt = f"{taxa_transbessa:.2f}".replace(".", ",")

                                html_detalhe_carvalima = (
                                    f'<br><span style="font-size:11px; color:#0284c7;">'
                                    f"🚚 Transbessa (Jaraguá ➔ Goiânia): R$ {val_bessa_fmt} ({num_volumes} vol. x R$ 30,00)<br>"
                                    f"📦 Carvalima (Goiânia ➔ Destino): R$ {val_carvalima_fmt} (Faixa para {peso_total_calculado:.2f} kg)"
                                    f"</span>"
                                )

                                st.markdown(
                                    f"""
                                <div class="card-frete" style="border-left: 5px solid #1e3a8a;">
                                    <div>
                                        <strong style="font-size:16px; color:#0f172a;"><b>🚛 {row['TRANSPORTADORA']}</b></strong><br>
                                        <span style="font-size:12px; color:#64748b;">⏱️ Prazo: {print_prazo} | 📞 Fone: {row['FONE']}</span>
                                        {html_detalhe_carvalima}
                                    </div>
                                    <div style="text-align: right;">
                                        <span style="font-size:18px; font-weight:700; color:#0f172a;">R$ {val_total_fmt}</span>
                                    </div>
                                </div>
                                """,
                                    unsafe_allow_html=True,
                                )

                                opcoes_whatsapp.append(
                                    f"🚛 *{row['TRANSPORTADORA']}*\n"
                                    f"💰 Estimativa pela tabela: R$ {val_total_fmt} (confirmar)\n"
                                    f"⏱️ Prazo: {print_prazo}\n"
                                    f"_(Transbessa R$ {val_bessa_fmt} + Carvalima R$ {val_carvalima_fmt})_\n"
                                )

                            else:
                                st.markdown(
                                    f"""
                                <div class="card-frete" style="border-left: 5px solid #1e3a8a;">
                                    <div>
                                        <strong style="font-size:16px; color:#0f172a;"><b>🚛 {row['TRANSPORTADORA']}</b></strong><br>
                                        <span style="font-size:13px; color:#64748b;">📍 Rota: {row['ROTA_ENVIO']} | 📞 Fone: {row['FONE']}</span><br>
                                        <span style="font-size:12px; color:#94a3b8;">⏱️ Prazo: {print_prazo} | 📄 Exige NF: {row['EXIGE_NF']}</span>
                                    </div>
                                    <div style="text-align: right;"><span style="font-size:12px; color:#64748b; font-weight:600;">Mínimo</span><br><span style="font-size:18px; font-weight:700; color:#0f172a;">{"Sob consulta" if str(row['VALOR_MINIMO']).strip().upper() in ("COTAR", "NAN", "NONE", "-") else "R$ " + str(row['VALOR_MINIMO'])}</span></div>
                                </div>
                                """,
                                    unsafe_allow_html=True,
                                )

                                opcoes_whatsapp.append(
                                    f"🚛 *{row['TRANSPORTADORA']}*\n"
                                    f"💰 Mínimo: {"Sob consulta" if str(row['VALOR_MINIMO']).strip().upper() in ("COTAR", "NAN", "NONE", "-") else "R$ " + str(row['VALOR_MINIMO'])}\n"
                                    f"⏱️ Prazo: {print_prazo}\n"
                                    f"📞 Contato: {row['FONE']}\n"
                                )

            if draft:
                if btn_calcular:
                    drafts.results(draft, inputs, opcoes_whatsapp)
                opcoes_whatsapp = draft.data.get("result", {}).get("options", [])
            if opcoes_whatsapp:
                st.markdown(
                    '<div class="bloco-etapa" style="border-top-color:'
                    ' #25d366;">',
                    unsafe_allow_html=True,
                )
                def clean_option(option):
                    lines=[]
                    for line in option.splitlines():
                        if line.startswith("💰 Mínimo: R$ ") and "COTAR" in line.upper(): line="💰 Valor: sob consulta"
                        if re.search(r":\s*(?:-|COTAR|SITE|NAN|NONE)\s*$",line,re.I): continue
                        lines.append(line)
                    return "\n".join(lines)
                options = [clean_option(x) for x in opcoes_whatsapp]
                selected = drafts.choose(draft, options) if draft else [x for i,x in enumerate(options) if st.checkbox(x.splitlines()[0].replace("*", ""), value=True, key=f"frete_opcao_{i}")]
                texto_opcoes = "\n\n".join(selected)
                mensagem_vendedor = (
                    "Olá! Segue a cotação de frete para o seu pedido da *Unicam"
                    " Modas*:\n\n"
                    f"📍 *Destino:*\n{cidade_busca} - {uf_busca}\n\n"
                    f"📦 *Volume estimado:*\n{total_pecas} peças"
                    f" ({peso_total_calculado:.2f} kg) | {num_volumes} volume(s)\n{comp} × {larg} × {alt} cm por volume\n\n"
                    "-----------------------------------------\n"
                    "🚚 *OPÇÕES DE ENVIO:*\n\n"
                    f"{texto_opcoes}"
                    "-----------------------------------------\n\n"
                    "_Qual destas opções fica melhor para fazermos o seu envio?_"
                )

                if draft and draft.stale(inputs):
                    mensagem_vendedor = draft.data["result"].get("generated", mensagem_vendedor)
                    st.warning("Prévia da cotação anterior. Revalide as tarifas antes de usar.")
                texto_editavel = drafts.message(draft, mensagem_vendedor) if draft else st.text_area(
                    "Pré-visualização:",
                    value=mensagem_vendedor,
                    height=250,
                    key="txt_area_print_" + __import__("hashlib").sha256(mensagem_vendedor.encode()).hexdigest()[:16],
                )
                if not draft or (not draft.failed and not draft.stale(inputs)):
                    registro = {"Peças": total_pecas, "Destino": cidade_busca+" - "+uf_busca, "Volumes": num_volumes, "Peso kg": round(peso_total_calculado,2), "Cotação": texto_editavel, "CEP": cep_input, "Valor declarado": float(valor_para_seguro), "Dimensões": [int(comp), int(larg), int(alt)]}
                    if draft:
                        draft_record = registro
                if not draft:
                    from database import quote_save_button
                    quote_save_button(registro, profile)
                    link_whatsapp = f"https://api.whatsapp.com/send?text={urllib.parse.quote(texto_editavel)}"

                    st.markdown(
                        f"""
                        <a href="{link_whatsapp}" target="_blank" style="text-decoration: none;">
                            <div style="background: linear-gradient(135deg, #25d366 0%, #16a34a 100%); color: white; text-align: center; padding: 16px; border-radius: 12px; font-weight: 700; margin-bottom: 8px;">
                                📲 ENVIAR COTAÇÃO PARA O WHATSAPP DO CLIENTE
                            </div>
                        </a>
                    """,
                        unsafe_allow_html=True,
                    )

                    st_copy_to_clipboard(texto_editavel)

                st.markdown("</div>", unsafe_allow_html=True)


# --- RASTREAMENTO INTERNO ---
elif st.session_state.tela_ativa == "rastreio":
    from rastreamento_ui import page
    page(profile)

drafts.finish(store, st.session_state.tela_ativa)
if store and st.session_state.tela_ativa == "cotacao" and draft_record:
    drafts.commercial_actions(store, draft, inputs, draft_record)

# Navegação inferior: mesmos destinos e permissões do menu lateral.
if not rastreio_param:
    shortcuts=[(k,t) for k,t in [('inicio','⌂ Início'),('cotacao','▦ Cotar'),('rastreio','🚚 Entregas'),('historico','◷ Histórico')] if k in allowed]
    if shortcuts:
        with st.container(key='bottom_nav'):
            for col,(key,label) in zip(st.columns(len(shortcuts)),shortcuts):
                with col:
                    if st.button(label,key='bottom_'+key,use_container_width=True,type='primary' if st.session_state.tela_ativa==key else 'secondary'):
                        st.session_state.tela_ativa=key; st.rerun()

