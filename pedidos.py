import re, io, unicodedata
from decimal import Decimal
from pypdf import PdfReader
from reportlab.pdfgen import canvas
from reportlab.lib.units import cm

def money(s): return Decimal(s.replace('.','').replace(',','.'))
def category(s):
    s=unicodedata.normalize('NFKD',s.lower()).encode('ascii','ignore').decode()
    for words,cat in [('sacola','Sacolas'),('bermuda','Bermudas'),('calca','Calças'),('short','Shorts'),('cropped','Croppeds'),('polo','Polos'),('t-shirt|tshirt|baby look','T-shirts'),('camiseta','Camisetas'),('camisa','Camisas'),('regata','Regatas'),('vestido','Vestidos'),('saia','Saias'),('body|bodys','Bodys'),('blusa','Blusas'),('conjunto','Conjuntos'),('bone','Bonés')]:
        if re.search(words,s): return cat
    return 'Outros'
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

# Catálogo fechado. Nenhum arquivo enviado pelo visitante é processado.
CATALOG = {"D01": ("Calça azul", 8), "D02": ("Camiseta verde", 12),
           "D03": ("Bermuda preta", 30)}


def sample(code):
    product, qty = CATALOG[code]
    buf = io.BytesIO()
    doc = canvas.Canvas(buf)
    doc.setFont("Courier", 11)
    for i, line in enumerate([
        f"DEMONSTRAÇÃO - Pedido {code} - Loja Modelo",
        "CEP: 00000-000",
        f"Exemplo    {qty}    {product}    R$ 10,00    R$ {qty*10},00",
        f"Total produtos: R$ {qty*10},00",
    ]):
        doc.drawString(32, 760 - 22*i, line)
    doc.save()
    return buf.getvalue()


def import_samples(codes):
    rows = []
    for code in dict.fromkeys(codes):
        items, total, _ = parse_pdf(sample(code))
        if not items or total != sum(r["Total PDF"] for r in items):
            raise ValueError("Pedido de exemplo inconsistente")
        rows.extend(items)
    return rows


def labels(number, destination, parts):
    buf = io.BytesIO()
    doc = canvas.Canvas(buf, pagesize=(10*cm, 15*cm))
    for i, part in enumerate(parts, 1):
        doc.setFillColorRGB(.06, .14, .30)
        doc.rect(0, 355, 285, 71, fill=1, stroke=0)
        doc.setFillColorRGB(1, 1, 1)
        doc.setFont("Helvetica-Bold", 18)
        doc.drawString(18, 383, "UNICAM LOG   /   DEMO")
        doc.setFillColorRGB(.06, .14, .30)
        doc.setFont("Helvetica-Bold", 14)
        for j, line in enumerate([
            f"Cotação D{number:03}   |   Volume {i}/{len(parts)}",
            "Loja Modelo", destination, "CEP 00000-000",
            f"{sum(part.values())} peças", "SEM VALOR POSTAL",
        ]):
            doc.drawString(18, 314 - j*48, line)
        doc.showPage()
    doc.save()
    return buf.getvalue()
