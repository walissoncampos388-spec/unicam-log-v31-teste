"""Signed, expiring customer links; no database access or internal navigation."""
import hashlib
import base64
import os
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
import hmac
import re
import time
from urllib.parse import urlencode
from datetime import datetime
from html import escape
import streamlit as st
from correios_rastreio import consultar_lote

BASE = 'https://unicam-log-v394-teste.streamlit.app/'
CODE = re.compile(r'[A-Z]{2}[0-9]{9}BR', re.ASCII)
TTL = 90 * 86400

def secret():
    try:
        value = st.secrets['PUBLIC_TRACKING_KEY']
        return bytes.fromhex(value) if isinstance(value,str) and re.fullmatch(r'[0-9a-fA-F]{64}',value) else None
    except Exception:
        return None

def signature(key, code, expiry):
    return hmac.new(key, f'unicam-track-v1:{code}:{expiry}'.encode(), hashlib.sha256).hexdigest()

def make_link(code, name=""):
    key = secret()
    if not key or not isinstance(code,str) or not CODE.fullmatch(code): return ''
    expiry = str(int(time.time()) + TTL)
    params={'entrega':code,'exp':expiry,'sig':signature(key,code,expiry)}
    if name and str(name).strip():
        nonce=os.urandom(12)
        aad=f'{code}:{expiry}'.encode()
        cipher=AESGCM(key).encrypt(nonce,str(name).strip()[:120].encode(),aad)
        params['n']=base64.urlsafe_b64encode(nonce+cipher).decode().rstrip('=')
    return BASE+'?'+urlencode(params)

def read_name(key,code,expiry,token):
    if not token or len(token)>800: return ''
    try:
        raw=base64.urlsafe_b64decode(token+'='*(-len(token)%4))
        return AESGCM(key).decrypt(raw[:12],raw[12:],f'{code}:{expiry}'.encode()).decode()
    except Exception: return '' 

def valid(key,code,expiry,sig,now):
    if not key or not all(isinstance(x,str) for x in (code,expiry,sig)): return False
    if not CODE.fullmatch(code) or not re.fullmatch(r'[0-9]{10}',expiry) or not re.fullmatch(r'[0-9a-f]{64}',sig): return False
    if not now < int(expiry) <= now+TTL: return False
    return hmac.compare_digest(signature(key,code,expiry),sig)

@st.cache_data(ttl=120,max_entries=1000,show_spinner=False)
def lookup(code):
    return consultar_lote([code]).get(code)

MONTHS = ('janeiro','fevereiro','março','abril','maio','junho','julho','agosto','setembro','outubro','novembro','dezembro')

def date_label(value):
    try:
        d=datetime.fromisoformat(value)
        return f'{d.day} de {MONTHS[d.month-1]} de {d.year}'
    except (ValueError,TypeError): return 'Ainda não informada'

def local(unit):
    addr=(unit or {}).get('endereco') or {}
    return ' – '.join(str(addr[k]) for k in ('cidade','uf') if addr.get(k))

