import re, io, math, unicodedata
from decimal import Decimal
from pypdf import PdfReader
from reportlab.pdfgen import canvas
from reportlab.lib.units import cm

def money(s): return Decimal(s.replace('.','').replace(',','.'))
def category(s):
    s=unicodedata.normalize('NFKD',s.lower()).encode('ascii','ignore').decode()
    for words,cat in [('sacola','Sacolas'),('bermuda','Bermudas'),('calca','Calças'),('short','Shorts'),('cropped','Croppeds'),('polo','Polos'),('t-shirt|tshirt|baby look','T-shirts'),('camiseta','Camisetas'),('camisa','Camisas'),('regata','Regatas'),('vestido','Vestidos'),('saia','Saias'),('body|bodys','Bodys'),('conjunto','Conjuntos'),('bone','Bonés')]:
        if re.search(words,s): return cat
    return 'Outros'
WEIGHTS={'Sacolas':.06,'Bermudas':.4,'Calças':.6,'Shorts':.35,'Croppeds':.15,'Polos':.32,'Camisetas':.28,'T-shirts':.20,'Camisas':.25,'Regatas':.15,'Vestidos':.55,'Saias':.3,'Bodys':.2,'Conjuntos':.5,'Bonés':.1,'Outros':.3}
def parse_pdf(data):
    text='\n'.join(p.extract_text(extraction_mode='layout') or '' for p in PdfReader(io.BytesIO(data)).pages)
    rows=[]
    for line in text.splitlines():
        m=re.match(r'^\s*(\S.*?)\s{2,}(\d+(?:[.,]0+)?)\s{2,}(.+?)\s{2,}R\$\s*([\d.,]+)\s+R\$\s*([\d.,]+)\s*$',line)
        if m:
            f,q,p,u,t=m.groups(); q=int(Decimal(q.replace(',','.'))); rows.append({'Fornecedor':f,'Produto':p,'Categoria':category(p),'Quantidade':q,'Unitário':float(money(u)),'Total PDF':float(money(t))})
    total=re.search(r'Total produtos:\s*R\$\s*([\d.,]+)',text,re.I)
    cep=re.search(r'CEP:\s*(\d{5}-?\d{3})',text)
    return rows, float(money(total.group(1))) if total else None, cep.group(1) if cep else ''
def split_rows(rows,n):
    result=[{} for _ in range(n)]; cursor=0
    for cat,q in rows.items():
        base,rem=divmod(int(q),n)
        for i in range(n): result[i][cat]=base
        for j in range(rem): result[(cursor+j)%n][cat]+=1
        cursor=(cursor+rem)%n
    return result

def label_pdf(name,address,doc,phone,carrier,nf,volumes):
    from reportlab.lib.utils import simpleSplit
    b=io.BytesIO(); c=canvas.Canvas(b,pagesize=(10*cm,15*cm))
    for i in range(volumes):
        c.setFillColorRGB(.06,.15,.32); c.rect(0,12.6*cm,10*cm,2.4*cm,fill=1,stroke=0); c.setFillColorRGB(1,1,1); c.setFont('Helvetica-Bold',16); c.drawString(.5*cm,13.7*cm,'UNICAM LOG'); c.setFont('Helvetica',10); c.drawString(.5*cm,13.1*cm,'UNICAM MODAS JARAGUA'); c.setFillColorRGB(0,0,0); y=11.8*cm
        for title,value in [('DESTINATÁRIO',name),('ENDEREÇO',address),('CPF/CNPJ',doc),('CONTATO',phone),('TRANSPORTADORA',carrier),('NF',nf),('VOLUME',f'{i+1} / {volumes}')]:
            c.setFont('Helvetica-Bold',9); c.drawString(.5*cm,y,title); y-=.43*cm; c.setFont('Helvetica',11)
            for line in simpleSplit(value or '—','Helvetica',11,9*cm):
                if y<.5*cm: raise ValueError('Texto muito longo para etiqueta; reduza os dados.')
                c.drawString(.5*cm,y,line); y-=.45*cm
            y-=.25*cm
        c.showPage()
    c.save(); return b.getvalue()


def brl(value):
    return 'R$ '+f'{value:,.2f}'.translate(str.maketrans(',.','.,'))

