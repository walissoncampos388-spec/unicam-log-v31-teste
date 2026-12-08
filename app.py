import base64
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

# VERIFICAÇÃO DE QUERY PARAMS (SE O CLIENTE CLICOU NO LINK DIRETO)
query_params = st.query_params
rastreio_param = query_params.get("rastreio", "")
transp_param = query_params.get("transp", "J&T Express")
cliente_param = query_params.get("cliente", "")  # PARAMETRO NOME DO CLIENTE

# CONTROLE DE NAVEGAÇÃO
if "tela_ativa" not in st.session_state:
    if rastreio_param:
        st.session_state.tela_ativa = "rastreio"
    else:
        st.session_state.tela_ativa = "inicio"

if "cidade_input_fiel" not in st.session_state:
    st.session_state["cidade_input_fiel"] = ""
if "uf_input_fiel" not in st.session_state:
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
                    if "JADLOG" not in nome_transp:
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
    </style>
""",
    unsafe_allow_html=True,
)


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
st.markdown(f"""<div style='display:flex;align-items:center;gap:20px;background:#10234b;padding:18px 24px;border-radius:16px;color:white'><img src='data:image/png;base64,{img_base64}' style='width:100px;max-width:25%'><div><div style='font-size:28px;font-weight:800'>UNICAM LOG <span style='font-size:12px;color:#93c5fd'>V3.4.2</span></div><div style='color:#c4d8f3'>Central de Inteligência Logística</div><small>AQUI SOMOS VOCÊ!</small></div></div>""",unsafe_allow_html=True)
if not rastreio_param:
    from database import require_login
    profile, allowed = require_login()
    if st.session_state.tela_ativa not in allowed:
        st.session_state.tela_ativa = 'inicio'
    pages={'inicio':'Início','cotacao':'Cotação','rastreio':'Rastreamento','pedido':'Importar PDF','embalagem':'Embalagem','etiqueta':'Etiquetas','historico':'Histórico'}
    with st.sidebar:
        st.title('UNICAM LOG')
        for key,label in pages.items():
            if key not in allowed: continue
            if st.button(label,key='nav_'+key,use_container_width=True,type='primary' if st.session_state.tela_ativa==key else 'secondary'):
                st.session_state.tela_ativa=key; st.rerun()
        st.caption('Ambiente de teste • V3.4.2')
    if st.session_state.tela_ativa=='inicio':
        st.title('Central de operações')
        st.caption('Escolha uma ferramenta para começar.')
        cards=[('cotacao','Cotação inteligente','Compare transportadoras e prazos'),('rastreio','Rastreamento','Consulte eventos disponíveis'),('pedido','Importar pedido PDF','Agrupe e separe mercadorias'),('embalagem','Peso e medidas','Organize volumes'),('etiqueta','Etiquetas','Gere PDF 10 × 15 cm'),('historico','Histórico','Consulte cotações salvas')]
        cards = [card for card in cards if card[0] in allowed]
        for i in range(0,len(cards),2):
            for col,(key,title,desc) in zip(st.columns(2),cards[i:i+2]):
                with col:
                    with st.container(border=True):
                        st.subheader(title); st.caption(desc)
                        if st.button('Abrir '+title,key='home_'+key,use_container_width=True): st.session_state.tela_ativa=key; st.rerun()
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
    if cep_input != st.session_state.get("ultimo_cep"):
        st.session_state["cidade_input_fiel"] = ""
        st.session_state["uf_input_fiel"] = ""
        st.session_state["ultimo_cep"] = cep_input
    if cep_input:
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
    c1, c2, c3 = st.columns(3)
    with c1:
        qtd_calcas = st.number_input(
            "Quantidade de Calças:", min_value=0, value=0, key="calc_un"
        )
        qtd_bermudas = st.number_input(
            "Quantidade de Bermudas:", min_value=0, value=0, key="berm_un"
        )
        qtd_shorts = st.number_input(
            "Quantidade de Shorts:", min_value=0, value=0, key="shor_un"
        )
        qtd_camisas = st.number_input(
            "Quantidade de Camisas:", min_value=0, value=0, key="cam_un"
        )
        qtd_saias = st.number_input(
            "Quantidade de Saias:", min_value=0, value=0, key="saia_un"
        )
        qtd_croppeds = st.number_input(
            "Quantidade de Croppeds:", min_value=0, value=0, key="crop_un"
        )

    with c2:
        qtd_gola_o = st.number_input(
            "Quantidade de Gola O:", min_value=0, value=0, key="gola_un"
        )
        qtd_tshirt = st.number_input(
            "Quantidade de T-Shirt:", min_value=0, value=0, key="tsh_un"
        )
        qtd_polo = st.number_input(
            "Quantidade de Gola Polo:", min_value=0, value=0, key="polo_un"
        )
        qtd_vestidos = st.number_input(
            "Quantidade de Vestidos:", min_value=0, value=0, key="vest_un"
        )
        qtd_conjuntos = st.number_input(
            "Quantidade de Conjuntos:", min_value=0, value=0, key="conj_un"
        )
        qtd_bones = st.number_input(
            "Quantidade de Bonés:", min_value=0, value=0, key="bone_un"
        )

    with c3:
        extras = {k: st.number_input(label, min_value=0, value=0, key=k) for k,label in [("sacola_un","Sacolas"),("regata_un","Regatas"),("body_un","Bodys"),("outros_un","Outros")]}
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
            num_volumes = int(st.number_input("Volumes (ajuste manual)", min_value=1, max_value=max(100, num_volumes), value=num_volumes))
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

        if total_pecas and st.checkbox("Informar peso e medidas reais por volume"):
            peso_por_volume = st.number_input("Peso por volume (kg)", min_value=0.1, value=round(peso_por_volume, 2))
            comp = st.number_input("Comprimento (cm)", min_value=1, value=comp)
            larg = st.number_input("Largura (cm)", min_value=1, value=larg)
            alt = st.number_input("Altura (cm)", min_value=1, value=alt)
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

    if btn_calcular or st.session_state.get("frete_calculado_ok", False):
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

            if cep_input and re.fullmatch(r"\d{8}", cep_input.replace("-", "").replace(" ", "")):
                cotacoes_api, status_frenet = cotar_frenet(
                    cep_input,
                    peso_total_calculado,
                    comp,
                    larg,
                    alt,
                    valor_para_seguro,
                    num_volumes,
                )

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
                    st.warning(f"⚠️ Diagnóstico API Frenet: {status_frenet}")

            if not df_fretes_fixos.empty:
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
                        if not ja_existe_online:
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
                selected = [x for i,x in enumerate(options) if st.checkbox(x.splitlines()[0].replace("*", ""), value=True, key=f"frete_opcao_{i}")]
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

                texto_editavel = st.text_area(
                    "Pré-visualização:",
                    value=mensagem_vendedor,
                    height=250,
                    key="txt_area_print_" + __import__("hashlib").sha256(mensagem_vendedor.encode()).hexdigest()[:16],
                )
                registro = {"Peças": total_pecas, "Destino": cidade_busca+" - "+uf_busca, "Volumes": num_volumes, "Peso kg": round(peso_total_calculado,2), "Cotação": texto_editavel, "CEP": cep_input, "Valor declarado": float(valor_para_seguro), "Dimensões": [int(comp), int(larg), int(alt)]}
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


# --- EXIBIÇÃO DA TELA: RASTREAMENTO DIRETO PARA CLIENTE OU USO INTERNO ---
elif st.session_state.tela_ativa == "rastreio" or rastreio_param:

    if rastreio_param:
        codigo_rastreio = rastreio_param
        transportadora_rastreio = transp_param

        txt_boas_vindas_cli = f"Olá, <b>{html.escape(cliente_param)}</b>! " if cliente_param else ""

        st.markdown(f"""
        <div class="bloco-etapa">
            <h3 style="color: #1e3a8a; margin-top: 0;">📦 {txt_boas_vindas_cli}Agradecemos pela sua compra</h3>
            <p style="color: #64748b; margin-bottom: 0;">Acompanhe o status da sua entrega com a <b>Unicam Modas</b>.</p>
        </div>
        """, unsafe_allow_html=True)

    else:
        st.markdown("---")
        st.markdown(
            '<div class="titulo-etapa">📦 PASSO ÚNICO: Gerar Rastreio para o Cliente</div>',
            unsafe_allow_html=True,
        )

        col_nome_cli, col_transp, col_cod, col_doc = st.columns([1.2, 1.2, 1.2, 1])

        with col_nome_cli:
            nome_cliente_rastreio = st.text_input(
                "Nome do Cliente:",
                placeholder="Ex: Maria Silva",
                key="campo_nome_cliente_estavel",
            ).strip()

        with col_transp:
            transportadora_rastreio = st.selectbox(
                "Selecione a Transportadora:",
                ["J&T Express", "Correios", "Braspress", "Azul Cargo", "Jadlog", "Carvalima"],
                key="box_selecao_transportadora_estavel",
            )

        with col_cod:
            codigo_rastreio = st.text_input(
                "Código de Rastreio / Nº Nota Fiscal / AWB:",
                value="",
                placeholder="Ex: BR123456789X / 4552 / 51177221",
                key="campo_codigo_estavel",
            ).strip()

            st.caption("Aceita leitor USB/Bluetooth em modo teclado ou código digitado.")

        with col_doc:
            doc_cliente = st.text_input(
                "CPF ou CNPJ do Cliente (Se J&T/Braspress/Jadlog):",
                placeholder="Apenas números",
                key="campo_doc_estavel",
            ).strip()

        btn_gerar_mensagem = st.button(
            "⚙️ GERAR INFORMAÇÕES DE RASTREAMENTO",
            type="primary",
            use_container_width=True,
            key="action_processar_rastreio",
            on_click=resetar_texto_rastreio,
        )

        if btn_gerar_mensagem:
            if not codigo_rastreio:
                st.error("⚠️ Por favor, digite o código de rastreio antes de gerar.")
                st.session_state["rastreio_gerado"] = False
            else:
                st.session_state["rastreio_gerado"] = True

    if (st.session_state.get("rastreio_gerado", False) and codigo_rastreio) or rastreio_param:

        if not rastreio_param:
            context = getattr(st, "context", None)
            if context and hasattr(context, "headers"):
                headers = context.headers
            elif isinstance(context, dict):
                headers = context.get("headers", {})
            else:
                headers = {}

            host_atual = headers.get("Host", "")
            if not re.fullmatch(r"[a-zA-Z0-9-]+\.streamlit\.app", host_atual): host_atual = ""
            
            if os.getenv("UNICAM_BASE_URL"):
                base_url = os.environ["UNICAM_BASE_URL"].rstrip("/")
            elif host_atual:
                base_url = f"https://{host_atual}"
            else:
                base_url = st.text_input("Endereço público deste aplicativo (HTTPS)", key="base_url_manual").rstrip("/")
                if not re.fullmatch(r"https://[a-zA-Z0-9-]+\.streamlit\.app", base_url):
                    st.info("Informe o endereço do ambiente atual para gerar o link.")
                    st.stop()

            link_rastreio_personalizado = f"{base_url}/?" + urllib.parse.urlencode({"rastreio": codigo_rastreio, "transp": transportadora_rastreio, "cliente": nome_cliente_rastreio.strip().split()[0][:40] if nome_cliente_rastreio.strip() else ""})

            txt_saudacao = f"Olá, *{nome_cliente_rastreio}*!" if nome_cliente_rastreio else "Olá!"
            
            mensagem_rastreio = (
                f"{txt_saudacao} Segue o código de acompanhamento do seu pedido da *Unicam Modas Jaraguá*.\n\n"
                f"🚚 *Transportadora:* {transportadora_rastreio}\n"
                f"📦 *Código de Rastreio:* `{codigo_rastreio}`\n\n"
                "🔗 *Clique no link abaixo para consultar seu envio:*\n"
                f"{link_rastreio_personalizado}"
            )

            st.markdown("<br>", unsafe_allow_html=True)
            texto_rastreio_editavel = st.text_area(
                "Pré-visualização da Mensagem de Rastreio:",
                value=mensagem_rastreio,
                height=180,
                key="txt_area_rastreio",
            )
            texto_rastreio_codificado = urllib.parse.quote(texto_rastreio_editavel)
            link_whatsapp_rastreio = f"https://api.whatsapp.com/send?text={texto_rastreio_codificado}"

            st.markdown(
                f"""
                <a href="{link_whatsapp_rastreio}" target="_blank" style="text-decoration: none;">
                    <div style="background: linear-gradient(135deg, #25d366 0%, #16a34a 100%); color: white; text-align: center; padding: 16px; border-radius: 12px; font-weight: 700; font-size: 16px; margin-bottom: 8px; font-family: sans-serif;">
                        📲 ENVIAR MENSAGEM DE RASTREIO PARA O WHATSAPP
                    </div>
                </a>
            """,
                unsafe_allow_html=True,
            )

            st_copy_to_clipboard(texto_rastreio_editavel)

            st.markdown("---")

        st.markdown(f"### 🚚 Transportado Por {transportadora_rastreio}")

        from tracking import portal, consultar
        st.code(codigo_rastreio)
        st_copy_to_clipboard(codigo_rastreio)
        doc = st.text_input("CPF/CNPJ para consulta no portal (quando exigido)", key="doc_portal") if rastreio_param else st.session_state.get("campo_doc_estavel", "")
        if st.button("Consultar movimentações", key="consultar_eventos"):
            with st.spinner("Consultando..."):
                eventos, aviso = consultar(transportadora_rastreio, codigo_rastreio)
            if eventos:
                for evento in eventos:
                    st.write(evento)
            else:
                st.info(aviso)
        st.link_button("Consultar no portal da transportadora", portal(transportadora_rastreio, codigo_rastreio, doc))
        st.caption("O código informado não confirma postagem ou entrega. Consulte o portal para verificar.")
