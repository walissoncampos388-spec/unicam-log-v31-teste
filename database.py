import uuid
from lab_config import lab, endpoint
import time
import streamlit as st
from responsive_ui import responsive_table
from supabase import create_client

ROLES = {'administrador': {'inicio','cotacao','rastreio','pedido','embalagem','etiqueta','historico'}, 'vendedor': {'inicio','cotacao','rastreio','pedido','historico'}, 'logistica': {'inicio','cotacao','rastreio','pedido','embalagem','etiqueta','historico'}, 'financeiro': {'inicio','historico'}}

# Test-only browser session: opaque cookie, credentials stay on server.
import secrets
import threading
from pathlib import Path
import streamlit.components.v1 as components

SESSION_SECONDS = 12 * 3600
_cookie = components.declare_component('unicam_session_cookie', path=str(Path(__file__).parent / 'session_cookie'))

@st.cache_resource
def _vault(scope):
    return {}, threading.RLock()


def _lookup(token):
    vault, lock = _vault(endpoint(st.secrets['homologacao'])[0] if lab() else 'legacy')
    with lock:
        now = time.time()
        for k in list(vault):
            if vault[k][0] <= now: vault.pop(k, None)
        return vault.get(token)

def _register(db):
    vault, lock = _vault(endpoint(st.secrets['homologacao'])[0] if lab() else 'legacy')
    token = secrets.token_urlsafe(32)
    with lock:
        if len(vault) >= 1000: raise RuntimeError('Limite de sessões')
        vault[token] = (time.time()+SESSION_SECONDS, db)
    return token

def client():
    token = st.session_state.get('_session_token', '')
    entry = _lookup(token)
    if not entry: raise RuntimeError('Sessão expirada')
    return entry[1]

def clear_session():
    token = st.session_state.get('_session_token', '')
    vault, lock = _vault(endpoint(st.secrets['homologacao'])[0] if lab() else 'legacy')
    with lock: vault.pop(token, None)
    for key in list(st.session_state): del st.session_state[key]
    st.session_state['_cookie_action'] = 'clear'
    st.session_state['_cookie_nonce'] = str(uuid.uuid4())

def require_login():
    action = st.session_state.get('_cookie_action', 'read')
    nonce = st.session_state.setdefault('_cookie_nonce', str(uuid.uuid4()))
    token = st.session_state.get('_session_token', '')
    result = _cookie(action=action, token=token if action=='set' else '', nonce=nonce, key='unicam_cookie', default=None)
    if action in ('set','clear') and result and result.get('nonce') == nonce:
        st.session_state['_cookie_action'] = 'read'
        st.session_state['_cookie_nonce'] = str(uuid.uuid4())
        if action=='set' and result.get('token') != token:
            st.warning('O navegador não aceitou o cookie. O login poderá ser perdido ao atualizar.')
    if not token and action=='read':
        if result is None or result.get('nonce') != nonce:
            st.info('Verificando sessão...'); st.stop()
        candidate = result.get('token','')
        if _lookup(candidate):
            token = candidate
            st.session_state['_session_token'] = token
    if not _lookup(token):
        if token:
            clear_session(); st.rerun()
        st.title('UNICAM LOG | Acesso interno')
        with st.form('login', clear_on_submit=True):
            email = st.text_input('E-mail')
            password = st.text_input('Senha', type='password')
            submitted = st.form_submit_button('Entrar', type='primary')
        if submitted:
            try:
                db = create_client(*endpoint(st.secrets['homologacao'])) if lab() else create_client(st.secrets['SUPABASE_URL'], st.secrets['SUPABASE_KEY'])
                result = db.auth.sign_in_with_password({'email':email.strip(), 'password':password})
                if not result.session: raise ValueError()
                st.session_state['_session_token'] = _register(db)
                st.session_state['_cookie_action'] = 'set'
                st.session_state['_cookie_nonce'] = str(uuid.uuid4())
            except Exception:
                st.error('Não foi possível entrar. Confira suas credenciais e a configuração.')
            else: st.rerun()
        st.stop()
    db = client()
    try:
        user = db.auth.get_user().user
        profile = db.table('profiles').select('id,nome,cargo,ativo').eq('id',str(user.id)).single().execute().data
        if str(profile['id']) != str(user.id) or not profile.get('ativo') or profile['cargo'] not in ROLES: raise ValueError()
    except Exception:
        st.error('Sessão ou perfil indisponível. Entre novamente ou consulte o administrador.')
        if st.button('Voltar ao login'):
            clear_session(); st.rerun()
        st.stop()
    with st.sidebar:
        st.write(profile['nome'])
        st.caption(profile['cargo'].capitalize())
        if st.button('Sair do sistema'):
            clear_session()
            try: db.auth.sign_out()
            except Exception: pass
            st.rerun()
    return profile, ROLES[profile['cargo']]

