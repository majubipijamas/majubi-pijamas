"""Atualiza produtos.js com os dados novos do fornecedor (gerados por coletar.js).

Uso: python3 atualizar.py <pasta-com-produtos.json-e-detalhes.json> [--fotos <pasta-temporaria>]

- tamanhos em estoque e preços: atualizados em todas as cores;
- cor que saiu do catálogo ou ficou sem estoque: sai do site (e o modelo, se ficar sem cores);
- produto novo: entra com fotos, descrição (com as regras de textos.json), informações e tabela de medidas.
Grava relatorio.json na pasta de dados, com o resumo e as descrições novas para revisar.
"""
import json,re,sys,os,io,math,collections,unicodedata,html,subprocess,datetime,concurrent.futures as cf
from PIL import Image
AQUI=os.path.dirname(os.path.abspath(__file__));SITE=os.path.dirname(AQUI)
DADOS=sys.argv[1];FOTOS=sys.argv[sys.argv.index('--fotos')+1] if '--fotos' in sys.argv else os.path.join(DADOS,'fotos')
os.makedirs(FOTOS,exist_ok=True)
D=json.load(open(os.path.join(DADOS,'detalhes.json')))
ORDEM=[str(p['id']) for p in json.load(open(os.path.join(DADOS,'produtos.json')))]
TX=json.load(open(os.path.join(AQUI,'textos.json')))
EXCLUIR={'2575','4780','4779'}           # sacolas de embalagem (só para lojista)
EXCLUIR_RX=re.compile(r'sacola|embalagem|papel craft',re.I)

JS=os.path.join(SITE,'produtos.js');s=open(JS).read()
MED=re.search(r'window.MEDIDAS=(\{.*?\});\n',s,re.S).group(1)
P=json.loads(re.search(r'window.PRODUTOS=(\[.*\]);',s,re.S).group(1))

def norm(t):
    t=unicodedata.normalize('NFKD',t.upper()).encode('ascii','ignore').decode()
    return re.sub(r'[^A-Z0-9]+',' ',t).strip()
CAT={'PIJAMAS':'Pijamas','CAMISOLAS/ROBES':'Camisolas e robes','ROUPÕES':'Roupões','ACESSÓRIOS + OP RECICLA':'Acessórios'}
LOW={'de','da','do','das','dos','e','em','com','para','pra','no','na','nos','nas','a','o','ao','s'}
def tc(t):
    t=re.sub(r'\s+',' ',t).strip(' -');w=t.lower().split(' ')
    s=' '.join(x if (i and x in LOW) else x[:1].upper()+x[1:] for i,x in enumerate(w))
    s=re.sub(r'\bOp\b','OP',s)
    return re.sub(r'\s*\b(do|da)\s+quarto\b.*$','',s,flags=re.I).strip(' -')
def clean_desc(h):
    h=html.unescape(h or '')
    h=re.sub(r'<br\s*/?>','\n',h,flags=re.I);h=re.sub(r'</p>','\n',h,flags=re.I);h=re.sub(r'<[^>]+>','',h)
    h=h.replace('\xa0',' ').replace('\r','');h=re.sub(r'[ \t]+',' ',h);h=re.sub(r'\n\s*\n+','\n\n',h)
    return regras(h)
def regras(h):
    """Regras de textos.json: tira 'do quarto pra rua', frases para lojista e menções ao fornecedor."""
    for a,b in TX['regex']: h=re.sub(a,b,h,flags=re.I)
    for a,b in TX['frases'].items(): h=h.replace(a,b)
    h=re.sub(r'[ \t]+',' ',h);h=re.sub(r' +\n','\n',h);h=re.sub(r'\n{3,}','\n\n',h)
    return h.strip()
def conserta(s):
    """Acentos que chegam quebrados do fornecedor (ex.: 'Beb¿¿')."""
    s=re.sub(r'Beb[¿\ufffd]+','Bebê',s)
    return re.sub(r'\s+',' ',re.sub(r'\bOP\b','',s)).strip(' -')   # sigla do fornecedor nos nomes de cor
def corname(s):
    s=re.sub(r'\s+',' ',conserta(s)).strip();s2=re.sub(r'^\d+\s*-?\s*','',s).strip(' -')
    s2=re.sub(r'(\s+\d{4,}(\s*E\s*\d{4,})?)+$','',s2,flags=re.I).strip(' -')
    return tc(s2) if s2 else s
