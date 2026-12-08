import uuid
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
        user = db.auth.get_user().user
        profile = db.table('profiles').select('id,nome,cargo').eq('id',str(user.id)).single().execute().data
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

def save_quote(record, profile):
    payload = {'usuario_id':profile['id'], 'operacao_id':str(uuid.uuid4()), 'tipo':'cotacao', 'destino':record['Destino'], 'pecas':int(record['Peças']), 'volumes':int(record['Volumes']), 'peso_kg':float(record['Peso kg']), 'dados':record}
    try:
        client().table('historico').insert(payload).execute()
        st.success('Cotação registrada no histórico permanente.')
    except Exception:
        st.error('Cotação não salva no banco. Confira a configuração e as permissões.')

def history_page():
    import pandas as pd
    st.header('Histórico permanente')
    try:
        rows = client().table('historico').select('criado_em,tipo,destino,pecas,volumes,peso_kg,dados').order('criado_em',desc=True).limit(500).execute().data
    except Exception:
        st.error('Não foi possível consultar o histórico. Confira as permissões.'); return
    st.caption('Até 500 registros recentes, conforme permissões do banco.')
    if not rows: st.info('Nenhum registro disponível.'); return
    df=pd.DataFrame([{'Data/hora':r['criado_em'],'Tipo':r['tipo'],'Destino':r['destino'],'Peças':r['pecas'],'Volumes':r['volumes'],'Peso kg':r['peso_kg'],'Cotação':(r['dados'] or {}).get('Cotação','')} for r in rows])
    q=st.text_input('Buscar destino')
    if q: df=df[df['Destino'].fillna('').str.contains(q,case=False,regex=False)]
    st.metric('Registros exibidos',len(df)); st.dataframe(df,hide_index=True,use_container_width=True)
    st.download_button('Exportar histórico',df.to_csv(index=False).encode('utf-8-sig'),'historico.csv','text/csv')
