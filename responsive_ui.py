import streamlit as st
from html import escape

def responsive_table(df, **kwargs):
    with st.container(key='desktop_table_'+str(st.session_state.get('_table_seq',0))):
        st.dataframe(df, **kwargs)
    st.session_state['_table_seq']=st.session_state.get('_table_seq',0)+1
    cards=[]
    for _, row in df.iterrows():
        cards.append('<article>'+''.join('<div><small>'+escape(str(k))+'</small><strong>'+escape(str(v))+'</strong></div>' for k,v in row.items())+'</article>')
    st.markdown('<div class="ulog-mobile-table">'+''.join(cards)+'</div>',unsafe_allow_html=True)