TECIDOS=['viscolycra','viscose','liganete','soft touch','softh toutch','moletinho','moletom','fleece','atoalhado','plush','malha','algodão','algodao','elastano','poliéster','poliester','renda','cetim','microfibra','tricoline','flanela']
def tecido(txt):
    t=txt.lower();m=re.findall(r'\d+\s*%\s*[a-zà-ú]+(?:\s*,?\s*\d+\s*%\s*[a-zà-ú]+)*',t)
    if m: return m[0].replace(' %','%')
    found=[]
    for x in TECIDOS:
        if x in t and not any(x in y or y in x for y in found): found.append(x)
    found=[{'algodao':'algodão','softh toutch':'soft touch','poliester':'poliéster'}.get(x,x) for x in found]
    return ', '.join(dict.fromkeys(found)).capitalize() if found else ''
def medtipo(p,cat):
    if cat=='Acessórios': return ''
    t=norm(p['descricao'])
    if re.search(r'\b(INFANTIL|FILHA|FILHO|MACACAO)\b',t): return 'inf'
    if re.search(r'\b(MASCULINO|PAI)\b',t): return 'masc'
    return 'fem'
def estampa(p):
    est={x['codigo']:x['descricao'] for x in p['estampas']['conteudo']};fot=p['fotos']['conteudo']
    eid=collections.Counter(x['descricao'] for x in fot).most_common(1)[0][0] if fot else None
    if eid not in est and p.get('mostraestampas'):
        for e in p['mostraestampas'].split(','):
            if e in est: eid=e;break
    return eid,est
def tamanhos(p):
    """Tamanhos com estoque. None = a cor está sem estoque."""
    eid,_=estampa(p);gord=[x['descricao'] for x in p['grades']['conteudo']]
    linhas=[e for e in p['estoque']['conteudo'] if eid is None or e['codigodaestampa']==eid]
    if not linhas: return gord or None
    tam=[]
    for e in linhas:
        if int(e['estoque'] or 0)>0 and e['grade'] not in tam: tam.append(e['grade'])
    return sorted(tam,key=lambda x:gord.index(x) if x in gord else 99) or None
def ref(p): return re.sub(r'\s+',' ',p['referencia']).strip()
def excluido(k,p): return k in EXCLUIR or bool(EXCLUIR_RX.search(p['descricao']))

rel={'data':datetime.date.today().isoformat(),'fornecedor_itens':len(D),'removidas':[],'sem_estoque':[],'tamanhos':[],'precos':[],'novas':[],'ignorados':[]}
# 1. atualiza o que já está no site
onde={}
for p in P:
    for c in p['cores']: onde[str(c['id'])]=p
for p in P:
    manter=[]
    for c in p['cores']:
        k=str(c['id']);d=D.get(k)
        if not d: rel['removidas'].append(f"{p['nome']} — {c['nome']} (saiu do catálogo)");continue
        tam=tamanhos(d)
        if not tam: rel['sem_estoque'].append(f"{p['nome']} — {c['nome']}");continue
        if tam!=c['tam']:
            rel['tamanhos'].append(f"{p['nome']} — {c['nome']}: {', '.join(c['tam'])} → {', '.join(tam)}")
            c['tam']=tam;c['info']=[('Tamanhos: '+', '.join(tam)) if i.startswith('Tamanhos: ') else i for i in c['info']]
        c['nome']=conserta(c['nome'])
        d2=regras(c['desc'])
        if d2!=c['desc']: rel['textos']=rel.get('textos',0)+1;c['desc']=d2
        manter.append(c)
    p['cores']=manter
    cnt=collections.Counter(c['nome'] for c in manter)   # nomes repetidos ganham o número da cor da fábrica
    for c in manter:
        if cnt[c['nome']]>1: c['nome']=f"{c['nome']} ({c['ref'].split('-')[-1].strip()})"
    for c in manter:   # preço por cor: o fornecedor pode mudar o valor de uma cor só
        antes=c.get('custo',p['custo']);novo=float(D[str(c['id'])]['preco'])
        if novo>0:
            if abs(novo-antes)>0.004: rel['precos'].append(f"{p['nome']} — {c['nome']}: fornecedor R$ {antes:.2f} → R$ {novo:.2f}")
            c['custo']=novo
    if manter: p['custo']=min(c['custo'] for c in manter)
