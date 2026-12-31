from pathlib import Path
import sys,json,hashlib,io,zipfile,argparse
from PIL import Image
p=argparse.ArgumentParser();p.add_argument('--out',type=Path,required=True);args=p.parse_args()
w=Path('picon-new-style-bulk');P=args.out;P.mkdir(exist_ok=True); t=w/'warder-master-geometry/templates'
sys.path.insert(0,str(w.resolve()));import render as R
seed=json.loads((w/'expected/gallery.json').read_bytes());doc=json.loads(Path('source-gallery-v1.json').read_bytes());mem=json.loads((w/'render-membership.json').read_text());groups=json.loads((w/'render-groups.json').read_text())
assert seed['source_gallery_sha256']==R.sha(Path('source-gallery-v1.json').read_bytes()) and seed['source_catalogue_sha256']==R.sha(Path('v3.json').read_bytes())==doc['catalogue_sha256']
assert seed['master_sha256']==R.sha((t.parent/'manifest.json').read_bytes())
assert len(doc['items'])==len(seed['items'])==8 and [(r['selector'],r['name']) for r in doc['items']]==[(r['selector'],r['name']) for r in seed['items']]
masters={p.stem:Image.open(p).convert('RGBA') for p in t.glob('*.png')};assert len(masters)==36
def key(n):
 a=n.replace('-','_')
 if a.startswith('original_'):a=a.removeprefix('original_')
 if a=='mirror':return 'mirror_glass'
 if a.startswith('glass_mirror_'):return a.replace('glass_mirror_','glass_mirror_glass_',1)
 return a
pages={key(n):[] for n in masters}
with zipfile.ZipFile(R.transport) as z:
 for record in seed['items']:
  sel,ref=record['selector'],record['name'];g=groups[mem[sel][ref]]
  b=(R.R/(g['source']+'.png')).read_bytes();assert R.sha(b)==g['source'];raw=Image.open(io.BytesIO(b)).convert('RGBA')
  black,ub=R.logo_for(raw,b,'black',g['layers']['black'],z);white,uw=R.logo_for(raw,b,'white',g['layers']['white'],z);mir,um=R.logo_for(raw,b,'mirror_glass',g['layers']['mirror_glass'],z)
  for n,m in masters.items():
   film=n.startswith('freeze-frame-');ice=n.startswith('ice-')
   if n=='original-transparent':im=raw
   elif 'mirror' in n:im=Image.alpha_composite(m,R.reflection(mir,164 if film else 182 if ice else 192,um));im.putalpha(m.getchannel('A'))
   else:
    size=(164,98) if film else (182,93) if ice else (192,104)
    if 'transparent' in n:layer=R.center(raw,size)
    elif 'white' in n:layer=R.center(white,size,uw)
    else:layer=R.center(black,size,ub)
    im=Image.alpha_composite(m,layer)
    if 'transparent' not in n:im.putalpha(m.getchannel('A'))
   im=im.resize((140,84),Image.Resampling.LANCZOS);b=R.encoded(im);h=R.sha(b)
   assert record['variants'][key(n)]=={'sha256':h,'bytes':len(b)} and len(b)<=40*1024,(sel,ref,key(n))
   pages[key(n)].append(b)
receipt={'format':'warder-gallery-v2-local-seed',**{k:v for k,v in seed.items() if k!='format'},'pages':{}}
for style,images in sorted(pages.items()):
 path=P/(style+'.zip')
 with zipfile.ZipFile(path,'w',zipfile.ZIP_STORED) as z:
  for i,b in enumerate(images):
   info=zipfile.ZipInfo(str(i)+'.png',(1980,1,1,0,0,0));info.external_attr=0o100644<<16;z.writestr(info,b)
 with zipfile.ZipFile(path) as z:assert z.testzip() is None and z.namelist()==[str(i)+'.png' for i in range(8)] and all(z.read(str(i)+'.png')==b for i,b in enumerate(images))
 receipt['pages'][style]={'sha256':R.sha(path.read_bytes()),'bytes':path.stat().st_size}
(P/'gallery.json').write_text(json.dumps(receipt,sort_keys=True,separators=(',',':')))
print('GALLERY EXACT',len(pages),sum(map(len,pages.values())),flush=True)
