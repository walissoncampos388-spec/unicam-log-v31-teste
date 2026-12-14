import streamlit as st
import drafts
from responsive_ui import responsive_table
import pandas as pd
import hashlib
import re
from pypdf import PdfReader
from io import BytesIO
from html import escape
from urllib.parse import quote
from st_copy_to_clipboard import st_copy_to_clipboard
from logistics import parse_pdf, WEIGHTS, split_rows, label_pdf, brl, separation_pdf, label_source, xml_source

from label_design import label_pdf

def tools_page(page):
    if page=='pedido':
        st.header('Importar e unificar pedidos')
        draft = drafts.current()
        snapshot = draft.data.get('pdf') if draft else None
        files=st.file_uploader('Arraste ou selecione um ou mais pedidos PDF',type=['pdf'],accept_multiple_files=True, key="upload_"+draft.key if draft else None)
        if not files and not snapshot: return
        rows=[]; seen=set(); orders=set(); docs=set(); ceps=set(); uncertain=False; totals_ok=True; destinations=[]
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
            block=client.group(1) if client else ''
            def field(pattern):
                match=re.search(pattern,block,re.I); return match.group(1).strip() if match else ''
            destinations.append({'name':field(r'Nome:\s*(.*?)(?:\s{2,}|$)'), 'address':field(r'Endereço:\s*(.*?)(?:\s{2,}|$)')+' | '+field(r'Bairro:[ \t]*([^\n]+)')+' | '+field(r'CIDADE/UF:\s*([^\n]+)')+' | CEP '+cep, 'doc':doc.group(1) if doc else '', 'phone':field(r'Telefone:\s*([\d()+ -]+)'), 'cep':cep,'order':oid})
            city_uf=field(r'CIDADE/UF:[ \t]*([^\n]+)')
            city,sep,uf=city_uf.rpartition(' - ')
            vendor=re.search(r'Vendedor:[ \t]*([^\n]+)',raw,re.I)
            destinations[-1].update(street=field(r'Endereço:[ \t]*(.*?)(?:[ \t]{2,}|$)'), neighborhood=field(r'Bairro:[ \t]*([^\n]+)'), city=city if sep else city_uf, uf=uf if sep else '', vendor=vendor.group(1).strip() if vendor else '')
            if doc: docs.add(re.sub(r'\D','',doc.group(1)))
            else: uncertain=True
            if cep: ceps.add(re.sub(r'\D','',cep))
            else: uncertain=True
            if not items: st.error(f'Nenhum produto reconhecido em {f.name}.'); return
            ok=total is not None and abs(sum(x['Total PDF'] for x in items)-total)<=.01
            totals_ok=totals_ok and ok
            if not ok: st.warning(f'Total não conferido: {f.name}.')
            for item in items: rows.append(dict(item,Pedido=order.group(1) if order else f.name))
        # A seleção é posicional. Reutilize a ordem original ao reenviar o mesmo lote.
        if files and snapshot and snapshot["seen"] == sorted(seen):
            files = []
        if files and draft:
            if draft.data.get("result"):
                draft.data["result"]["expires"] = 0
            if snapshot:
                for k in list(st.session_state):
                    if drafts.order_key(k):
                        del st.session_state[k]
                draft.data['fields'] = {k:v for k,v in draft.data['fields'].items() if k in drafts.QUOTE}
                draft.data.pop('send', None)
            draft.data['pdf'] = dict(rows=rows, seen=sorted(seen), destinations=destinations,
                                     uncertain=uncertain, totals_ok=totals_ok, docs=sorted(docs),
                                     ceps=sorted(ceps), orders=sorted(orders))
        elif not files:
            st.caption('Pedido recuperado dos dados extraídos. Os PDFs originais não foram armazenados.')
            rows, seen, destinations, uncertain, totals_ok, docs, ceps, orders = (
                snapshot[k] for k in ('rows','seen','destinations','uncertain','totals_ok','docs','ceps','orders'))
        if len(docs)>1 or len(ceps)>1:
            st.warning('Clientes ou CEPs diferentes. Confira autorização e destino antes de unificar.')
            if not st.checkbox('Confirmo que estes pedidos podem seguir juntos',key='confirma_destino' if draft else None): return
        if len(orders)>1 and uncertain and not st.checkbox('Confirmei manualmente que todos os pedidos são do mesmo cliente e destino',key='confirma_cliente' if draft else None): return
        if not totals_ok and not st.checkbox('Conferi manualmente os produtos e valores dos PDFs',key='confirma_total' if draft else None): return
        dest=destinations[st.selectbox('Destinatário principal',range(len(destinations)),key='destino_pdf' if draft else None,format_func=lambda i: destinations[i]['name']+' | '+destinations[i]['cep']+' | '+str(destinations[i]['order']))]; cep=dest['cep']; df=pd.DataFrame(rows); actual=df['Total PDF'].sum()
        a,b,c=st.columns(3); a.metric('Pedidos',len(orders)); b.metric('Unidades',int(df['Quantidade'].sum())); c.metric('Valor dos itens',brl(actual))
        df['Enviar']=draft.data.get('send', df['Quantidade']) if draft else df['Quantidade']
        mode=st.radio('Modo de edição',['Lista','Tabela'],horizontal=True,key='split_mode393')
        if mode=='Tabela':
            edit=st.data_editor(df,disabled=list(df.columns[:-1]),column_config={'Enviar':st.column_config.NumberColumn(min_value=0,step=1,required=True)},hide_index=True,use_container_width=True)
        else:
            edit=df.copy(); batch=hashlib.sha256('|'.join(sorted(seen)).encode()).hexdigest()[:16]
            for i,r in df.iterrows():
                with st.container(border=True):
                    st.write(str(r['Produto'])); st.caption(f"{r['Fornecedor']} • {int(r['Quantidade'])} peças")
                    nsend=st.number_input('Enviar',min_value=0,max_value=int(r['Quantidade']),value=int(r['Enviar']),step=1,key=f'split_{batch}_{i}')
                    edit.loc[i,'Enviar']=nsend; st.caption(f"Guardar: {int(r['Quantidade'])-nsend} peças")
        if edit['Enviar'].isna().any() or (edit['Enviar']<0).any() or (edit['Enviar']>edit['Quantidade']).any() or (edit['Enviar']%1!=0).any(): st.error('Quantidade a enviar deve ser inteira e não exceder o pedido.'); return
        if draft:
            quantities = edit['Enviar'].astype(int).tolist()
            if draft.data.get("result") and quantities != draft.data.get("send"):
                draft.data["result"]["expires"] = 0
            draft.data['send'] = quantities
            if mode == "Tabela":
                # Não restaurar valores antigos dos controles da lista.
                for k in list(draft.data["fields"]):
                    if k.startswith("split_"):
                        draft.data["fields"].pop(k)
                        st.session_state.pop(k, None)
        edit['Guardar']=edit['Quantidade']-edit['Enviar']; edit['Valor envio']=edit['Enviar']*edit['Unitário']; grouped=edit.groupby('Categoria')['Enviar'].sum().astype(int).to_dict(); a,b,c=st.columns(3); a.metric('Enviar',int(edit['Enviar'].sum())); b.metric('Guardar',int(edit['Guardar'].sum())); c.metric('Valor envio',brl(edit['Valor envio'].sum())); responsive_table(edit[['Produto','Enviar','Guardar','Valor envio']],hide_index=True,use_container_width=True)
        st.metric('Valor guardado',brl((edit['Guardar']*edit['Unitário']).sum())); st.download_button('Baixar separação PDF',separation_pdf(edit),'separacao.pdf','application/pdf'); st.download_button('Baixar separação CSV',edit.to_csv(index=False).encode('utf-8-sig'),'separacao.csv','text/csv'); n=st.number_input('Volumes',1,100,1,key='pdf_vol'); show_volumes(grouped,n)
        if draft:
            draft.data['order_weight'] = sum(WEIGHTS[k]*q for k,q in grouped.items()) + .4*min(n,sum(grouped.values()))
        nf_request(dest,grouped,n,float(edit['Valor envio'].sum()),hashlib.sha256('|'.join(sorted(seen)).encode()).hexdigest()[:12])
        mapping={'Calças':'calc_un','Bermudas':'berm_un','Shorts':'shor_un','Camisas':'cam_un','Saias':'saia_un','Croppeds':'crop_un','Camisetas':'gola_un','T-shirts':'tsh_un','Polos':'polo_un','Vestidos':'vest_un','Conjuntos':'conj_un','Bonés':'bone_un','Sacolas':'sacola_un','Regatas':'regata_un','Bodys':'body_un','Outros':'outros_un','Blusas':'outros_un'}
        if draft:
            draft.collect(st.session_state, 'pedido')
        if st.button('Usar seleção nas etiquetas'):
            st.session_state['label_mode394']='Pedido já importado'; st.session_state['label_dest']=dest; st.session_state['label_n']=n; st.session_state['tela_ativa']='etiqueta'; st.rerun()
        if st.button('Usar seleção na cotação',type='primary'):
            for key in set(mapping.values()): st.session_state[key]=sum(grouped.get(cat,0) for cat,k in mapping.items() if k==key)
            st.session_state['nf_manual_txt']=f"{edit['Valor envio'].sum():.2f}"; st.session_state['cep_input_fiel']=cep; st.session_state['tela_ativa']='cotacao'; st.session_state['frete_calculado_ok']=False
            if draft:
                draft.collect(st.session_state, 'cotacao')
            st.rerun()
    elif page=='embalagem':
        st.header('Peso, medidas e divisão de volumes'); cols=st.columns(3); quantities={k:cols[i%3].number_input(k,0,100000,0,key='emb_'+k) for i,k in enumerate(WEIGHTS)}; n=st.number_input('Volumes',1,100,1); show_volumes(quantities,n)
    elif page=='etiqueta':
        st.header('Etiquetas 10 × 15 cm')
        choices=['PDF do pedido','PDF da NF (DANFE)','XML da NF-e','Manual']
        if 'label_mode394' not in st.session_state: st.session_state['label_mode394']='Manual'
        with st.container(key='label_sources394'):
            for start in (0,2):
                for col,choice in zip(st.columns(2),choices[start:start+2]):
                    col.button(choice,key='label_source394_'+choice,use_container_width=True,type='primary' if st.session_state['label_mode394']==choice else 'secondary',on_click=lambda v=choice: st.session_state.update({'label_mode394':v}))
        mode=st.session_state['label_mode394']
        d={}; default_n=1; source=mode
        if mode=='Pedido já importado':
            d=st.session_state.get('label_dest',{}); default_n=st.session_state.get('label_n',1); source+=str(d.get('order',''))
            if not d: st.info('Nenhum pedido selecionado nesta sessão. Importe um PDF ou preencha manualmente.')
        elif mode.startswith('PDF') or mode.startswith('XML'):
            f=st.file_uploader('Selecione o PDF',type=['xml'] if mode.startswith('XML') else ['pdf'],key='label_upload_'+mode)
            if f:
                data=f.getvalue(); source+=hashlib.sha256(data).hexdigest()
                try: d=xml_source(data) if mode.startswith('XML') else label_source(data,'pedido' if mode=='PDF do pedido' else 'danfe')
                except Exception as e: st.warning('Não foi possível extrair os dados com segurança. Preencha manualmente.')
                if not d.get('name') or not d.get('address'): st.warning('Extração incompleta. Confira e complete os campos abaixo.')
            else: st.info('Selecione um documento ou preencha os campos manualmente.')
        default_n=min(100,int(d.get('volumes',default_n)))
        key='label_'+hashlib.sha256(source.encode()).hexdigest()[:16]
        st.caption('Confira todos os campos. A quantidade de volumes deve corresponder ao envio real.')
        city=st.text_input('Cidade / UF (destaque na etiqueta)',value=' - '.join(filter(None,[d.get('city',''),d.get('uf','')])),key=key+'city_v2')
        name=st.text_input('Destinatário',value=d.get('name',''),key=key+'name')
        address=st.text_area('Endereço completo e CEP',value=d.get('address',''),key=key+'address')
        doc=st.text_input('CPF/CNPJ',value=d.get('doc',''),key=key+'doc')
        phone=st.text_input('Telefone',value=d.get('phone',''),key=key+'phone')
        carrier=st.text_input('Transportadora',value=d.get('carrier',''),key=key+'carrier')
        carrier2=st.text_input('Segunda transportadora (opcional)',key=key+'carrier2')
        carrier=';'.join(filter(None,[carrier,carrier2]))
        nf=st.text_input('Número da NF (opcional)',value=d.get('nf',''),key=key+'nf')
        n=st.number_input('Volumes',1,100,default_n,key=key+'n')
        if name and address and st.checkbox('Conferi os dados do destinatário e os volumes',key=key+'confirm'):
            try: st.download_button('Baixar etiquetas PDF',label_pdf(name,address,doc,phone,carrier,nf,n,city),'etiquetas.pdf','application/pdf',type='primary')
            except ValueError as e: st.warning(str(e))
    elif page=='historico':
        st.header('Histórico desta sessão'); st.caption('Não é armazenamento permanente; exporte antes de fechar a sessão.'); records=st.session_state.get('historico',[])
        if records:
            df=pd.DataFrame(records).drop_duplicates(); st.metric('Cotações distintas',len(df)); responsive_table(df,hide_index=True,use_container_width=True); st.download_button('Exportar histórico',df.to_csv(index=False).encode('utf-8-sig'),'historico.csv')
        else: st.info('Nenhuma cotação registrada nesta sessão.')

