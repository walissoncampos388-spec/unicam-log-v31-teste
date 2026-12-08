import uuid
import time
import streamlit as st
from supabase import create_client

ROLES = {'administrador': {'inicio','cotacao','rastreio','pedido','embalagem','etiqueta','historico'}, 'vendedor': {'inicio','cotacao','rastreio','pedido','historico'}, 'logistica': {'inicio','cotacao','rastreio','pedido','embalagem','etiqueta','historico'}, 'financeiro': {'inicio','historico'}}

def client():
    if '_db' not in st.session_state:
        st.session_state['_db'] = create_client(st.secrets['SUPABASE_URL'], st.secrets['SUPABASE_KEY'])
    return st.session_state['_db']

def clear_session():
    for key in list(st.session_state):
        del st.session_state[key]

def require_login():
    try:
        db = client()
    except Exception:
        st.error('Banco não configurado. Confira os Secrets SUPABASE_URL e SUPABASE_KEY.')
        st.stop()
    if not st.session_state.get('_signed_in'):
        st.title('UNICAM LOG | Acesso interno')
        with st.form('login'):
            email = st.text_input('E-mail')
            password = st.text_input('Senha', type='password')
            submitted = st.form_submit_button('Entrar', type='primary')
        if submitted:
            try:
                result = db.auth.sign_in_with_password({'email':email.strip(), 'password':password})
                if not result.session: raise ValueError()
                st.session_state['_signed_in'] = True
                st.rerun()
            except Exception:
                st.error('Não foi possível entrar. Confira suas credenciais.')
        st.stop()
    try:
        cached = st.session_state.get('_profile_cache')
        if cached and time.monotonic() - cached[0] < 30:
            profile = cached[1]
        else:
            user = db.auth.get_user().user
            profile = db.table('profiles').select('id,nome,cargo').eq('id',str(user.id)).single().execute().data
            st.session_state['_profile_cache'] = (time.monotonic(), profile)
        if profile['cargo'] not in ROLES: raise ValueError()
    except Exception:
        st.error('Sessão ou perfil indisponível. Entre novamente ou consulte o administrador.')
        if st.button('Voltar ao login'):
            clear_session(); st.rerun()
        st.stop()
    with st.sidebar:
        st.write(profile['nome'])
        st.caption(profile['cargo'].capitalize())
        if st.button('Sair do sistema'):
            try: db.auth.sign_out()
            except Exception: pass
            clear_session(); st.rerun()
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
    st.header('Histórico permanente')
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
    st.dataframe(df.drop(columns=['ID','Cotação']),hide_index=True,use_container_width=True)
    st.download_button('Exportar histórico filtrado',df.drop(columns=['ID']).to_csv(index=False).encode('utf-8-sig'),'historico.csv','text/csv')
    if df.empty: return
    labels={r['ID']:f"{r['Data/hora']} | {r['Funcionário']} | {r['Destino']} | {r['Peças']} peças" for _,r in df.iterrows()}
    chosen=st.selectbox('Abrir cotação anterior',list(labels),format_func=labels.get)
    message=df.loc[df['ID']==chosen,'Cotação'].iloc[0]
    message=st.text_area('Cotação completa',value=message,height=260,key='history_message_'+str(chosen))
    st_copy_to_clipboard(message)
    st.link_button('Enviar pelo WhatsApp','https://api.whatsapp.com/send?text='+urllib.parse.quote(message))