P=[p for p in P if p['cores']]

# 2. produtos novos: agrupa como na extração original (mesmo título, preço e coleção, ou ligados pelo fornecedor)
par={k:k for k in D}
def f(x):
    while par[x]!=x: par[x]=par[par[x]];x=par[x]
    return x
def u(a,b): par[f(a)]=f(b)
chave={}
for k,p in D.items():
    kk=(norm(tc(p['descricao'])),p['preco'],p['colecao'])
    if kk in chave: u(k,chave[kk])
    else: chave[kk]=k
for k,p in D.items():
    for x in (p['supervitrine'] or '').split(','):
        x=x.strip()
        if x in D and D[x]['preco']==p['preco'] and D[x]['colecao']==p['colecao']: u(k,x)
noSite={str(c['id']) for p in P for c in p['cores']}
grupos=collections.defaultdict(list)
for k in ORDEM:
    if k in D and k not in noSite and k not in onde: grupos[f(k)].append(k)
porRef={p['ref']:p for p in P}
def foto(job):
    cod,url=job;out=os.path.join(FOTOS,f'{cod}.webp')
    if os.path.exists(out): return out
    for t in range(3):
        r=subprocess.run(['curl','-sSf','--max-time','90','-o',out+'.tmp',url],capture_output=True)
        if r.returncode==0:
            try:
                im=Image.open(out+'.tmp').convert('RGB')
                if im.width>600: im=im.resize((600,round(im.height*600/im.width)),Image.LANCZOS)
                im.save(out,'WEBP',quality=68,method=5);os.remove(out+'.tmp');return out
            except Exception: pass
    return None
novasCores=[]
for g,ids in grupos.items():
    ids=[k for k in ids if not excluido(k,D[k])]
    ign=[k for k in grupos[g] if k not in ids]
    rel['ignorados']+= [f"{D[k]['descricao']} (embalagem)" for k in ign]
    if not ids: continue
    # junta a um modelo do site se algum item do mesmo grupo já está lá
    alvo=None
    for k in D:
        if f(k)==g and k in onde and onde[k]['ref'] in porRef: alvo=porRef[onde[k]['ref']];break
    p0=D[ids[0]];cat=CAT.get(p0['colecao'],p0['colecao'].title())
    if alvo is None:
        alvo={'ref':'M'+str(p0['codigo']),'modelo':re.split(r'\s*-\s*',p0['referencia'].strip())[0].strip(),'nome':tc(p0['descricao']),
              'cat':cat,'custo':float(p0['preco']),'med':medtipo(p0,cat),'cores':[],'_novo':True}
        P.append(alvo);porRef[alvo['ref']]=alvo
    for k in ids:
        d=D[k];tam=tamanhos(d)
        if not tam: continue
        eid,est=estampa(d)
        nome=corname(est[eid]) if eid in est else 'Cor '+d['referencia'].split('-')[-1].strip()
        if any(c['nome']==nome for c in alvo['cores']): nome=f"{nome} ({ref(d).split('-')[-1].strip()})"
        desc=clean_desc(d['descricaodoproduto']);m=(d.get('menu') or {}).get('conteudo') or [{}]
        info=[];tec=tecido(desc+' '+d['descricao'])
        if tec: info.append('Tecido: '+tec)
        if m[0].get('generoDesc'): info.append('Gênero: '+m[0]['generoDesc'].capitalize())
        if m[0].get('categoriaDesc'): info.append('Modelo: '+m[0]['categoriaDesc'].capitalize())
        info.append('Tamanhos: '+', '.join(tam));info.append('Referência da fábrica: '+ref(d))
        jobs=[(x['codigo'],x['arquivo']) for x in d['fotos']['conteudo']]
        with cf.ThreadPoolExecutor(8) as ex: arqs=[a for a in ex.map(foto,jobs) if a]
        if not arqs: rel['ignorados'].append(f"{d['descricao']} (sem fotos)");continue
        c={'id':d['codigo'],'custo':float(d['preco']),'nome':nome,'ref':ref(d),'titulo':tc(d['descricao']),'fotos':arqs,'tam':tam,'desc':desc,'info':info}
        alvo['cores'].append(c);novasCores.append((alvo,c))
        alvo['custo']=min(k.get('custo',alvo['custo']) for k in alvo['cores'])
        rel['novas'].append({'produto':alvo['ref'],'nome':alvo['nome'],'cor':nome,'categoria':alvo['cat'],'novo_modelo':bool(alvo.get('_novo')),'desc':desc})

