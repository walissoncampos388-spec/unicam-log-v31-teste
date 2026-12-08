import os
import requests
from urllib.parse import urlencode

def portal(carrier, code, doc=''):
    c=carrier.lower()
    if 'j&t' in c: return 'https://www.jtexpress.com.br/trajectoryQuery'
    if 'correio' in c: return 'https://rastreamento.correios.com.br/app/index.php?'+urlencode({'objeto':code})
    if 'jadlog' in c: return 'https://www.jadlog.com.br/jadlog/tracking?'+urlencode({'cte':code})
    if 'azul' in c: return 'https://www.azullogistica.com.br/Rastreio/Rastrear?'+urlencode({'awb':code})
    if 'braspress' in c: return 'https://www.braspress.com/'
    return 'https://www.carvalima.com.br/'

def consultar(carrier, code):
    if 'correio' not in carrier.lower(): return [], 'Consulta interna não integrada. Use o portal oficial.'
    user, token = os.getenv('LINKETRACK_USER'), os.getenv('LINKETRACK_TOKEN')
    if not user or not token: return [], 'API de rastreamento não configurada. Use o portal oficial.'
    try:
        r=requests.get('https://api.linketrack.com/track/json',params={'user':user,'token':token,'codigo':code},timeout=15)
        r.raise_for_status(); data=r.json()
        events=[f"{e.get('data','')} {e.get('hora','')} — {e['status']} | {e.get('local','')}" for e in data.get('eventos',[]) if isinstance(e,dict) and e.get('status')]
        return events, 'Nenhum evento confirmado.'
    except (requests.RequestException, ValueError, TypeError, AttributeError): return [], 'Consulta indisponível; nenhum status confirmado.'