def separation_pdf(df):
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib import colors
    from xml.sax.saxutils import escape
    b=io.BytesIO(); styles=getSampleStyleSheet(); story=[Paragraph('UNICAM LOG | Separação de mercadorias',styles['Title']),Spacer(1,12)]
    for col,title in [('Enviar','Mercadorias a enviar'),('Guardar','Mercadorias a guardar')]:
        part=df[df[col]>0]; story.append(Paragraph(title,styles['Heading2'])); story.append(Paragraph(f"{int(part[col].sum())} peças | {brl((part[col]*part['Unitário']).sum())}",styles['Normal']))
        rows=[['Pedido','Fornecedor / Produto','Qtd.','Valor']]
        for _,r in part.iterrows(): rows.append([str(r['Pedido']),Paragraph(escape(str(r['Fornecedor'])+' / '+str(r['Produto'])),styles['Normal']),str(int(r[col])),brl(r[col]*r['Unitário'])])
        t=Table(rows,colWidths=[65,265,40,85],repeatRows=1); t.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),colors.HexColor('#10234b')),('TEXTCOLOR',(0,0),(-1,0),colors.white),('VALIGN',(0,0),(-1,-1),'TOP'),('ROWBACKGROUNDS',(0,1),(-1,-1),[colors.white,colors.HexColor('#f1f5f9')]) ])); story.extend([t,Spacer(1,16)])
    SimpleDocTemplate(b).build(story); return b.getvalue()


def label_source(data, kind):
    text='\n'.join(p.extract_text(extraction_mode='layout') or '' for p in PdfReader(io.BytesIO(data)).pages)
    if not text.strip(): raise ValueError('PDF sem texto selecionável. Preencha manualmente.')
    def get(pattern, block):
        m=re.search(pattern,block,re.I|re.M); return m.group(1).strip() if m else ''
    if kind=='pedido':
        m=re.search(r'Identificação do cliente(.*?)(?:Relação de Produtos|$)',text,re.I|re.S)
        if not m: raise ValueError('Bloco de cliente não localizado.')
        b=m.group(1)
        d={'name':get(r'Nome:[ \t]*(.*?)(?:[ \t]{2,}|$)',b),'doc':get(r'CPF/CNPJ:[ \t]*([\d.\-/]+)',b),'phone':get(r'Telefone:[ \t]*([\d()+ -]+)',b),'carrier':get(r'Transportadora:[ \t]*([^\n]+)',text)}
        d['address']=' | '.join(filter(None,[get(r'Endereço:[ \t]*(.*?)(?:[ \t]{2,}|$)',b),get(r'Bairro:[ \t]*([^\n]+)',b),get(r'CIDADE/UF:[ \t]*([^\n]+)',b),get(r'CEP:[ \t]*(\d{5}-?\d{3})',b)]))
        return d
    m=re.search(r'DESTINAT[ÁA]RIO\s*/\s*REMETENTE(.*?)(?:FATURA|DUPLICATAS|C[ÁA]LCULO DO IMPOSTO|TRANSPORTADOR|$)',text,re.I|re.S)
    if not m: raise ValueError('Bloco destinatário do DANFE não localizado. Preencha manualmente.')
    b=m.group(1)
    # Only use explicitly labelled inline values; avoid guessing from adjacent columns.
    d={'name':get(r'NOME\s*/\s*RAZ[ÃA]O SOCIAL[ \t]*:[ \t]*([^\n]+)',b),'doc':get(r'CNPJ\s*/\s*CPF[ \t]*:[ \t]*([\d.\-/]+)',b),'phone':get(r'FONE\s*/\s*FAX[ \t]*:[ \t]*([\d()+ -]+)',b),'nf':get(r'(?:NF-e|N[ÚU]MERO DA NF)[ \t]*(?:N[º°.]\s*)?:?[ \t]*(\d[\d.]*)',text)}
    d['address']=' | '.join(filter(None,[get(r'ENDERE[ÇC]O[ \t]*:[ \t]*([^\n]+)',b),get(r'BAIRRO\s*/\s*DISTRITO[ \t]*:[ \t]*([^\n]+)',b),get(r'MUNIC[ÍI]PIO[ \t]*:[ \t]*([^\n]+)',b),get(r'UF[ \t]*:[ \t]*([A-Z]{2})\b',b),get(r'CEP[ \t]*:[ \t]*(\d{5}-?\d{3})',b)]))
    return d
