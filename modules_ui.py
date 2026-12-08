import streamlit as st
import pandas as pd
import hashlib
import re
from pypdf import PdfReader
from io import BytesIO
from html import escape
from logistics import parse_pdf, WEIGHTS, split_rows, label_pdf

def tools_page(page):
    if page=='pedido':
        st.header('Importar e unificar pedidos')
        files=st.file_uploader('Selecione um ou mais pedidos PDF',type=['pdf'],accept_multiple_files=True)
        if not files: return
        rows=[]; seen=set(); orders=set(); docs=set(); ceps=set(); uncertain=False; totals_ok=True
        for f in files:
            data=f.getvalue(); digest=hashlib.sha256(data).hexdigest()
            if digest in seen:
                st.warning(f'Arquivo duplicado ignorado: {f.name}'); continue
            seen.add(digest)
            try:
                items,total,cep=parse_pdf(data)
                raw='\n'.join(page.extract_text(extraction_mode='layout') or '' for page in PdfReader(BytesIO(data)).pages)
            except Exception:
                st.error(f'Não foi possível ler {f.name}.'); return
            order=re.search(r'Código do pedido:\s*(\d+)',raw,re.I)
            oid=order.group(1) if order else digest
            if oid in orders:
                st.warning(f'Pedido repetido: {f.name}. Confira qual versão deseja manter e remova a outra.'); return
            orders.add(oid)
            client=re.search(r'Identificação do cliente(.*?)(?:Relação de Produtos|$)',raw,re.I|re.S)
            doc=re.search(r'CPF/CNPJ:\s*([\d.\-/]+)',client.group(1),re.I) if client else None
            if doc: docs.add(re.sub(r'\D','',doc.group(1)))
            else: uncertain=True
            if cep: ceps.add(re.sub(r'\D','',cep))
            else: uncertain=True
            if not items: st.error(f'Nenhum produto reconhecido em {f.name}.'); return
            ok=total is not None and abs(sum(x['Total PDF'] for x in items)-total)<=.01
            totals_ok=totals_ok and ok
            if not ok: st.warning(f'Total não conferido: {f.name}.')
            for item in items: rows.append(dict(item,Pedido=order.group(1) if order else f.name))
        if len(docs)>1 or len(ceps)>1:
            st.error('Clientes ou CEPs diferentes. Separe os pedidos antes de unificar.'); return
        if len(orders)>1 and uncertain and not st.checkbox('Confirmei manualmente que todos os pedidos são do mesmo cliente e destino'): return
        if not totals_ok and not st.checkbox('Conferi manualmente os produtos e valores dos PDFs'): return
        cep=next(iter(ceps),''); df=pd.DataFrame(rows); actual=df['Total PDF'].sum()
        a,b,c=st.columns(3); a.metric('Pedidos',len(orders)); b.metric('Unidades',int(df['Quantidade'].sum())); c.metric('Valor dos itens',f'R$ {actual:,.2f}')
        df['Enviar']=df['Quantidade']; edit=st.data_editor(df,disabled=list(df.columns[:-1]),column_config={'Enviar':st.column_config.NumberColumn(min_value=0,step=1,required=True)},hide_index=True,use_container_width=True)
        if edit['Enviar'].isna().any() or (edit['Enviar']<0).any() or (edit['Enviar']>edit['Quantidade']).any() or (edit['Enviar']%1!=0).any(): st.error('Quantidade a enviar deve ser inteira e não exceder o pedido.'); return
        edit['Guardar']=edit['Quantidade']-edit['Enviar']; edit['Valor envio']=edit['Enviar']*edit['Unitário']; grouped=edit.groupby('Categoria')['Enviar'].sum().astype(int).to_dict(); a,b,c=st.columns(3); a.metric('Enviar',int(edit['Enviar'].sum())); b.metric('Guardar',int(edit['Guardar'].sum())); c.metric('Valor envio',f"R$ {edit['Valor envio'].sum():,.2f}"); st.dataframe(edit[['Produto','Enviar','Guardar','Valor envio']],hide_index=True,use_container_width=True)
        st.download_button('Baixar separação CSV',edit.to_csv(index=False).encode('utf-8-sig'),'separacao.csv','text/csv'); n=st.number_input('Volumes',1,100,1,key='pdf_vol'); show_volumes(grouped,n)
        mapping={'Calças':'calc_un','Bermudas':'berm_un','Shorts':'shor_un','Camisas':'cam_un','Saias':'saia_un','Croppeds':'crop_un','Camisetas':'gola_un','Polos':'polo_un','Vestidos':'vest_un','Conjuntos':'conj_un','Bonés':'bone_un','Sacolas':'sacola_un','Regatas':'regata_un','Bodys':'body_un','Outros':'outros_un'}
        if st.button('Usar seleção na cotação',type='primary'):
            for cat,key in mapping.items(): st.session_state[key]=grouped.get(cat,0)
            st.session_state['tsh_un']=0; st.session_state['nf_manual_txt']=f"{edit['Valor envio'].sum():.2f}"; st.session_state['cep_input_fiel']=cep; st.session_state['tela_ativa']='cotacao'; st.session_state['frete_calculado_ok']=False; st.rerun()
    elif page=='embalagem':
        st.header('Peso, medidas e divisão de volumes'); cols=st.columns(3); quantities={k:cols[i%3].number_input(k,0,100000,0,key='emb_'+k) for i,k in enumerate(WEIGHTS)}; n=st.number_input('Volumes',1,100,1); show_volumes(quantities,n)
    elif page=='etiqueta':
        st.header('Etiquetas 10 × 15 cm'); name=st.text_input('Destinatário'); address=st.text_area('Endereço completo e CEP'); doc=st.text_input('CPF/CNPJ'); phone=st.text_input('Telefone'); carrier=st.text_input('Transportadora'); nf=st.text_input('Número da NF'); n=st.number_input('Volumes',1,100,1)
        if name and address:
            try: st.download_button('Baixar etiquetas PDF',label_pdf(name,address,doc,phone,carrier,nf,n),'etiquetas.pdf','application/pdf',type='primary')
            except ValueError as e: st.warning(str(e))
    elif page=='historico':
        st.header('Histórico desta sessão'); st.caption('Não é armazenamento permanente; exporte antes de fechar a sessão.'); records=st.session_state.get('historico',[])
        if records: st.dataframe(pd.DataFrame(records),use_container_width=True); st.download_button('Exportar histórico',pd.DataFrame(records).to_csv(index=False).encode('utf-8-sig'),'historico.csv')
        else: st.info('Nenhuma cotação registrada nesta sessão.')

