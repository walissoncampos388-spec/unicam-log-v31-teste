"""Consulta oficial, somente leitura, usando autenticação existente."""
import re
from datetime import datetime
from zoneinfo import ZoneInfo
from correios_api import _get, CorreiosError

def interpretar(obj):
    events=sorted([e for e in obj.get('eventos',[]) if isinstance(e,dict)],key=lambda e:e.get('dtHrCriado',''),reverse=True)
    status=None
    if events:
        e=events[0]; code=e.get('codigo'); desc=e.get('descricao','').casefold()
        if 'objeto entregue' in desc and 'não' not in desc: status='Entregue'
        elif code=='RO' and 'transferência' in desc: status='Em trânsito'
        elif code=='PO' and 'postado' in desc: status='Postado'
        elif code=='FC' and e.get('tipo')=='82': status='Aguardando postagem'
        elif 'saiu para entrega' in desc: status='Em trânsito'
        elif any(x in desc for x in ('extraviado','roubado','entrega não efetuada','endereço incorreto','objeto não localizado')): status='Com ocorrência'
    tipo=obj.get('tipoPostal') or {}
    if not isinstance(tipo,dict): tipo={}
    label=' '.join(str(tipo.get(k) or '') for k in ('descricao','categoria')).upper()
    modalidade='SEDEX' if re.search(r'\bSEDEX\b',label) else 'PAC' if re.search(r'\bPAC\b',label) else ''
    return dict(modalidade=modalidade,eventos=events,status=status,previsao=obj.get('dtPrevista'),peso=obj.get('peso'),dimensoes=[obj.get(k) for k in ('altura','largura','comprimento')],atualizado=datetime.now(ZoneInfo('America/Sao_Paulo')).isoformat())

def consultar_lote(codes):
    codes=list(dict.fromkeys(c for c in codes if re.fullmatch(r'[A-Z]{2}\d{9}BR',c)))
    result={}
    for i in range(0,len(codes),50):
        batch=codes[i:i+50]
        data=_get('/srorastro/v1/objetos',{'codigosObjetos':batch,'resultado':'T'})
        if not isinstance(data,dict) or not isinstance(data.get('objetos'),list): raise CorreiosError('Resposta de rastreamento inválida.')
        for obj in data['objetos']:
            if isinstance(obj,dict) and obj.get('codObjeto') in batch and obj.get('eventos'):
                result[obj['codObjeto']]=interpretar(obj)
    return result