def show_volumes(grouped,n):
    parts=split_rows(grouped,n); rows=[]; lines=[]
    for i,p in enumerate(parts,1):
        count=sum(p.values()); weight=sum(WEIGHTS[k]*q for k,q in p.items())+(.4 if count else 0); dims='40 × 30 × 20' if count<=15 else '50 × 40 × 30' if count<=30 else '60 × 45 × 35' if count<=60 else '80 × 50 × 40' if count<=120 else '100 × 60 × 50'; rows.append({'Volume':i,'Unidades':count,'Peso estimado kg':round(weight,2),'Medidas estimadas cm':dims}); lines.append(f'VOLUME {i}\n'+'\n'.join(f'{q} {k}' for k,q in p.items() if q)+f'\nPeso estimado: {weight:.2f} kg\nMedidas estimadas: {dims} cm')
    responsive_table(pd.DataFrame(rows),hide_index=True,use_container_width=True)
    if any(r['Unidades'] for r in rows):
        st.html(scale_html([tuple(map(int,r['Medidas estimadas cm'].split(' × '))) for r in rows if r['Unidades']]))
        if len(rows)>12: st.caption('Visualização limitada aos primeiros 12 volumes.')
    st.caption('Estimativas por categoria e quantidade, não substituem pesagem e medição reais.'); st.text_area('Resumo para WhatsApp',value='\n\n'.join(lines),height=220); st_copy_to_clipboard('\n\n'.join(lines)); st.link_button('Enviar resumo pelo WhatsApp','https://wa.me/?text='+quote('\n\n'.join(lines))); a,b=st.columns(2); a.metric('Peso total estimado',f"{sum(r['Peso estimado kg'] for r in rows):.2f}".replace('.',',')+' kg'); b.metric('Cubagem estimada',f"{sum(__import__('math').prod(map(int,r['Medidas estimadas cm'].split(' × '))) for r in rows if r['Unidades'])/1e6:.3f}".replace('.',',')+' m³')