def show_volumes(grouped,n):
    parts=split_rows(grouped,n); rows=[]; lines=[]
    for i,p in enumerate(parts,1):
        count=sum(p.values()); weight=sum(WEIGHTS[k]*q for k,q in p.items())+(.4 if count else 0); dims='40 × 30 × 20' if count<=15 else '50 × 40 × 30' if count<=30 else '60 × 45 × 35' if count<=60 else '80 × 50 × 40' if count<=120 else '100 × 60 × 50'; rows.append({'Volume':i,'Unidades':count,'Peso estimado kg':round(weight,2),'Medidas estimadas cm':dims}); lines.append(f'VOLUME {i}\n'+'\n'.join(f'{q} {k}' for k,q in p.items() if q)+f'\nPeso estimado: {weight:.2f} kg\nMedidas estimadas: {dims} cm')
    st.dataframe(pd.DataFrame(rows),hide_index=True,use_container_width=True)
    if any(r['Unidades'] for r in rows):
        boxes=''
        for r in rows[:12]:
            if not r['Unidades']: continue
            l,w,h=map(int,r['Medidas estimadas cm'].split(' × ')); vertical=l if l>=80 else h
            boxes+=f'<div style="text-align:center;flex-shrink:0"><small>Vol. {r["Volume"]} · {l}×{w}×{h}</small><div style="margin:auto;background:#d97706;border-radius:5px;width:{w}px;height:{vertical}px"></div></div>'
        st.html('<div style="display:flex;align-items:flex-end;gap:16px;overflow-x:auto;padding:16px;border:1px solid #cbd5e1;border-radius:12px"><div style="text-align:center;flex-shrink:0"><small>Pessoa 1,75 m</small><svg width="55" height="175" viewBox="0 0 55 175"><circle cx="27" cy="15" r="13" fill="#d6a575"/><rect x="12" y="31" width="30" height="63" rx="8" fill="#1e3a8a"/><path d="M19 92 V170 M35 92 V170" stroke="#0f172a" stroke-width="12"/><path d="M10 40 L4 90 M44 40 L51 90" stroke="#d6a575" stroke-width="7"/></svg></div>'+boxes+'</div>')
        if len(rows)>12: st.caption('Visualização limitada aos primeiros 12 volumes.')
    st.caption('Estimativas por categoria e quantidade, não substituem pesagem e medição reais.'); st.text_area('Resumo para WhatsApp',value='\n\n'.join(lines),height=220)