def quote_save_button(record, profile):
    import hashlib, json
    fingerprint = hashlib.sha256(json.dumps(record, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    operations = st.session_state.setdefault('_quote_operations', {})
    operation = operations.setdefault(fingerprint, {'id': str(uuid.uuid4()), 'saved': False})
    if st.button('Salvar cotação no histórico', key='save_quote_'+fingerprint, disabled=operation['saved']):
        payload = {'usuario_id':profile['id'], 'operacao_id':operation['id'], 'tipo':'cotacao', 'destino':record['Destino'], 'pecas':int(record['Peças']), 'volumes':int(record['Volumes']), 'peso_kg':float(record['Peso kg']), 'dados':{**record, 'Funcionário':profile['nome']}}
        try:
            db = client()
            existing = db.table('historico').select('operacao_id').eq('operacao_id',operation['id']).limit(1).execute().data
            if not existing:
                db.table('historico').insert(payload).execute()
            operation['saved'] = True
            st.rerun()
        except Exception:
            st.error('Não foi possível confirmar a gravação. Tente novamente.')
    if operation['saved']:
        st.success('Cotação registrada no histórico permanente.')
        if st.button('Registrar outra cotação igual', key='new_quote_'+fingerprint):
            operations.pop(fingerprint, None)
            st.rerun()

def history_page(profile):
    import pandas as pd
    import urllib.parse
    from st_copy_to_clipboard import st_copy_to_clipboard
    st.header('Histórico de cotações')
    try:
        rows = client().table('historico').select('operacao_id,usuario_id,criado_em,tipo,destino,pecas,volumes,peso_kg,dados').order('criado_em',desc=True).limit(500).execute().data
    except Exception:
        st.error('Não foi possível consultar o histórico. Confira as permissões.'); return
    st.caption('Até 500 registros recentes, conforme permissões do banco.')
    if not rows: st.info('Nenhum registro disponível.'); return
    names_by_id = {}
    if profile['cargo'] == 'administrador':
        try:
            ids = list({str(r['usuario_id']) for r in rows})
            for start in range(0, len(ids), 50):
                people = client().table('profiles').select('id,nome').in_('id', ids[start:start+50]).execute().data
                names_by_id.update({str(p['id']): p['nome'] for p in people})
        except Exception:
            st.caption('Alguns nomes antigos podem estar indisponíveis pelas permissões do banco.')
    df=pd.DataFrame([{'ID':r['operacao_id'],'Data/hora':r['criado_em'],'Funcionário':(r['dados'] or {}).get('Funcionário') or (profile['nome'] if str(r['usuario_id'])==str(profile['id']) else names_by_id.get(str(r['usuario_id']), 'Usuário '+str(r['usuario_id'])[:8])),'Tipo':r['tipo'],'Destino':r['destino'],'Peças':r['pecas'],'Volumes':r['volumes'],'Peso kg':r['peso_kg'],'Cotação':(r['dados'] or {}).get('Cotação','')} for r in rows])
    df['Data/hora']=pd.to_datetime(df['Data/hora'],utc=True,format='mixed').dt.tz_convert('America/Sao_Paulo')
    a,b=st.columns(2)
    q=a.text_input('Buscar destino')
    names=b.multiselect('Funcionário', sorted(df['Funcionário'].unique()))
    dates=st.date_input('Período',value=(df['Data/hora'].min().date(),df['Data/hora'].max().date()))
    if q: df=df[df['Destino'].fillna('').str.contains(q,case=False,regex=False)]
    if names: df=df[df['Funcionário'].isin(names)]
    if isinstance(dates,(tuple,list)) and len(dates)==2: df=df[(df['Data/hora'].dt.date>=dates[0]) & (df['Data/hora'].dt.date<=dates[1])]
    a,b,c,d=st.columns(4)
    a.metric('Registros',len(df)); b.metric('Funcionários',df['Funcionário'].nunique()); c.metric('Peças',int(df['Peças'].sum())); d.metric('Peso kg',f"{df['Peso kg'].sum():.2f}".replace('.',','))
    df['Data/hora']=df['Data/hora'].dt.strftime('%d/%m/%Y %H:%M:%S')
    mode=st.radio('Visualização',['Lista','Tabela'],horizontal=True,key='history_mode393')
    if mode=='Tabela': responsive_table(df.drop(columns=['ID','Cotação']),hide_index=True,use_container_width=True)
    else:
        page_size=10
        pages=max(1,(len(df)+page_size-1)//page_size)
        page=st.selectbox('Página',range(1,pages+1),key='history_page393') if pages>1 else 1
        for _,r in df.iloc[(page-1)*page_size:page*page_size].iterrows():
            with st.container(border=True):
                st.write(str(r['Destino'])); st.caption(f"{r['Data/hora']} • {r['Funcionário']} • {r['Peças']} peças • {r['Peso kg']} kg")
                with st.container(key='history_actions394_'+str(r['ID'])):
                    a,b=st.columns(2)
                    a.button('✎ Editar texto',key='hist_edit_'+str(r['ID']),on_click=lambda rid=r['ID']: st.session_state.update({'history_selected393':rid,'history_picker393':rid,'history_scroll394':True}),use_container_width=True)
                    if not lab(): b.link_button('Compartilhar','https://wa.me/?text='+urllib.parse.quote(str(r['Cotação']),safe=''),use_container_width=True)
    st.download_button('Exportar histórico filtrado',df.drop(columns=['ID']).to_csv(index=False).encode('utf-8-sig'),'historico.csv','text/csv')
    if df.empty: return
    labels={r['ID']:f"{r['Data/hora']} | {r['Funcionário']} | {r['Destino']} | {r['Peças']} peças" for _,r in df.iterrows()}
    chosen=st.selectbox('Abrir cotação anterior',list(labels),index=list(labels).index(st.session_state['history_selected393']) if st.session_state.get('history_selected393') in labels else 0,format_func=labels.get,key='history_picker393')
    message=df.loc[df['ID']==chosen,'Cotação'].iloc[0]
    st.markdown('<div id="history-editor394"></div>',unsafe_allow_html=True)
    if st.session_state.pop('history_scroll394',False):
        components.html("<script>try { const d=window.parent.document; const e=d.getElementById('history-editor394'); if(e) e.scrollIntoView({block:'center',behavior:'smooth'}); } catch(e) {} </script>",height=0)
    message=st.text_area('Cotação completa',value=message,height=260,key='history_message_'+str(chosen))
    if lab():
        st.caption('Histórico de homologação. Recalcule antes de compartilhar.')
        return
    st_copy_to_clipboard(message)
    st.link_button('Enviar pelo WhatsApp','https://api.whatsapp.com/send?text='+urllib.parse.quote(message))