def scale_html(dims):
    parts=['<div style="display:flex;align-items:flex-end;gap:18px;overflow-x:auto;padding:18px;border:1px solid #cbd5e1;border-radius:12px">','<div style="flex:none;text-align:center"><small>Pessoa 1,75 m</small><div style="height:175px;width:52px;position:relative;margin:auto"><div style="position:absolute;top:0;left:14px;width:24px;height:24px;border-radius:50%;background:#e6b780"></div><div style="position:absolute;top:28px;left:10px;width:32px;height:60px;background:#1e3a8a;border-radius:5px"></div><div style="position:absolute;top:88px;left:12px;width:12px;height:87px;background:#10234b"></div><div style="position:absolute;top:88px;left:28px;width:12px;height:87px;background:#10234b"></div></div></div>']
    for i,(l,w,h) in enumerate(dims[:12],1):
        parts.append(f'<div style="flex:none;text-align:center"><small>Vol. {i} · {l}×{w}×{h} cm</small><div style="width:{l}px;height:{h}px;background:#d97706;border-radius:5px;margin:auto"></div></div>')
    return ''.join(parts)+'</div>'


def nf_request(dest,grouped,n,total,source_key):
    st.subheader('Solicitação de NF — WhatsApp')
    if not sum(grouped.values()):
        st.info('Selecione mercadorias para envio.'); return
    st.caption('Confira os dados extraídos. Informe o número do endereço e o peso real antes de solicitar a NF. O valor sugerido corresponde às mercadorias selecionadas.')
    key='nf_req_'+source_key+'_'+str(dest['order'])+'_'
    a,b=st.columns(2)
    vendor=a.text_input('Vendedor',dest.get('vendor',''),key=key+'vendor')
    name=b.text_input('Nome do cliente',dest.get('name',''),key=key+'name')
    street=a.text_input('Endereço (rua, quadra e lote)',dest.get('street',''),key=key+'street')
    number=b.text_input('Número (confira se já consta no endereço)',key=key+'number')
    neighborhood=a.text_input('Bairro',dest.get('neighborhood',''),key=key+'bairro')
    city=b.text_input('Cidade',dest.get('city',''),key=key+'city_v2')
    uf=a.text_input('Estado',dest.get('uf',''),key=key+'uf')
    cep=b.text_input('CEP',dest.get('cep',''),key=key+'cep')
    doc=a.text_input('CPF/CNPJ',dest.get('doc',''),key=key+'doc')
    phone=b.text_input('Contato',dest.get('phone',''),key=key+'phone')
    override=st.checkbox('Informar valor real da NF',key=key+'override')
    value=st.number_input('Valor real da NF (R$)',min_value=0.0,value=round(total,2),step=0.01,key=key+'value') if override else total
    st.caption('Valor sugerido: '+brl(total))
    payer=st.selectbox('Responsável pelo frete',['Remetente','Destinatário','Terceiros'],key=key+'payer')
    estimate=sum(WEIGHTS[k]*q for k,q in grouped.items())+.4*min(n,sum(grouped.values()))
    real=st.checkbox('Informar peso real total',key=key+'real')
    weight=st.number_input('Peso real total (kg)',min_value=0.01,value=round(estimate,2),step=0.1,key=key+'weight') if real else estimate
    xml=st.checkbox('Enviar XML',value=True,key=key+'xml')
    delta=st.checkbox('Emitir pela Delta',value=True,key=key+'delta')
    names={'Polos':'Camiseta Gola Polo','Camisetas':'Camiseta Gola O / Camiseta','T-shirts':'T-shirt','Calças':'Calça','Bermudas':'Bermuda','Shorts':'Short','Camisas':'Camisa','Regatas':'Regata','Vestidos':'Vestido','Conjuntos':'Conjunto','Croppeds':'Cropped','Saias':'Saia','Bodys':'Body','Bonés':'Boné','Sacolas':'Sacola','Outros':'Outros'}
    lines=[f'VENDEDOR: {vendor.upper()}','🟦'*11,'',f'-Nome: {name}',f'-Endereço(rua, quadra e lote): {street}',f'-Número: {number}',f'-Bairro: {neighborhood}',f'-Cidade: {city}',f'-Estado: {uf}',f'-CEP: {cep}','',f'-CPF/CNPJ: {doc}',f'-Contato: {phone}','','⚠️ PEDIDO ⚠️']
    lines += [f'{q} {names.get(k,k)}' for k,q in grouped.items() if q]
    lines += ['',f'Valor da NF: {brl(value)}','',f'{n} '+('volume' if n==1 else 'volumes'),f'• {payer}','• Preencher o campo peso',f'• {weight:.2f}'.replace('.',',')+' kg'+('' if real else ' (estimado; conferir)')]
    if xml: lines.append('• Enviar XML')
    if delta: lines.append('• EMITIR PELA DELTA')
    lines.append('🟦'*11)
    message='\n'.join(lines)
    st.code(message,language=None)
    st_copy_to_clipboard(message)
    st.link_button('Abrir WhatsApp — selecionar grupo de NF','https://wa.me/?text='+quote(message))
