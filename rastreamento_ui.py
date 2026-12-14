import re, io, hashlib, time
from html import escape
from urllib.parse import quote
import streamlit as st
from database import client
from tracking import portal, consultar
from correios_rastreio import consultar_lote
from correios_api import CorreiosError


CARRIERS=['Correios','J&T Express','Jadlog','Azul Cargo','Braspress','Carvalima','Outra']
STATUS=['Aguardando postagem','Postado','Em trânsito','Entregue','Atrasado','Com ocorrência','Extraviado']

def extract(data, pdf):
    from PIL import Image, ImageOps, ImageFilter
    text=''; codes=set(); im=None; diag=[]
    if pdf:
        from pypdf import PdfReader
        reader=PdfReader(io.BytesIO(data))
        if len(reader.pages)!=1: raise ValueError('Uma etiqueta por PDF.')
        text=reader.pages[0].extract_text() or ''
        diag.append(f'Texto PDF: {len(text.strip())} caracteres')
        if len(text.strip())<30:
            import pypdfium2
            doc=pypdfium2.PdfDocument(data)
            im=doc[0].render(scale=3).to_pil().copy()
            doc.close()
    else:
        im=Image.open(io.BytesIO(data))
        if im.width*im.height>25000000: raise ValueError('Imagem muito grande.')
        im=ImageOps.exif_transpose(im).convert('RGB')
    if im is not None:
        diag.append(f'Imagem original: {im.width} x {im.height}')
        im.thumbnail((2400,2400))
        gray=ImageOps.autocontrast(ImageOps.grayscale(im))
        factor=min(4,2400/max(gray.size))
        if factor>1: gray=gray.resize(tuple(round(v*factor) for v in gray.size),Image.Resampling.LANCZOS)
        gray=gray.filter(ImageFilter.UnsharpMask(radius=2,percent=130,threshold=3))
        try:
            import zxingcpp
            for img in (im,gray):
                for result in zxingcpp.read_barcodes(img):
                    c=re.sub(r'\s','',result.text.upper())
                    if re.fullmatch(r'[A-Z]{2}\d{9}BR|\d{15}',c): codes.add(c)
                if codes: break
            diag.append(f'Códigos candidatos: {len(codes)}')
        except Exception as e: diag.append('Código de barras: '+type(e).__name__)
        try:
            from ocr_config import configure_ocr
            configure_ocr()
            import pytesseract
            langs=pytesseract.get_languages(config='')
            lang='por' if 'por' in langs else 'eng' if 'eng' in langs else None
            if not lang: raise RuntimeError('Idioma OCR indisponível')
            diag.append('OCR idioma: '+lang)
            for psm in (6,11):
                try:
                    t=pytesseract.image_to_string(gray,lang=lang,config=f'--psm {psm}',timeout=15)
                    diag.append(f'OCR modo {psm}: {len(t.strip())} caracteres')
                    text += '\n'+t
                    result=parse_text(t,codes)
                    if all(result.get(k) for k in ('cliente','destino','nf','codigo')): break
                except Exception as e: diag.append(f'OCR modo {psm}: '+type(e).__name__)
        except Exception as e: diag.append('OCR indisponível: '+type(e).__name__)
    d=parse_text(text,codes)
    d['_diagnostico']=diag
    return d

