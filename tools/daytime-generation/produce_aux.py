from pathlib import Path
import sys,io,zipfile,hashlib,json,collections,numpy as np
from PIL import Image,ImageOps
import argparse
p=argparse.ArgumentParser();p.add_argument('--kind',choices=('aux','weather','cam'),required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--style');args=p.parse_args()
W=Path('picon-new-style-bulk');P=W;T=W/'warder-master-geometry/templates';S=W/'aux-source';O=args.out;O.mkdir(exist_ok=True)
sys.path.insert(0,str(P.resolve()));import aux_layers as A
from cam_contrast import white as cam_white
sys.path.insert(0,str(W.resolve()));import ancillary_render as R
sha=lambda b:hashlib.sha256(b).hexdigest()
M=json.loads((T.parent/'manifest.json').read_text())
styles=sorted(p.stem for p in T.glob('*.png') if p.stem.startswith(('glass-transparent-','freeze-frame-','ice-')));assert len(styles)==14
for s in styles:assert sha((T/(s+'.png')).read_bytes())==M['templates'][s+'.png']
if args.style:
 assert args.style in styles;styles=[args.style]
tpl={s:Image.open(T/(s+'.png')).convert('RGBA') for s in styles}
def frame(s,size):return tpl[s] if size==(220,132) else tpl[s].resize(size,Image.Resampling.LANCZOS)
def fit(im,limit):
 bb=im.getchannel('A').getbbox()
 if not bb:return Image.new('RGBA',(1,1))
 im=im.crop(bb);im.thumbnail(limit,Image.Resampling.LANCZOS);return im
def encode(im):
 b=io.BytesIO();im.save(b,'PNG',compress_level=3);return b.getvalue()
def zinfo(n):
 i=zipfile.ZipInfo(n,(1980,1,1,0,0,0));i.external_attr=0o100644<<16;return i
def pack(group,s,items):
 target=O/f'{group}--{s}.zip';tmp=target.with_suffix('.tmp');idx={}
 with zipfile.ZipFile(tmp,'w',zipfile.ZIP_STORED) as z:
  for n,im in items:
   b=encode(im);z.writestr(zinfo(n),b);idx[n]=sha(b)
 with zipfile.ZipFile(tmp) as z:
  assert z.testzip() is None and len(z.namelist())==len(idx)
  for n,h in idx.items():assert sha(z.read(n))==h
 tmp.replace(target)
 return {'group':group,'style':s,'count':len(idx),'bytes':target.stat().st_size,'sha256':hashlib.file_digest(target.open('rb'),'sha256').hexdigest(),'file':target.name,'index_sha256':sha(json.dumps(idx,sort_keys=True,separators=(',',':')).encode())}
records=[]
def save(r):
 records.append(r);print(r['group'],r['style'],r['count'],r['bytes'],flush=True)
def aux(group,expected,root):
 q=A.sources(group);names=sorted(set.union(*map(set,q.values())));assert len(names)==expected,(group,len(names))
 layers={}
 for name in names:
  transparent=A.rgba(q['transparent'][name]) if name in q['transparent'] else None
  # Exact original raw source preferred. When absent, use prior approved matte
  # reconstruction from digest-pinned black/white source pair, never flattened old frame.
  if group=='piconCam':
   b=transparent.copy();w=cam_white(transparent,name)
   if name=='OScam-fs8.png':b=A.special_layer(group,name,'black',(150,90));w=A.special_layer(group,name,'white',(150,90))
  else:b=A.layer_for(group,name,'black',q);w=A.layer_for(group,name,'white',q)
  if transparent is None:transparent=b.copy()
  if group=='piconProv' and name=='DGB3.png':transparent=A.special_layer(group,name,'black',(220,132))
  if group=='piconCam' and name=='OScam-fs8.png':transparent=A.special_layer(group,name,'black',(150,90))
  if group=='piconProv' and name=='1 Cent.png':transparent=b.copy()
  for a in (transparent,b,w):assert a.getchannel('A').getbbox(),(group,name)
  layers[name]=(transparent,b,w)
 for s in styles:
  film=s.startswith('freeze-frame-');ice=s.startswith('ice-');is_mirror=s.endswith('-mirror')
  size=(150,90) if group=='piconCam' and not is_mirror else (220,132)
  bg=frame(s,size)
  def images():
   for name,(t,b,w) in layers.items():
    source=t if 'transparent' in s else w if s.endswith('-white') else b
    if is_mirror:
     src=fit(source,(164 if film else 182,57));layer=R.reflection(src,164 if film else 182)
    else:
     limit=(164,98) if film else (182,93) if ice else (192,104)
     ratio=size[0]/220;limit=tuple(round(x*ratio) for x in limit);part=fit(source,limit)
     layer=Image.new('RGBA',size);layer.alpha_composite(part,((size[0]-part.width)//2,(size[1]-part.height)//2))
    im=Image.alpha_composite(bg,layer)
    if 'transparent' not in s:im.putalpha(bg.getchannel('A'))
    yield root+'/'+name,im
  save(pack(group,s,images()))
if args.kind in ('aux','cam'):
 for g,n in ([('piconCam',48)] if args.kind=='cam' else [('piconCam',48),('piconSat',269),('piconProv',1494)]):aux(g,n,g)
# Weather cards retain native 150x90 and reserved untouched temperature zone.
if args.kind=='weather':
 weather={}
 with zipfile.ZipFile(S/'weather-transparent-signed.zip') as z:
  weather['static']=[(Path(n).name,Image.open(io.BytesIO(z.read(n))).convert('RGBA')) for n in sorted(z.namelist()) if n.endswith('.png')]
 with zipfile.ZipFile(S/'Warder-Weather-Motion.zip') as z:
  weather['animated']=[('/'.join(n.split('/')[-2:]),Image.open(io.BytesIO(z.read(n))).convert('RGBA')) for n in sorted(z.namelist()) if n.startswith('warderWeatherMotion/weather-motion-v2/') and n.endswith('.png')]
 assert len(weather['static'])==48 and len(weather['animated'])==833
 assert collections.Counter(n.split('/')[0] for n,a in weather['animated'])=={**{str(n):64 for n in (3,4,11,12,13,20,26,29,30,31,32,33,34)},'3200':1}
 for s in styles:
  film=s.startswith('freeze-frame-');mir=s.endswith('-mirror');bg=frame(s,(150,90))
  for kind,srcs in weather.items():
   def images():
    for n,source in srcs:
     layer=Image.new('RGBA',(150,90))
     if mir:
      part=source.resize((36 if film else 40,36 if film else 40),Image.Resampling.LANCZOS) if kind=='animated' else fit(source,(60 if film else 76,36))
      x=106-part.width//2;y=round(22.5-part.height/2);layer.alpha_composite(part,(x,y))
      ref=ImageOps.flip(part);alpha=np.array(ref.getchannel('A'),dtype=float)*np.linspace(.96,.60,part.height)[:,None];ref.putalpha(Image.fromarray(np.rint(alpha).astype('uint8'),'L'));layer.alpha_composite(ref,(x,90-y-part.height))
     else:
      if kind=='animated':
       side=64 if film else 82;part=source.resize((side,side),Image.Resampling.LANCZOS)
      else:part=fit(source,(62 if film else 76,76))
      pos=(106-part.width//2,45-part.height//2)
      layer.alpha_composite(part,pos)
     assert layer.getchannel('A').crop((0,0,65,90)).getbbox() is None
     im=Image.alpha_composite(bg,layer)
     if 'transparent' not in s:im.putalpha(bg.getchannel('A'))
     assert im.crop((0,0,65,90)).tobytes()==bg.crop((0,0,65,90)).tobytes()
     yield n,im
   save(pack('weather-'+kind,s,images()))
expected=json.loads((W/'expected/aux.json').read_bytes())
assert expected['master_manifest_sha256']==sha((T.parent/'manifest.json').read_bytes())
lookup={(r['group'],r['style']):r for r in expected['packages']}
assert records and all(lookup[(r['group'],r['style'])]==r for r in records),[(r['group'],r['style']) for r in records if lookup[(r['group'],r['style'])]!=r]
assert len(records)==len(styles)*({'cam':1,'aux':3,'weather':2}[args.kind])
(O/(args.kind+'.json')).write_text(json.dumps({'format':'warder-aux-v2-verified-draft','master_manifest_sha256':expected['master_manifest_sha256'],'packages':records},sort_keys=True,separators=(',',':')))
