"""Cotação Correios por cartão de postagem, sem credenciais no código."""
import re, time, threading
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from decimal import Decimal, ROUND_UP
import requests
import streamlit as st

BASE = 'https://api.correios.com.br'
SERVICOS = [('PAC','03298','064',Decimal('4668.29')),('SEDEX','03220','019',Decimal('39680.48'))]

class CorreiosError(Exception): pass

@st.cache_resource
def _state():
    return {'lock': threading.RLock(), 'token': '', 'expiry': 0, 'last': 0}

def _request(method, path, **kwargs):
    state = _state()
    with state['lock']:
        time.sleep(max(0, .4-(time.monotonic()-state['last'])))
        state['last'] = time.monotonic()
        try:
            response = requests.request(method, BASE+path, timeout=(4,8), allow_redirects=False, **kwargs)
        except requests.Timeout:
            raise CorreiosError('Correios: tempo limite de conexão excedido.') from None
        except requests.exceptions.SSLError:
            raise CorreiosError('Correios: falha TLS.') from None
        except requests.RequestException:
            raise CorreiosError('Correios: falha de conexão com a API.') from None
    return response

def _token(force=False):
    state = _state()
    with state['lock']:
        if not force and state['token'] and state['expiry'] > time.time()+1800:
            return state['token']
        try:
            cfg=st.secrets['correios']
            user, code, card = (str(cfg[k]).strip() for k in ('usuario','codigo_acesso','cartao_postagem'))
            if not all((user,code,card)): raise ValueError()
        except Exception:
            raise CorreiosError('Credenciais dos Correios não configuradas.') from None
        r=_request('POST','/token/v1/autentica/cartaopostagem',auth=(user,code),json={'numero':card})
        if r.status_code != 201 and r.status_code != 200:
            raise CorreiosError(f'Autenticação recusada (HTTP {r.status_code}).')
        try:
            data=r.json()
        except ValueError:
            raise CorreiosError('Autenticação: resposta não é JSON.') from None
        if not isinstance(data, dict) or not isinstance(data.get('token'), str) or not data['token'].strip():
            raise CorreiosError('Autenticação: token ausente na resposta.')
        token=data['token']
        try:
            expiry=datetime.fromisoformat(data['expiraEm'].replace('Z','+00:00'))
            if expiry.tzinfo is None:
                expiry=expiry.replace(tzinfo=ZoneInfo('America/Sao_Paulo'))
        except (ValueError, KeyError, TypeError, AttributeError):
            raise CorreiosError('Autenticação: formato de expiração não reconhecido.') from None
        if expiry.timestamp() <= time.time():
            raise CorreiosError('Autenticação: token retornado já expirado.')
        state.update(token=token,expiry=expiry.timestamp())
        return token

def _get(path, params):
    r=_request('GET',path,params=params,headers={'Authorization':'Bearer '+_token()})
    if r.status_code==401:
        r=_request('GET',path,params=params,headers={'Authorization':'Bearer '+_token(True)})
    if r.status_code!=200:
        try:
            msg=' '.join(r.json().get('msgs',[])); match=re.search(r'\b[A-Z]{3}-\d{3}\b',msg)
        except Exception: match=None
        raise CorreiosError(f'Consulta recusada (HTTP {r.status_code}'+(f', {match.group()}' if match else '')+').')
    try: return r.json()
    except ValueError: raise CorreiosError('Resposta inválida.') from None

def _money(value):
    return Decimal(str(value).replace('.','').replace(',','.')) if ',' in str(value) else Decimal(str(value))

def _fmt(value): return f'{value:.2f}'.replace('.',',')