def parse_text(text,codes=()):
    codes=set(codes); d={}
    codes.update(re.sub(r'\s','',x) for x in re.findall(r'\b[A-Z]{2}\s*\d{3}\s*\d{3}\s*\d{3}\s*BR\b',text.upper()))
    codes.update(re.findall(r'(?<!\d)\d{15}(?!\d)',text))
    if len(codes)==1:
        c=next(iter(codes)); d.update(codigo=c,transportadora='Correios' if c.endswith('BR') else 'J&T Express')
    elif re.search(r'Correios',text,re.I): d['transportadora']='Correios'
    elif re.search(r'J\s*&\s*T',text,re.I): d['transportadora']='J&T Express'
    dest=re.split(r'REMETENTE',text,flags=re.I)[0]
    def clean_name(value):
        # Remove OCR artifacts after a run of separator strokes; preserve company prefixes.
        value=re.split(r'\s*[—–_]{2,}|\s*-{2,}',value,maxsplit=1)[0].strip(' :|–—_')
        value=re.sub(r'\s+',' ',value)
        if not re.search(r'[A-Za-zÀ-ÿ]{2}',value): return ''
        if re.match(r'^(?:RUA|AV(?:ENIDA)?|ALAMEDA|TRAVESSA|RODOVIA|CEP|BAIRRO|CONJUNTO|QUADRA|ASSINATURA|DOCUMENTO|RECEBEDOR|CORREIOS|CIDADE|ENDEREÇO|CPF|CNPJ|CONTATO|TRANSPORTADORA|REMETENTE)\b',value,re.I): return ''
        if re.search(r'\b\d{5}[- ]?\d{3}\b|\d{9,}',value): return ''
        return value if len(value)<=100 else ''
    lines=[x.strip() for x in dest.splitlines() if x.strip()]
    for i,line in enumerate(lines):
        m=re.match(r'^[^A-Za-zÀ-ÿ]*DESTINAT[ÁA]R[I1L]O\s*[:|]?\s*(.*)$',line,re.I)
        if m:
            candidate=clean_name(m.group(1)) or (clean_name(lines[i+1]) if i+1<len(lines) else '')
            if candidate: d['cliente']=candidate; break
    # Correios PDFs sometimes omit the white-on-black recipient heading.
    # Use the line immediately before a street address, only inside the recipient block.
    if not d.get('cliente') and d.get('transportadora')=='Correios':
        for i,line in enumerate(lines):
            if i and re.match(r'^(?:RUA|AV(?:ENIDA)?|ALAMEDA|TRAVESSA|RODOVIA|ESTRADA|PRAÇA)\b',line,re.I):
                candidate=clean_name(lines[i-1])
                if candidate and len(re.findall(r'[A-Za-zÀ-ÿ]+',candidate))>=1:
                    d['cliente']=candidate; break
    m=re.search(r'(?<!\d)\d{5}[- ]?\d{3}\s+([A-Za-zÀ-ÿ][A-Za-zÀ-ÿ .\-]*?)\s*/\s*([A-Z]{2})\b',dest,re.I)
    if not m: m=re.search(r'CIDADE\s*/\s*UF\s*\n\s*([A-Za-zÀ-ÿ][A-Za-zÀ-ÿ .\-]*?)\s*[-–/]\s*([A-Z]{2})\b',dest,re.I)
    if m: d['destino']=m.group(1).strip()+' – '+m.group(2).upper()
    cep=re.search(r'(?<!\d)(\d{5})[- ]?(\d{3})(?!\d)\s+[A-Za-zÀ-ÿ]',dest)
    if cep: d['_cep']=''.join(cep.groups())
    m=re.search(r'NF\s*e?\s*N?\s*[°ºo.]?\s*\.?\s*(\d+)',text,re.I)
    if m: d['nf']=m.group(1)
    return d

GROUPS={'Preparando':['Aguardando postagem'],'Em trânsito':['Postado','Em trânsito'],'Entregue':['Entregue'],'Com problema':['Atrasado','Com ocorrência','Extraviado']}
def group(status):
    return next((g for g,values in GROUPS.items() if status in values),'Com problema')

def existing_pairs():
    pairs=set(); offset=0
    while True:
        rows=client().table('rastreamentos').select('transportadora,codigo').order('id').range(offset,offset+499).execute().data
        pairs.update((r['transportadora'],r['codigo']) for r in rows)
        if len(rows)<500: return pairs
        offset+=500

