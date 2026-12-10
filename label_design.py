import io,re
from reportlab.pdfgen import canvas
from reportlab.lib.units import cm
from reportlab.lib.utils import simpleSplit
from reportlab.pdfbase.pdfmetrics import stringWidth

def label_pdf(name,address,doc,phone,carrier,nf,volumes,city=''):
    W,H=10*cm,15*cm; b=io.BytesIO(); c=canvas.Canvas(b,pagesize=(W,H)); x=10; w=W-20
    carriers=[v.strip() for v in re.split(r'[|;\n]',carrier or '') if v.strip()]
    if len(carriers)>2: raise ValueError('Informe até duas transportadoras, separadas por ponto e vírgula.')
    def box(y,h,black=False):
        c.setFillColorRGB(*( (0,0,0) if black else (1,1,1))); c.roundRect(x,y,w,h,7,fill=1,stroke=1)
    def center(t,y,size,width=w-12,white=False,cx=W/2):
        while size>6 and stringWidth(t,'Helvetica-Bold',size)>width: size-=.5
        if stringWidth(t,'Helvetica-Bold',size)>width: raise ValueError('Texto muito longo para etiqueta.')
        c.setFillColorRGB(*((1,1,1) if white else (0,0,0))); c.setFont('Helvetica-Bold',size); c.drawCentredString(cx,y,t)
    for i in range(int(volumes)):
        c.setStrokeColorRGB(0,0,0); c.setLineWidth(1.4); c.roundRect(3,3,W-6,H-6,9,stroke=1,fill=0)
        box(H-48,35,True); center('DESTINATÁRIO',H-36,22,white=True)
        fields=[('Nome',name),('CPF/CNPJ',doc),('Endereço',address),('Telefone',phone)]
        for size in (13,12,11,10,9,8):
            lines=[line for title,value in fields if value for line in simpleSplit(title+': '+str(value),'Helvetica-Bold',size,w-10)]
            if all(stringWidth(line,'Helvetica-Bold',size)<=w-10 for line in lines) and len(lines)*(size+3)<=116: break
        else: raise ValueError('Dados do destinatário muito longos para a etiqueta.')
        y=H-65; c.setFillColorRGB(0,0,0); c.setFont('Helvetica-Bold',size)
        for line in lines: c.drawString(x+4,y,line); y-=size+3
        if nf:
            box(160,65); center(city or 'CIDADE / UF',185,22)
            box(75,76); center('NOTA FISCAL',124,21); center('Nº '+str(nf),91,30)
        else:
            box(75,150); center(city or 'CIDADE / UF',143,28)
        center('TRANSPORTADORAS DE ENVIO' if len(carriers)==2 else 'TRANSPORTADORA DE ENVIO',60,12)
        names=carriers or ['A DEFINIR']; gap=5; bw=(w-gap*(len(names)-1))/len(names)
        for j,t in enumerate(names):
            bx=x+j*(bw+gap); c.setFillColorRGB(0,0,0); c.roundRect(bx,19,bw,33,6,fill=1,stroke=0); center(t.upper(),30,20,bw-8,True,bx+bw/2)
        center(f'VOLUME {i+1}/{volumes}',8,7); c.showPage()
    c.save(); return b.getvalue()
