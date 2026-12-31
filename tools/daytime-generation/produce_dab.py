from pathlib import Path
import sys,io,zipfile,hashlib,json,numpy as np
from PIL import Image
import argparse
p=argparse.ArgumentParser();p.add_argument('--out',type=Path,required=True);p.add_argument('--style');args=p.parse_args()
w=Path('picon-new-style-bulk');P=w/'dab-new';O=args.out;O.mkdir(exist_ok=True);S=w/'aux-source';T=w/'warder-master-geometry/templates'
sys.path.insert(0,str(w.resolve()));import aux_layers as A
sys.path.insert(0,str(w.resolve()));import ancillary_render as R
sha=R.sha
v=json.loads(Path('v3.json').read_text());data={}
for f,r in v['dab'].items():
 z=S/f'dab-{f}.zip';assert sha(z.read_bytes())==r['sha256']
 with zipfile.ZipFile(z) as q:
  assert set(q.namelist())==set(r['files']) and len(q.namelist())==426
  data[f]={n:q.read(n) for n in q.namelist()}
  assert all(sha(b)==r['files'][n] for n,b in data[f].items())
refs=sorted(data['transparent']);assert all(set(refs)==set(d) for d in data.values())
masters={p.stem:Image.open(p).convert('RGBA') for p in T.glob('*.png') if not p.stem.startswith('original-')};assert len(masters)==32
def style(n):
 a=n.replace('-','_')
 if a.startswith('glass_mirror_'):a=a.replace('glass_mirror_','glass_mirror_glass_',1)
 return a
groups={};mem={}
for n in refs:
 key=tuple(sha(data[k][n]) for k in ('transparent','black','white','mirror_glass'));mem[n]=key
 if key not in groups:
  raw=A.rgba(data['transparent'][n]);b=A.recover(data['black'][n],'black',data['white'][n]);ww=A.recover(data['white'][n],'white',data['black'][n])
  assert all(a.getchannel('A').getbbox() for a in (raw,b,ww)),n
  groups[key]=(raw,b,ww)
records=[];J=lambda v:json.dumps(v,sort_keys=True,separators=(',',':')).encode()
for name,base in sorted(masters.items()):
 if args.style and style(name)!=args.style:continue
 film=name.startswith('freeze-frame-');ice=name.startswith('ice-');is_mirror='mirror' in name
 limit=(164,98) if film else (182,93) if ice else (192,104)
 cached={}
 for k,(raw,b,ww) in groups.items():
  if is_mirror:layer=R.reflection(b,164 if film else 182 if ice else 192)
  else:layer=R.center(raw if 'transparent' in name else ww if 'white' in name else b,limit)
  im=Image.alpha_composite(base,layer)
  if 'transparent' not in name:im.putalpha(base.getchannel('A'))
  cached[k]=R.encoded(im)
 nstyle=style(name);target=O/(nstyle+'.zip');idx={}
 with zipfile.ZipFile(target,'w',zipfile.ZIP_STORED) as z:
  for ref,k in mem.items():
   b=cached[k];info=zipfile.ZipInfo(ref,(1980,1,1,0,0,0));info.external_attr=0o100644<<16;z.writestr(info,b);idx[ref]=sha(b)
 with zipfile.ZipFile(target) as z:
  assert z.testzip() is None and len(z.namelist())==426 and all(sha(z.read(n))==h for n,h in idx.items())
 records.append({'style':nstyle,'file':target.name,'sha256':hashlib.file_digest(target.open('rb'),'sha256').hexdigest(),'bytes':target.stat().st_size,'count':426,'resolution':'220x132','files':idx})
 print(nstyle,len(idx),target.stat().st_size,flush=True)
expected=json.loads((w/'expected/dab.json').read_bytes());lookup={r['style']:r for r in expected['packages']}
assert expected['source_catalogue_sha256']==sha(Path('v3.json').read_bytes()) and expected['master_sha256']==sha((T.parent/'manifest.json').read_bytes())
for r in records:
 compact={k:v for k,v in r.items() if k!='files'};compact['index_sha256']=sha(J(r['files']))
 assert compact==lookup[r['style']],r['style']
assert len(records)==(1 if args.style else 32)
(O/'dab.json').write_bytes(J({'format':'warder-dab-frames-v2-candidate','source_catalogue_sha256':expected['source_catalogue_sha256'],'source_ref_count':426,'master_sha256':expected['master_sha256'],'packages':records}))
