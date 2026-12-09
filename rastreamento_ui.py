import re, io, hashlib
from urllib.parse import quote
import streamlit as st
from database import client
from tracking import portal, consultar
from st_copy_to_clipboard import st_copy_to_clipboard

CARRIERS=['Correios','J&T Express','Jadlog','Azul Cargo','Braspress','Carvalima','Outra']
STATUS=['Aguardando postagem','Postado','Em trânsito','Entregue','Atrasado','Com ocorrência','Extraviado']

def extract(data, pdf):
    codes=set(); text=''
    if pdf:
        from pypdf import PdfReader
        reader=PdfReader(io.BytesIO(data))
        if len(reader.pages)!=1: raise ValueError('Envie uma etiqueta por arquivo PDF.')
        text=reader.pages[0].extract_text() or ''
        codes.update(re.findall(r'(?<!\d)\d{15}(?!\d)',text))
        codes.update(re.sub(r'\s','',x) for x in re.findall(r'\b[A-Z]{2}\s*\d{3}\s*\d{3}\s*\d{3}\s*BR\b',text.upper()))
    else:
        from PIL import Image, ImageOps
        import zxingcpp
        im=Image.open(io.BytesIO(data))
        if im.width*im.height>25000000: raise ValueError('Imagem muito grande.')
        im=ImageOps.exif_transpose(im).convert('RGB')
        for result in zxingcpp.read_barcodes(im):
            c=re.sub(r'\s','',result.text.upper())
            if re.fullmatch(r'[A-Z]{2}\d{9}BR|\d{15}',c): codes.add(c)
    d={}
    if len(codes)==1:
        c=next(iter(codes)); d.update(codigo=c,transportadora='Correios' if c.endswith('BR') else 'J&T Express')
    if text:
        m=re.search(r'DESTINATÁRIO\s*\n\s*([^\n]+)',text,re.I)
        if m: d['cliente']=m.group(1).strip()
        m=re.search(r'\b\d{8}\s+([^\n]+?/[A-Z]{2})\b',text)
        if m: d['destino']=m.group(1).strip()
        m=re.search(r'NFe\s*N[°ºo.]?\s*\.?\s*(\d+)',text,re.I)
        if m: d['nf']=m.group(1)
    return d

def fields(key,d,edit=False):
    carrier=st.selectbox('Transportadora',CARRIERS,index=CARRIERS.index(d.get('transportadora','Correios')),key=key+'carrier',disabled=edit)
    code=st.text_input('Código de rastreamento',d.get('codigo',''),key=key+'code',disabled=edit).strip().upper()
    name=st.text_input('Cliente',d.get('cliente',''),key=key+'name').strip()
    city=st.text_input('Cidade / UF',d.get('destino',''),key=key+'city').strip()
    nf=st.text_input('NF (opcional)',d.get('nf',''),key=key+'nf').strip()
    status=st.selectbox('Situação informada manualmente',STATUS,index=STATUS.index(d.get('status',STATUS[0])),key=key+'status')
    notes=st.text_area('Observações internas',d.get('observacoes',''),key=key+'notes')
    return dict(transportadora=carrier,codigo=re.sub(r'\s','',code),cliente=name,destino=city,nf=nf,status=status,observacoes=notes)

def message(d,key):
    if not d['codigo']: return
    url=portal(d['transportadora'],d['codigo']) if d['transportadora']!='Outra' else ''
    msg=f"Olá, {d['cliente']}! Seguem os dados para acompanhar seu pedido da *Unicam Modas Jaraguá*.\n\nTransportadora: {d['transportadora']}\nCódigo: {d['codigo']}\nDestino: {d['destino']}\n{url}\n\n*AQUI SOMOS VOCÊ!*"
    st.code(msg,language=None); st_copy_to_clipboard(msg)
    st.link_button('Enviar pelo WhatsApp','https://wa.me/?text='+quote(msg))
    if url: st.link_button('Portal da transportadora',url)
    if st.button('Consultar movimentações',key=key+'events'):
        events,notice=consultar(d['transportadora'],d['codigo'])
        if events:
            for e in events: st.write(e)
        else: st.info(notice)

def page(profile):
    st.header('Central de rastreamento')
    tab,hist=st.tabs(['Novo rastreamento','Histórico de envios'])
    with tab:
        mode=st.radio('Entrada',['Manual','Importar etiqueta'],horizontal=True)
        files=st.file_uploader('Fotos ou PDFs (uma etiqueta por arquivo)',type=['png','jpg','jpeg','pdf'],accept_multiple_files=True) if mode!='Manual' else []
        entries=[]
        if mode=='Manual': entries=[('manual',{})]
        for f in files:
            data=f.getvalue(); key=hashlib.sha256(data).hexdigest()[:20]
            if any(k==key for k,_ in entries): continue
            try:
                if len(data)>10000000: raise ValueError()
                d=extract(data,f.name.lower().endswith('.pdf'))
            except Exception: d={}; st.warning('Leitura indisponível. Preencha manualmente.')
            entries.append((key,d))
        for key,d in entries:
            with st.container(border=True):
                if mode!='Manual': st.caption('Confira a sugestão; campos não reconhecidos devem ser preenchidos.')
                row=fields('new'+key,d)
                valid=bool(row['cliente'] and row['codigo'])
                if row['transportadora']=='Correios': valid=valid and bool(re.fullmatch(r'[A-Z]{2}\d{9}BR',row['codigo']))
                if st.button('Salvar rastreamento',key='save'+key,disabled=not valid):
                    try: client().table('rastreamentos').insert(row).execute(); st.success('Rastreamento registrado.')
                    except Exception: st.error('Não foi possível salvar. Verifique duplicidade, tabela e permissões.')
                if valid: message(row,'new'+key)
    with hist:
        try: rows=client().table('rastreamentos').select('*').order('criado_em',desc=True).limit(500).execute().data
        except Exception: st.error('Histórico indisponível. Verifique a instalação SQL.'); return
        st.caption('Até 500 registros recentes; situação informada manualmente.')
        q=st.text_input('Buscar cliente, código ou destino').casefold()
        statuses=st.multiselect('Situação',STATUS)
        rows=[r for r in rows if (not statuses or r['status'] in statuses) and q in ' '.join(str(r[k]) for k in ('cliente','codigo','destino')).casefold()]
        if not rows: st.info('Nenhum registro.'); return
        st.dataframe([{k:r[k] for k in ('cliente','transportadora','codigo','destino','status','criado_em')} for r in rows],hide_index=True)
        byid={r['id']:r for r in rows}
        chosen=st.selectbox('Abrir registro',list(byid),format_func=lambda i: byid[i]['cliente']+' | '+byid[i]['codigo'])
        row=fields('edit'+chosen,byid[chosen],True)
        if st.button('Atualizar registro',disabled=not bool(row['cliente'])):
            try:
                result=client().table('rastreamentos').update({k:v for k,v in row.items() if k not in ('transportadora','codigo')}).eq('id',chosen).execute()
                if not result.data: st.error('Atualização não confirmada.')
                else: st.rerun()
            except Exception: st.error('Não foi possível atualizar.')
        message(row,'edit'+chosen)
