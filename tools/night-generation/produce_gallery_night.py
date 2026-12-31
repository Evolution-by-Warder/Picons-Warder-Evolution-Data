import sys, pathlib,json,hashlib,zipfile,io
from PIL import Image,ImageDraw
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
sys.path.insert(0,'picon-new-style-bulk/release');import produce_style as p
out=pathlib.Path('gallery-candidate');out.mkdir(exist_ok=True);pub=bytes.fromhex('6d122b2dc72c25e266804afca50274d43ca6f15d7dfe51c95f7cfe0aeb090bc7');J=p.J
srcs=[pathlib.Path('current-gallery-v1.json'),pathlib.Path('previous-recent-gallery-v1.json')];records=[];seen={s:set() for s in p.STYLES};pages={s:[] for s in p.STYLES};bases={s:Image.open(p.masters[s]).convert('RGBA') for s in p.STYLES}
with zipfile.ZipFile(p.R.transport) as z:
 for source in srcs:
  raw=source.read_bytes();assert p.R.sha(raw) in ('06fa7147ef0e27a5c8ed11307a7919e9c4ca89005208d8a557b1cf24a62cc92a','76d58615effc995b54ff9409679df18058de7436c8571d59528b31121019e77c');d=json.loads(raw)
  for x in d['items']:
   selector,name=x['selector'],x['name'];g=p.groups[p.mem[selector][name]];imgs={};variants={};orig={}
   for s in p.STYLES:
    img=p.png_for(g,s,bases[s],z);orig[s]={'sha256':p.R.sha(img),'bytes':len(img)};b=p.R.encoded(Image.open(io.BytesIO(img)).convert('RGBA').resize((140,84),Image.Resampling.LANCZOS));assert len(b)<=40*1024;imgs[s]=b;variants[s]={'sha256':p.R.sha(b),'bytes':len(b)}
   if any(v['sha256'] in seen[s] for s,v in variants.items()):continue
   for s,v in variants.items():seen[s].add(v['sha256']);pages[s].append(imgs[s])
   records.append({'name':name,'selector':selector,'variants':variants,'full_png':orig,'source_gallery_sha256':p.R.sha(raw)})
   if len(records)==8:break
  if len(records)==8:break
assert len(records)==8 and all(len(x)==8 for x in seen.values())
receipts={}
for s,bs in pages.items():
 path=out/(s+'.zip')
 with zipfile.ZipFile(path,'w',zipfile.ZIP_STORED) as z:
  for i,b in enumerate(bs):z.writestr(p.info(str(i)+'.png'),b)
 with zipfile.ZipFile(path) as z:assert z.testzip() is None and len(z.namelist())==8 and len({p.R.sha(z.read(n)) for n in z.namelist()})==8
 receipts[s]={'sha256':p.R.sha(path.read_bytes()),'bytes':path.stat().st_size}
(out/'receipt.json').write_bytes(J({'format':'warder-night-gallery-staged-pages-v1','master_sha256':p.scope['master_manifest_sha256'],'items':records,'pages':receipts,'publication':'unbound-staged-until-new-v3-v1-available'}));print([(x['selector'],x['name']) for x in records],len(receipts),sum(x['bytes'] for x in receipts.values()))