def fields(key,d,edit=False):
    a,b=st.columns(2)
    with a:
        carrier=st.selectbox('Transportadora',CARRIERS,index=CARRIERS.index(d['transportadora']) if d.get('transportadora') in CARRIERS else None,placeholder='Selecione a transportadora',key=key+'carrier',disabled=edit)
        name=st.text_input('Cliente (opcional)',d.get('cliente',''),key=key+'name').strip()
    with b:
        code=st.text_input('Rastreamento',d.get('codigo',''),key=key+'code',disabled=edit).strip().upper()
        city=st.text_input('Cidade / UF (opcional)',d.get('destino',''),key=key+'city').strip()
    with st.expander('Informações adicionais'):
        a,b=st.columns(2)
        with a: nf=st.text_input('NF (opcional)',d.get('nf',''),key=key+'nf').strip()
        with b: status=st.selectbox('Situação manual',STATUS,index=STATUS.index(d.get('status',STATUS[0])),key=key+'status')
        notes=st.text_area('Observações internas',d.get('observacoes',''),key=key+'notes')
    return dict(transportadora=carrier,codigo=re.sub(r'\s','',code),cliente=name,destino=city,nf=nf,status=status,observacoes=notes)

def obter_oficial(codes, force=False):
    cache=st.session_state.setdefault('ulog_oficial_v38',{})
    now=time.monotonic()
    missing=[c for c in dict.fromkeys(codes) if force or c not in cache or now-cache[c][0]>120]
    if missing:
        if not force and now<st.session_state.get('ulog_retry_after',0): raise CorreiosError('Consulta temporariamente indisponível; tente atualizar.')
        try:
            fresh=consultar_lote(missing)
        except CorreiosError:
            st.session_state['ulog_retry_after']=now+45
            raise
        for c in missing: cache[c]=(now,fresh.get(c))
    return {c:cache[c][1] for c in codes if c in cache and cache[c][1]}, bool(missing)

def message(d,key,auto=False):
    if not d['codigo'] or not d['transportadora']: return
    url=portal(d['transportadora'],d['codigo']) if d['transportadora']!='Outra' else ''
    if d['transportadora']=='Correios':
        from public_tracking import make_link
        customer_url=make_link(d['codigo'],d.get('cliente',''))
        if not customer_url:
            st.caption('Link Unicam indisponível: confira a configuração da chave ou o código de rastreio.')
    else:
        customer_url=url
    greeting=f"Olá, {d['cliente']}!" if d['cliente'] else 'Olá!'
    msg=f"{greeting} Seguem os dados para acompanhar seu pedido da *Unicam Modas Jaraguá*.\n\nTransportadora: {d['transportadora']}\nCódigo: {d['codigo']}\n{customer_url}\n\n*AQUI SOMOS VOCÊ!*"
    if auto:
        st.markdown('**Movimentações da entrega**')
        if d['transportadora']=='Correios':
            try:
                info=obter_oficial([d['codigo']])[0].get(d['codigo'])
                if info:
                    if info['previsao']: st.metric('Previsão de entrega',info['previsao'][:10][8:10]+'/'+info['previsao'][:10][5:7]+'/'+info['previsao'][:4])
                    if info['peso'] is not None: st.caption(f"Peso informado pelos Correios: {info['peso']} kg")
                    if all(info['dimensoes']): st.caption('Dimensões: '+' × '.join(map(str,info['dimensoes']))+' cm')
                    for event in info['eventos']:
                        def local(unit):
                            addr=(unit or {}).get('endereco') or {}
                            return ' – '.join(str(addr[k]) for k in ('cidade','uf') if addr.get(k))
                        origin=local(event.get('unidade')); dest=local(event.get('unidadeDestino'))
                        stamp=event.get('dtHrCriado','')
                        try:
                            from datetime import datetime
                            stamp=datetime.fromisoformat(stamp).strftime('%d/%m/%Y às %H:%M')
                        except ValueError: pass
                        detail=' → '.join(x for x in (origin,dest) if x)
                        st.markdown('<div class="ulog-event"><span class="ulog-event-dot"></span><div><strong>'+escape(event.get('descricao',''))+'</strong><br>'+escape(detail)+'<br>'+escape(stamp)+'<br>'+escape(event.get('detalhe') or '')+'</div></div>',unsafe_allow_html=True)
                    st.caption('Fonte: Correios • '+('Situação reconhecida: '+group(info['status']) if info['status'] else 'Evento sem classificação automática'))
                else: st.caption('Nenhum evento confirmado pelos Correios.')
            except CorreiosError as exc: st.caption(str(exc))
            except Exception: st.caption('Consulta oficial indisponível.')
        else: st.caption('Consulta interna não integrada. Use o portal oficial.')
        st.caption('Situação registrada: '+group(d['status']))
    if not customer_url: return
    wa='https://wa.me/?text='+quote(msg,safe='')
    official=f'<a class="ulog-portal" href="{escape(url,quote=True)}" target="_blank" rel="noopener noreferrer">Portal da transportadora ↗</a>' if url.startswith('https://') else ''
    st.markdown(f'<div class="ulog-actions"><a class="ulog-wa" href="{escape(wa,quote=True)}" target="_blank" rel="noopener noreferrer">WhatsApp</a>{official}</div>',unsafe_allow_html=True)