# 3. folhas de fotos e miniaturas das cores novas
W,H=600,900
def livre(pref,ext=''):
    k=0
    while os.path.exists(os.path.join(SITE,f'{pref}{k}{ext}.webp')): k+=1
    return k
porProd=collections.defaultdict(list)
for p,c in novasCores: porProd[p['ref']].append(c)
for r,cs in porProd.items():
    fot=[a for c in cs for a in c['fotos']];onde_f={}
    for i0 in range(0,len(fot),40):
        ch=fot[i0:i0+40];k=livre(f's/{r}_');cols=min(5,len(ch));rows=math.ceil(len(ch)/cols)
        sh=Image.new('RGB',(cols*W,rows*H),'white')
        for i,a in enumerate(ch):
            im=Image.open(a).convert('RGB')
            if im.size!=(W,H): im=im.resize((W,round(im.height*W/im.width))).crop((0,0,W,H)) if im.height*W/im.width>=H else Image.new('RGB',(W,H),'white')
            sh.paste(im,((i%cols)*W,(i//cols)*H));onde_f[a]=f"s/{r}_{k}.webp|{i}|{cols}|{rows}"
        sh.save(os.path.join(SITE,f's/{r}_{k}.webp'),'WEBP',quality=66,method=4)
    for c in cs: c['fotos']=[onde_f[a] for a in c['fotos']]
TW,TH,TC=300,450,6
for i0 in range(0,len(novasCores),30):
    ch=novasCores[i0:i0+30];k=livre('t/');cols=min(TC,len(ch));rows=math.ceil(len(ch)/cols)
    sh=Image.new('RGB',(cols*TW,rows*TH),'white')
    for i,(p,c) in enumerate(ch):
        arq,idx,sc,_=c['fotos'][0].split('|');idx,sc=int(idx),int(sc)
        im=Image.open(os.path.join(SITE,arq)).crop(((idx%sc)*W,(idx//sc)*H,(idx%sc)*W+W,(idx//sc)*H+H)).resize((TW,TH),Image.LANCZOS)
        sh.paste(im,((i%cols)*TW,(i//cols)*TH));c['capa']=f"t/{k}.webp|{i}|{cols}|{rows}"
    sh.save(os.path.join(SITE,f't/{k}.webp'),'WEBP',quality=70,method=4)

for p in P: p.pop('_novo',None)
ordem=['Pijamas','Camisolas e robes','Roupões','Acessórios']
P.sort(key=lambda p:ordem.index(p['cat']) if p['cat'] in ordem else 9)
hoje=datetime.date.today().strftime('%d/%m/%Y')
js=(f'/* Catálogo do fornecedor, atualizado em {hoje}. custo = valor do fornecedor; o site mostra custo × marcação.\n'
    '   fotos: "arquivo|posição|colunas|linhas" (várias fotos por arquivo). */\nwindow.MEDIDAS='+MED+';\nwindow.PRODUTOS=[\n'
    +',\n'.join(json.dumps(p,ensure_ascii=False,separators=(',',':')) for p in P)+'\n];\n')
open(JS,'w').write(js)
kw=re.compile(r'estoque|client|revend|\bOP\b|vend|ticket|tiket|lojist|sua loja|neg[oó]cio|oficina do pijama|quarto\s+\w+\s+rua',re.I)
rel['revisar']=sorted({x.strip() for p in P for c in p['cores'] for x in re.split(r'(?<=[.!?])\s+|\n+',c['desc']) if kw.search(x)})
rel['site']={'modelos':len(P),'cores':sum(len(p['cores']) for p in P),'por_categoria':dict(collections.Counter(p['cat'] for p in P))}
json.dump(rel,open(os.path.join(DADOS,'relatorio.json'),'w'),ensure_ascii=False,indent=1)
print(json.dumps({k:(len(v) if isinstance(v,list) else v) for k,v in rel.items()},ensure_ascii=False))
