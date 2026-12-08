import re, io, math, unicodedata
from decimal import Decimal
from pypdf import PdfReader
from reportlab.pdfgen import canvas
from reportlab.lib.units import cm

def money(s): return Decimal(s.replace('.','').replace(',','.'))
def category(s):
    s=unicodedata.normalize('NFKD',s.lower()).encode('ascii','ignore').decode()
    for words,cat in [('sacola','Sacolas'),('bermuda','Bermudas'),('calca','Calças'),('short','Shorts'),('cropped','Croppeds'),('polo','Polos'),('camiseta|t-shirt|tshirt|baby look','Camisetas'),('camisa','Camisas'),('regata','Regatas'),('vestido','Vestidos'),('saia','Saias'),('body|bodys','Bodys'),('conjunto','Conjuntos'),('bone','Bonés')]:
        if re.search(words,s): return cat
    return 'Outros'
WEIGHTS={'Sacolas':.06,'Bermudas':.4,'Calças':.6,'Shorts':.35,'Croppeds':.15,'Polos':.32,'Camisetas':.25,'Camisas':.25,'Regatas':.15,'Vestidos':.55,'Saias':.3,'Bodys':.2,'Conjuntos':.5,'Bonés':.1,'Outros':.3}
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