def page_html(code, info, name=""):
    info=info or {}; events=info.get('eventos') or []
    status=info.get('status') or ('Situação em atualização' if events else 'Aguardando movimentações')
    stage={'Aguardando postagem':0,'Postado':1,'Em trânsito':2,'Entregue':3}.get(status,-1)
    greeting=escape('Olá, '+name+'!' if name else 'Olá!')
    carrier=escape('Correios'+(' • '+info['modalidade'] if info.get('modalidade') else ''))
    updated=escape(str(info.get('atualizado') or '')[:16].replace('T',' às '))
    # The SRO prefix alone does not reliably identify the contracted modality.
    steps=[]
    for i,label in enumerate(('Preparando','Postado','Em trânsito','Entregue')):
        cls='done' if i<stage or stage==3 else 'current' if i==stage else ''
        steps.append(f'<div class="ut-step {cls}"><span>{"✓" if cls=="done" else i+1}</span><small>{label}</small></div>')
    history=[]
    for event in events:
        stamp=event.get('dtHrCriado','')
        try: stamp=datetime.fromisoformat(stamp).strftime('%d/%m/%Y às %H:%M')
        except (ValueError,TypeError): stamp=''
        origin=local(event.get('unidade')); dest=local(event.get('unidadeDestino'))
        route='De '+origin+' para '+dest if origin and dest else origin or dest
        history.append(f'<div class="ut-event"><div class="ut-dot">●</div><div><strong>{escape(str(event.get("descricao") or "Movimentação registrada"))}</strong><p>{escape(stamp)}</p><p>{escape(route)}</p></div></div>')
    forecast='Entrega concluída' if stage==3 else date_label(info.get('previsao'))
    return f'''<div class="ut-page"><div class="ut-head"><h1>UNICAM LOG</h1><p>Central de acompanhamento de entregas</p><div>AQUI SOMOS VOCÊ!</div></div><h2>{greeting}</h2><p>Acompanhe a entrega do seu pedido.</p><hr><div class="ut-summary"><div><small>Transportadora</small><strong>{carrier}</strong></div><span class="ut-status">{escape(status)}</span></div><small>Código de rastreamento</small><strong class="ut-code">{escape(code)}</strong><small>Previsão de entrega</small><h2>{escape(forecast)}</h2><div class="ut-progress">{''.join(steps)}</div><hr><h2>Histórico da entrega</h2>{''.join(history) or '<p>Nenhuma movimentação confirmada até o momento.</p>'}<footer>{"Última consulta: "+updated+" • " if updated else ""}Fonte: API oficial dos Correios • UNICAM MODAS JARAGUÁ</footer></div>'''

CSS = """<style>
.ut-page{max-width:760px;margin:auto;color:#111827;background:#fff;padding:clamp(12px,3vw,26px);border-radius:14px;font-family:Arial,sans-serif;overflow-wrap:anywhere}.ut-page .ut-head{background:#12234b;color:white;text-align:center;padding:25px 12px;border-radius:16px;margin-bottom:25px}.ut-page .ut-head h1{color:white;font-size:clamp(26px,5vw,40px);margin:0}.ut-page .ut-head p{color:#c4d2eb;margin:12px 0;font-size:clamp(15px,3vw,23px)}.ut-page h2{font-size:clamp(21px,4vw,30px);margin:12px 0;color:#111827}.ut-page p{margin:8px 0 14px;font-size:16px}.ut-page hr{border:0;border-top:1px solid #ddd;margin:25px 0}.ut-page small{display:block;color:#59616e;font-size:15px;margin:12px 0 6px}.ut-page strong{display:block;font-size:20px}.ut-summary{display:flex;align-items:flex-start;justify-content:space-between;gap:8px}.ut-status{background:#fce5d9;color:#923b16;border-radius:20px;padding:6px 10px;font-size:13px;text-align:center}.ut-code{margin-bottom:16px}.ut-progress{display:flex;margin:26px 0 12px}.ut-step{flex:1;position:relative;text-align:center;min-width:0}.ut-step:after{content:'';position:absolute;top:17px;left:50%;width:100%;height:4px;background:#d4d9e4;z-index:0}.ut-step:last-child:after{display:none}.ut-step.done:after{background:#2455d6}.ut-step span{position:relative;z-index:1;display:inline-flex;align-items:center;justify-content:center;width:36px;height:36px;border-radius:50%;background:#d4d9e4;color:#53627a;font-weight:bold}.ut-step.done span,.ut-step.current span{background:#2455d6;color:white}.ut-step small{font-size:clamp(10px,2.7vw,15px);color:#111827}.ut-event{display:flex;gap:12px;border-bottom:1px solid #e5e7eb;padding:16px 0}.ut-dot{color:#2455d6}.ut-event p{color:#59616e;margin:8px 0}.ut-page footer{font-size:12px;color:#59616e;margin-top:25px;text-align:center}
</style>"""

def render():
    q=st.query_params
    if any(len(q.get_all(k))!=1 for k in ('entrega','exp','sig')) or not valid(secret(),q.get('entrega'),q.get('exp'),q.get('sig'),int(time.time())):
        st.warning('Link inválido ou expirado. Solicite um novo link à equipe Unicam.')
        return
    code=q['entrega']
    try:
        with st.spinner('Consultando os Correios...'):
            info=lookup(code)
    except Exception:
        st.warning('Consulta temporariamente indisponível. Tente novamente mais tarde.')
        return
    name=read_name(secret(),code,q["exp"],q.get("n",""))
    st.markdown(CSS+page_html(code,info,name),unsafe_allow_html=True)
