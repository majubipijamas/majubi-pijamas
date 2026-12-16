// Entra no catálogo do fornecedor com o celular da loja e baixa a lista e os detalhes de todos os produtos.
// Uso: node coletar.js <pasta-de-saida>
const {chromium}=require('playwright');const fs=require('fs');const path=require('path');
// O celular de login e a chave do fornecedor não ficam no repositório (que é público):
// vêm das variáveis MAJUBI_CELULAR e MAJUBI_TOKEN, informadas por quem roda a atualização.
const CEL=process.env.MAJUBI_CELULAR,TOKEN=process.env.MAJUBI_TOKEN;
if(!CEL||!TOKEN){console.error('defina MAJUBI_CELULAR e MAJUBI_TOKEN');process.exit(2)}
const RASTREIO='.BR55'+CEL;
const OUT=process.argv[2];if(!OUT){console.error('informe a pasta de saída');process.exit(2)}
fs.mkdirSync(OUT,{recursive:true});
(async()=>{
 const opt={};if(process.env.HTTPS_PROXY){const u=new URL(process.env.HTTPS_PROXY);opt.proxy={server:`${u.protocol}//${u.host}`}}
 const b=await chromium.launch(opt);
 const c=await b.newContext({ignoreHTTPSErrors:true,viewport:{width:1280,height:900}});
 await c.route(/googletagmanager|facebook|youtube|vimeo|translate\.google/,r=>r.abort());
 const pg=await c.newPage();
 await pg.goto('https://loja.oficinadopijama.com.br/catalogo',{waitUntil:'networkidle',timeout:90000}).catch(()=>{});
 await pg.mouse.click(640,230);await pg.keyboard.type(CEL,{delay:40});
 await pg.mouse.click(640,305);await pg.waitForTimeout(8000);
 const get=(p,q)=>pg.evaluate(([p,q])=>new Promise(res=>$.get(p,q,d=>res(typeof d==='string'?d:JSON.stringify(d))).fail(e=>res('FAIL '+e.status))),[p,q]);
 const all=[];
 for(let p=1;p<=40;p++){
  let t='';for(let k=0;k<4;k++){t=await get('/api/v2/produtos/catalogo',{pagina:p,limit:48,rastreio:RASTREIO});let ok=false;try{ok=!t.startsWith('FAIL')&&Array.isArray(JSON.parse(t).produtos)}catch(e){}if(ok)break;await pg.waitForTimeout(5000*(k+1))}
  if(t.startsWith('FAIL')||!t.includes('"produtos"'))throw new Error('catálogo página '+p+': '+t.slice(0,200));
  const r=JSON.parse(t);all.push(...r.produtos);console.log('página',p,r.produtos.length);
  if(r.produtos.length<48)break;
 }
 if(all.length<100)throw new Error('poucos produtos no catálogo ('+all.length+'): o login pode ter falhado');
 fs.writeFileSync(path.join(OUT,'produtos.json'),JSON.stringify(all));
 const ids=all.map(p=>p.id);
 const det=await pg.evaluate(async([ids,TOKEN])=>{
  const o={};let i=0;
  const one=id=>new Promise(r=>$.get('/json/',{token:TOKEN,id,tag:'',origem:'catalogo'},d=>r(d)).fail(()=>r(null)));
  async function w(){while(i<ids.length){const id=ids[i++];for(let t=0;t<3&&!o[id];t++){const d=await one(id);try{o[id]=JSON.parse(typeof d==='string'?d:JSON.stringify(d)).produtos.conteudo[0]}catch(e){}}}}
  await Promise.all([w(),w(),w(),w(),w(),w()]);return o;
 },[ids,TOKEN]);
 const falt=ids.filter(i=>!det[i]);
 fs.writeFileSync(path.join(OUT,'detalhes.json'),JSON.stringify(det));
 console.log('detalhes',Object.keys(det).length,'de',ids.length,falt.length?'faltando: '+falt.join(','):'');
 await b.close();
 if(falt.length>ids.length*0.05)process.exit(3);
})().catch(e=>{console.error('ERRO',e.message);process.exit(1)});