@st.cache_data(ttl=60,show_spinner=False)
def cotar_correios(cep,peso,comp,larg,alt,valor,num_volumes=1):
    rows=[]; errors=[]
    try:
        cep=re.sub(r'\D','',str(cep)); n=int(num_volumes)
        grams=int((Decimal(str(peso))*1000/n).to_integral_value(rounding=ROUND_UP))
        dims=tuple(map(int,(comp,larg,alt)))
        total=Decimal(str(valor)).quantize(Decimal('.01'),rounding=ROUND_UP)
        if len(cep)!=8 or not 1<=n<=100 or grams<=0 or total<=0: raise ValueError()
    except (ValueError,ArithmeticError,TypeError): return [],'Dados de envio inválidos.'
    if grams>30000 or max(dims)>100 or sum(dims)>200 or min(dims)<=0:
        return [],'Correios: ajuste a divisão dos volumes (até 30 kg, maior lado 100 cm e soma 200 cm nesta versão).'
    cents=int(total*100); base,extra=divmod(cents,n)
    amounts=[Decimal(base+(i<extra))/100 for i in range(n)]
    common={'cepOrigem':'76320464','cepDestino':cep}
    for name,code,insurance,limit in SERVICOS:
        try:
            if max(amounts)>limit: raise CorreiosError('Valor declarado excede o limite por volume; revise a divisão.')
            prices={}; insurance_total=Decimal(0)
            for amount in set(amounts):
                params={**common,'psObjeto':str(grams),'tpObjeto':'2','comprimento':dims[0],'largura':dims[1],'altura':dims[2]}
                if amount>=Decimal('25.63'): params.update(servicosAdicionais=insurance,vlDeclarado=f'{amount:.2f}')
                try:
                    data=_get('/preco/v1/nacional/'+code,params)
                except CorreiosError as exc:
                    if 'ERP-052' not in str(exc) or 'servicosAdicionais' not in params: raise
                    url=requests.Request('GET',BASE+'/preco/v1/nacional/'+code,params=params).prepare().url
                    raise CorreiosError(f'ERP-052: valor declarado recusado. Requisição de diagnóstico: {url}. Compare com o CWS usando o mesmo cartão de postagem.') from None
                if data.get('coProduto')!=code: raise CorreiosError('Serviço divergente.')
                if amount>=Decimal('25.63') and not any(x.get('coServAdicional')==insurance for x in data.get('servicoAdicional',[])): raise CorreiosError('Valor declarado não confirmado pela API.')
                if amount<Decimal('25.63') and _money(data['vlSeguroAutomatico'])<amount: raise CorreiosError('Cobertura automática insuficiente.')
                price=_money(data['pcFinal']); additional=_money(data.get('pcTotalServicosAdicionais','0'))
                if not price.is_finite() or price<=0 or not additional.is_finite() or additional<0: raise ValueError()
                prices[amount]=(price,additional)
            final=sum(prices[a][0] for a in amounts); insurance_total=sum(prices[a][1] for a in amounts)
            deadline=_get('/prazo/v1/nacional/'+code,common)
            if deadline.get('coProduto')!=code: raise CorreiosError('Prazo de serviço divergente.')
            days=int(deadline['prazoEntrega']); date=datetime.fromisoformat(deadline['dataMaxima']).strftime('%d/%m/%Y')
            if days<0: raise ValueError()
            detail=f'API oficial Correios | {n} volume(s) | Valor declarado total: R$ {_fmt(total)} | Adicional: R$ {_fmt(insurance_total)} | Previsão: {date}'
            if n>1: detail+=' | Rateio estimado de peso e valor; conferir cada volume.'
            if min(amounts)<Decimal('25.63'): detail+=' | Volume abaixo do mínimo: cobertura automática.'
            if deadline.get('entregaDomiciliar')!='S': detail+=' | Entrega domiciliar não confirmada.'
            rows.append({'TRANSPORTADORA':f'CORREIOS ({name}) - Contrato Unicam','VALOR_MINIMO':_fmt(final),'PRAZO':f'{days} dias úteis','ROTA_ENVIO':'Origem Jaraguá - GO','FONE':'Atendimento Online','EXIGE_NF':'Sim','DETALHE_TRANSPORTE':detail})
        except CorreiosError as e: errors.append(f'{name}: {e}')
        except (ValueError,KeyError,TypeError,ArithmeticError,AttributeError): errors.append(f'{name}: resposta incompleta ou inválida.')
    return rows,'; '.join(errors) if errors else 'OK'