def save_row(row):
    try:
        result=client().table('rastreamentos').insert(row).execute()
        if not result.data: st.error('Salvamento não confirmado. Confira o histórico.'); return False
        return True
    except Exception as exc:
        if getattr(exc,'code',None)=='23505': st.warning('Código já registrado. Confira o histórico.')
        else: st.error('Não foi possível salvar. Confira tabela e permissões.')
        return False

def page(profile):
    st.markdown("""<style>
    .ulog-kpi-grid {display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;margin:10px 0 16px;} .ulog-kpi {min-width:0;border:1px solid #dce4ee;border-radius:12px;padding:12px;background:#fff;border-top:3px solid var(--accent);} @media(max-width:640px){.ulog-kpi-grid {grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;}}
    .ulog-kpi small {font-size:12px;font-weight:600;} .ulog-kpi strong {display:block;font-size:24px;line-height:1.2;color:var(--accent);}
    .ulog-shipment small {color:#52647a;line-height:1.55;} .ulog-shipment strong {font-size:16px;} .ulog-pill {display:inline-block;border-radius:20px;padding:3px 9px;font-size:12px;font-weight:700;background:#e8eef7;color:#17233e;}
    .ulog-track {display:flex;align-items:flex-start;margin:12px 0 4px;gap:0;}
    .ulog-step {flex:1;text-align:center;font-size:11px;position:relative;}
    .ulog-step:not(:last-child):after {content:'';position:absolute;top:10px;left:50%;width:100%;height:2px;background:#cbd5e1;z-index:0;}
    .ulog-step.done:not(:last-child):after {background:#2563eb;}
    .ulog-dot {position:relative;z-index:1;display:block;margin:0 auto 5px;width:22px;height:22px;border-radius:50%;background:#e2e8f0;color:#475569;line-height:22px;font-weight:700;}
    .ulog-step.done .ulog-dot,.ulog-step.current .ulog-dot {background:#2563eb;color:white;}
    .ulog-actions {display:flex;gap:12px;flex-wrap:wrap;margin:14px 0;}
    .ulog-actions a {flex:1;min-width:150px;text-align:center;padding:12px;border-radius:9px;font-weight:650;text-decoration:none;}
    .ulog-actions a.ulog-wa {background:#128c45;color:white;}
    .ulog-actions a.ulog-portal {border:1px solid #cbd5e1;color:inherit;}
    .ulog-event {display:flex;gap:12px;border-left:2px solid #cbd5e1;margin-left:8px;padding:8px 0 16px 14px;position:relative;overflow-wrap:anywhere;}
    .ulog-event-dot {position:absolute;left:-6px;top:13px;width:10px;height:10px;background:#2563eb;border-radius:50%;}
    .ulog-step {min-width:0;overflow-wrap:anywhere;}
    </style>""",unsafe_allow_html=True)
    st.markdown('### Central de entregas')
    st.caption('UNICAM LOG • V3.9.4 • Gestão logística')
    vendedores={}
    lista_ok=True
    if profile['cargo'] in ('administrador','logistica'):
        try:
            vendedores={str(v['id']):v['nome'] for v in client().rpc('unicam_listar_vendedores').execute().data}
        except Exception:
            lista_ok=False
            st.warning('Lista de vendedores indisponível. Novos cadastros bloqueados.')
    recent=st.session_state.get('ulog_recent_'+str(profile['id']),[])
    if recent:
        st.subheader('Envio selecionado')
        for item in recent:
            st.markdown('**'+escape(item.get('cliente') or 'Cliente não informado')+'**')
            message(item,'recent'+item['codigo'],auto=True)
        if st.button('Fechar acompanhamento',key='close_recent'):
            st.session_state.pop('ulog_recent_'+str(profile['id']),None); st.session_state['delivery_view_'+str(profile['id'])]='Monitoramento'; st.rerun()
    navkey='delivery_view_'+str(profile['id'])
    if navkey not in st.session_state: st.session_state[navkey]='Monitoramento'
    with st.container(key='delivery_nav'):
        a,b=st.columns(2)
        for col,label in zip((a,b),('Monitoramento','＋ Novo envio')):
            col.button(label,key='delivery_'+label,use_container_width=True,type='primary' if st.session_state[navkey]==label else 'secondary',on_click=lambda value=label: st.session_state.update({navkey:value,'ulog_recent_'+str(profile['id']):[]}))
    if st.session_state[navkey]=='＋ Novo envio' and not recent:
        try: existing=existing_pairs(); lookup_ok=True
        except Exception: existing=set(); lookup_ok=False; st.error('Não foi possível conferir registros existentes. Salvamento bloqueado temporariamente.')
        st.subheader('Cadastrar envios')
        st.caption('Importe etiquetas em lote ou informe um código manualmente.')
        mode=st.radio('Entrada',['Importar etiqueta','Manual'],horizontal=True,label_visibility='collapsed')
        files=st.file_uploader('Fotos ou PDFs (uma etiqueta por arquivo)',type=['png','jpg','jpeg','pdf'],accept_multiple_files=True) if mode!='Manual' else []
        entries=[]
        if mode=='Manual': entries=[('manual',{})]
        for f in files:
            data=f.getvalue(); key='366'+hashlib.sha256(data).hexdigest()[:20]
            if any(k==key for k,_ in entries): continue
            try:
                if len(data)>10000000: raise ValueError()
                cache=st.session_state.setdefault('rastreio_leituras',{})
                if key not in cache:
                    if len(cache)>=20: cache.clear()
                    cache[key]=extract(data,f.name.lower().endswith('.pdf'))
                d=cache[key]
            except Exception: d={}; st.warning('Leitura indisponível. Preencha manualmente.')
            entries.append((key,d))
        if mode!='Manual' and entries:
            st.caption(f'{len(entries)} arquivos distintos • confira antes de salvar. Apenas transportadora e código são obrigatórios.')
        saved=st.session_state.setdefault('rastreio_salvos_366',{})
        pending=[]; seen=set(); counts={'Novos':0,'Já cadastrados':0,'Repetidos':0,'Pendentes':0}
        summary=st.container()
        for key,d in entries:
            prefix='new'+key
            name=st.session_state.get(prefix+'name',d.get('cliente',''))
            code=st.session_state.get(prefix+'code',d.get('codigo',''))
            carrier=st.session_state.get(prefix+'carrier',d.get('transportadora'))
            hint='Já cadastrado' if (carrier, re.sub(r'\s','',code).upper()) in existing else 'Conferir'
            title=f"{hint} • {name or 'Cliente não informado'} | {code or 'Código pendente'}"
            with (st.expander(title,expanded=len(entries)==1) if mode!='Manual' else st.container(border=True)):
                if mode!='Manual':
                    with st.expander('Diagnóstico da leitura'):
                        for item in d.get('_diagnostico',[]): st.text(item)
                        st.caption('Campos reconhecidos: '+(', '.join(k for k in ('transportadora','codigo','cliente','destino','nf') if d.get(k)) or 'nenhum'))
                    if d.get('_cep'):
                        st.caption('CEP identificado: '+d['_cep'])
                        retry=st.button('Validar cidade pelo CEP',key='cep'+key)
                        attempts=st.session_state.setdefault('rastreio_cep_367',{})
                        if retry or key not in attempts:
                            try:
                                import requests
                                response=requests.get('https://viacep.com.br/ws/'+d['_cep']+'/json/',timeout=5)
                                response.raise_for_status(); address=response.json()
                                if address.get('erro') or not address.get('localidade') or not address.get('uf'): raise ValueError()
                                attempts[key]=address['localidade']+' – '+address['uf']
                                if retry or prefix+'city' not in st.session_state:
                                    st.session_state[prefix+'city']=attempts[key]
                            except Exception: attempts[key]=None
                        if attempts.get(key): st.caption('Cidade consultada pelo CEP: '+attempts[key])
                        else: st.caption('CEP não validado. Cidade opcional; tente novamente se desejar.')
                row=fields(prefix,d)
                row['usuario_id']=str(profile['id'])
                if profile['cargo']=='vendedor':
                    row['vendedor_id']=str(profile['id'])
                    st.caption('Vendedor responsável: '+profile['nome'])
                else:
                    row['vendedor_id']=st.selectbox('Vendedor responsável', [None]+list(vendedores), format_func=lambda v: vendedores.get(v,'Selecione o vendedor'), key=prefix+'seller')
                pair=(row['transportadora'],row['codigo'])
                valid=lista_ok and bool(all(row[k] for k in ('transportadora','codigo','vendedor_id')))
                if row['transportadora']=='Correios': valid=valid and bool(re.fullmatch(r'[A-Z]{2}\d{9}BR',row['codigo']))
                if row['transportadora']=='J&T Express': valid=valid and bool(re.fullmatch(r'\d{15}',row['codigo']))
                repeated=valid and pair in seen
                registered=valid and (pair in existing or pair in saved)
                duplicate=repeated or registered
                if valid: seen.add(pair)
                if repeated: counts['Repetidos']+=1; st.info('Repetido neste lote.')
                elif registered:
                    counts['Já cadastrados']+=1; st.info('Já cadastrado.')
                    if st.button('Abrir envio cadastrado',key='existing'+key):
                        found=client().table('rastreamentos').select('*').eq('transportadora',pair[0]).eq('codigo',pair[1]).limit(1).execute().data
                        if found: st.session_state['ulog_recent_'+str(profile['id'])]=found; st.rerun()
                        else: st.warning('Envio não disponível para seu perfil.')
                elif not valid or not lookup_ok:
                    counts['Pendentes']+=1
                    if row['codigo'] or mode!='Manual': st.warning('Revise os campos obrigatórios ou aguarde a consulta.')
                else: counts['Novos']+=1; pending.append((pair,row))
                if st.button('Salvar rastreamento',key='save'+key,disabled=not valid or duplicate or not lookup_ok):
                    if save_row(row):
                        saved[pair]=True; st.session_state['ulog_recent_'+str(profile['id'])]=[row]; st.rerun()
                if valid:
                    with st.expander('Compartilhar / consultar'): message(row,prefix)
        if mode!='Manual' and entries:
            if st.session_state.get('rastreio_batch_result'): st.info(st.session_state.pop('rastreio_batch_result'))
            with summary:
                cols=st.columns(4)
                for col,(label,n) in zip(cols,counts.items()): col.metric(label,n)
            if st.button(f'Salvar todos os válidos ({len(pending)})',key='batch366',disabled=not pending,type='primary'):
                count=0; recent_rows=[]
                for pair,row in pending:
                    if save_row(row): saved[pair]=True; count+=1; recent_rows.append(row)
                if recent_rows: st.session_state['ulog_recent_'+str(profile['id'])]=recent_rows
                st.session_state['rastreio_batch_result']=f'{count} de {len(pending)} registros confirmados. Confira o histórico.'
                st.rerun()
    if st.session_state[navkey]=='Monitoramento' and not recent:
        try: rows=client().table('rastreamentos').select('*').order('criado_em',desc=True).limit(500).execute().data
        except Exception: st.error('Histórico indisponível. Verifique a instalação SQL.'); return
        owner=str(profile['id'])
        if st.session_state.get('ulog_oficial_owner')!=owner:
            st.session_state['ulog_oficial_v38']={}
            st.session_state['ulog_oficial_owner']=owner
        force=st.button('Atualizar rastreamentos dos Correios',key='refresh_official38')
        # Atualiza automaticamente ao abrir o painel, com cache de dois minutos.
        correios=[r for r in rows if r['transportadora']=='Correios' and r['status']!='Entregue']
        try:
            with st.spinner('Consultando Correios...'):
                official,_=obter_oficial([r['codigo'] for r in correios],True) if force else obter_oficial([r['codigo'] for r in correios])
            if force:
                st.info(f'Consulta concluída: {len(official)} de {len(correios)} envios com retorno oficial.')
            for r in correios:
                info=official.get(r['codigo'])
                status=info.get('status') if info else None
                if status and status!=r['status']:
                    try:
                        updated=client().table('rastreamentos').update({'status':status}).eq('id',r['id']).eq('status',r['status']).execute().data
                        if updated: r['status']=status
                    except Exception: st.caption('Uma situação não pôde ser gravada; confira as permissões.')
        except CorreiosError as exc: st.caption(str(exc)+' Situações anteriores preservadas.')
        except Exception: st.caption('Consulta oficial indisponível. Situações anteriores preservadas.')
        import pandas as pd
        names={str(profile['id']):profile['nome']}
        if profile.get('cargo')=='administrador':
            ids=list({str(r[k]) for r in rows for k in ('usuario_id','vendedor_id') if r.get(k)})
            try:
                for i in range(0,len(ids),50):
                    for person in client().table('profiles').select('id,nome').in_('id',ids[i:i+50]).execute().data:
                        names[str(person['id'])]=person['nome']
            except Exception: pass
        names.update(vendedores)
        def seller(r): return names.get(str(r['vendedor_id']),'Vendedor não identificado') if r.get('vendedor_id') else 'Sem vínculo'
        def creator(r):
            known=names.get(str(r['usuario_id']))
            if known: return known
            try:
                result=client().rpc('unicam_nomes_envio', {'p_envio_id':str(r['id'])}).execute().data
                if result and result[0].get('cadastrador'):
                    return str(result[0]['cadastrador'])
            except Exception:
                pass
            return 'Não identificado'
        def date(r): return pd.to_datetime(r['criado_em'],utc=True).tz_convert('America/Sao_Paulo')
        options=['Todos']+list(GROUPS)
        colors=['#334155','#64748b','#a45113','#15803d','#b91c1c']
        labels={g:f'{g} ({sum(group(r["status"])==g for r in rows)})' for g in GROUPS}
        labels['Todos']=f'Todos ({len(rows)})'
        filterkey='delivery_filter_'+owner
        if st.session_state.get(filterkey) not in options: st.session_state[filterkey]='Todos'
        with st.container(key='delivery_kpis'):
            for batch in (options[:2],options[2:]):
                cols=st.columns(len(batch))
                for col,g in zip(cols,batch):
                    col.button(labels[g],key='filter_'+g,use_container_width=True,type='primary' if st.session_state[filterkey]==g else 'secondary',on_click=lambda value=g: st.session_state.update({filterkey:value}))
        selected=st.session_state[filterkey]
        st.caption('Até 500 registros recentes • Correios: consulta oficial; demais: situação manual')
        q=st.text_input('Buscar cliente, código ou destino',placeholder='Digite para buscar',label_visibility='collapsed').casefold()
        with st.expander('Filtros'):
            statuses=st.multiselect('Situação detalhada',STATUS,placeholder='Todas')
            carriers=st.multiselect('Transportadora',CARRIERS,placeholder='Todas')
            sellers=st.multiselect('Vendedor',sorted({seller(r) for r in rows}),placeholder='Todos')
            period=st.date_input('Período',value=[],format='DD/MM/YYYY')
        rows=[r for r in rows if (selected=='Todos' or group(r['status'])==selected) and (not statuses or r['status'] in statuses) and (not carriers or r['transportadora'] in carriers) and (not sellers or seller(r) in sellers) and (len(period)!=2 or period[0]<=date(r).date()<=period[1]) and q in ' '.join(str(r[k]) for k in ('cliente','codigo','destino')).casefold()]
        if not rows: st.info('Nenhum registro.'); return
        st.caption(f'{len(rows)} envios encontrados')
        byid={str(r['id']):r for r in rows}
        page_size=10
        pages=(len(rows)+page_size-1)//page_size
        pg=st.selectbox('Página',list(range(1,pages+1)),key='hist_page369') if pages>1 else 1
        for r in rows[(pg-1)*page_size:pg*page_size]:
            rid=str(r['id']); g=group(r['status']); color=colors[options.index(g)]
            with st.container(border=True):
                st.markdown(f'<div class="ulog-shipment"><div style="display:flex;align-items:flex-start;justify-content:space-between;gap:8px"><strong style="min-width:0;overflow-wrap:anywhere">{escape(r["cliente"] or "Cliente não informado")}</strong><span class="ulog-pill" style="color:{color};flex-shrink:0">{g}</span></div><small>{escape(r["transportadora"])} · {escape(r["codigo"])} · {escape(r["destino"] or "Destino não informado")}</small><br><small>Vendedor: {escape(seller(r))} · Cadastro: {escape(creator(r))} · {date(r).strftime("%d/%m/%Y %H:%M")}</small></div>',unsafe_allow_html=True)
                if g!='Com problema':
                    steps=list(GROUPS)[:3]; pos=steps.index(g)
                    html=''.join(f'<div class="ulog-step {"done" if i<pos else "current" if i==pos else ""}"><span class="ulog-dot">{"✓" if i<pos else i+1}</span>{step}</div>' for i,step in enumerate(steps))
                    st.markdown('<div class="ulog-track">'+html+'</div>',unsafe_allow_html=True)
                else: st.warning('Envio com ocorrência. Consulte a transportadora.')
                open_key='ulog_open38_'+str(profile['id'])
                opened=st.session_state.get(open_key)==rid
                if st.button('Recolher acompanhamento ↑' if opened else 'Acompanhar entrega ↓',key='open38'+rid,use_container_width=True):
                    st.session_state[open_key]=None if opened else rid
                    st.rerun()
                if opened:
                    message(r,'preview38'+str(profile['id'])+rid,auto=True)
                    with st.expander('Editar informações internas'):
                        row=fields('edit37'+rid,r,True)
                        if st.button('Atualizar registro',key='update37'+rid):
                            try:
                                result=client().table('rastreamentos').update({k:v for k,v in row.items() if k not in ('transportadora','codigo')}).eq('id',r['id']).execute()
                                if not result.data: st.error('Atualização não confirmada.')
                                else: st.rerun()
                            except Exception: st.error('Não foi possível atualizar.')
