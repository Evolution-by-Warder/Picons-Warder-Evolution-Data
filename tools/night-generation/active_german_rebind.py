"""Owner-reviewed exact five-station German SAT rebind, no other references touched."""
from pathlib import Path
import base64,copy,hashlib,io,json
from PIL import Image,ImageOps
import numpy as np
def J(v):return json.dumps(v,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()
def sha(b):return hashlib.sha256(b).hexdigest()
def need(x,m):
 if not x:raise ValueError(m)
def decode(row,size):
 b=base64.b64decode(row['base64'],validate=True);need(len(b)==row['bytes'] and sha(b)==row['sha256'],'German source pin')
 i=Image.open(io.BytesIO(b));i.load();need(i.format=='PNG' and i.size==size and i.convert('RGBA').getchannel('A').getbbox(),'German source shape');return b
def image(b):return Image.open(io.BytesIO(b)).convert('RGBA')
def encode(im):
 b=io.BytesIO();im.save(b,'PNG',compress_level=3);return b.getvalue()
def fit(im,maxsize):
 im=im.crop(im.getchannel('A').getbbox());scale=min(1.,maxsize[0]/im.width,maxsize[1]/im.height)
 size=(max(1,round(im.width*scale)),max(1,round(im.height*scale)))
 if size!=im.size:im=im.resize(size,Image.Resampling.LANCZOS)
 return im.crop(im.getchannel('A').getbbox())
def full(station,style,base,ledger):
 raw=decode(ledger['sources'][station]['raw']['220x132'],(220,132));a=image(raw)
 if style=='transparent':return raw
 film=style.startswith('freeze_frame_');ice=style.startswith('ice_');mirror='mirror' in style
 if 'white' not in style and 'transparent' not in style or mirror:
  a=image(decode(ledger['sources'][station]['dark_raw']['220x132'],(220,132)))
 layer=Image.new('RGBA',(220,132))
 if mirror:
  art=fit(a,(164 if film else 182 if ice else 192,57));x=(220-art.width+1)//2;layer.alpha_composite(art,(x,64-art.height));refl=ImageOps.flip(art);alpha=np.array(refl.getchannel('A'),dtype=float);alpha*=np.linspace(.96,.60,refl.height)[:,None];refl.putalpha(Image.fromarray(np.rint(alpha).astype('uint8'),'L'));layer.alpha_composite(refl,(x,68))
 else:
  limit=(164,98) if film else (182,93) if ice else (192,104)
  art=fit(a,limit);layer.alpha_composite(art,((220-art.width+1)//2,(132-art.height+1)//2))
 out=Image.alpha_composite(base,layer)
 if 'transparent' not in style:out.putalpha(base.getchannel('A'))
 return encode(out)
def build(station,size,style,base,ledger):
 dim=tuple(map(int,size.split('x')))
 if size in ('220x132','96x64'):
  b=full(station,style,base,ledger)
  if size=='96x64':
   a=image(b);a.thumbnail((96,64),Image.Resampling.LANCZOS);need(a.size==(96,58),'German OLED ratio');c=Image.new('RGBA',dim);c.alpha_composite(a,(0,3));b=encode(c)
 else:
  need(style in ('black','white','transparent'),'native classic family')
  s=ledger['sources'][station];raw=decode(s['raw'][size],dim)
  if style=='transparent':b=raw
  else:
   if style=='black':raw=decode(s['dark_raw'][size],dim)
   a=image(raw);a=a.crop(a.getchannel('A').getbbox());a.thumbnail((max(1,round(dim[0]*192/220)),max(1,round(dim[1]*104/132))),Image.Resampling.LANCZOS)
   o=base.copy();o.alpha_composite(a,((dim[0]-a.width+1)//2,(dim[1]-a.height+1)//2));o.putalpha(base.getchannel('A'));b=encode(o)
 pin=ledger['rendered'][size][style][station];need(len(b)==pin['bytes'] and sha(b)==pin['sha256'],'German rendered output pin '+station+' '+size+' '+style)
 return b
def bysource(g,ledger):
 for station,r in ledger['sources'].items():
  if g.get('source')==r['raw']['220x132']['sha256']:return station
 return None
def apply(groups,mem,ledger,prior,rawdir):
 need(sha(J(mem))==prior['new_membership_sha256'],'German rebind must follow Sabhah/MBC')
 expected={}
 for key,row in ledger['membership'].items():
  size,sel,part=key.split('/')
  if size=='220x132':
   expected.update({(sel,n):p for n,p in row['replacements'].items()})
 refs=set(ledger['exact_references'])
 actual={(sel,n) for sel,m in mem.items() for n in m if n in refs};need(actual==set(expected),'German exact logical selector membership changed')
 g=dict(groups);new=copy.deepcopy(mem)
 for (sel,n),p in expected.items():
  b=decode(ledger['sources'][p['station']]['raw']['220x132'],(220,132));h=sha(b);need(h==p['new_sha256'],'German exact replacement source')
  old=groups[mem[sel][n]]['source'];need(old in (p['old_sha256'],h),'German prior exact source differs')
  value={'source':h,'layers':{x:'raw' for x in ('black','white','mirror_glass')}};k=sha(J(value));need(k not in g or g[k]==value,'German group collision');g[k]=value;new[sel][n]=k
  f=Path(rawdir)/(h+'.png');need(not f.exists() or f.read_bytes()==b,'German source conflict')
  if not f.exists():f.write_bytes(b)
 need(set(new)==set(mem) and all(set(new[s])==set(m) and all(new[s][n]==m[n] for n in m if (s,n) not in expected) for s,m in mem.items()),'German recipe collateral')
 return g,new,{'old_membership_sha256':sha(J(mem)),'new_membership_sha256':sha(J(new)),'pairs':len(expected),'source_indices':{sel:sha(J({n:g[k]['source'] for n,k in new[sel].items()})) for sel,_ in expected}}
def native(selector,size,style,ledger,raw,prev,base):
 targets={}
 for key,row in ledger['membership'].items():
  res,sel,_=key.split('/')
  if (res,sel)==(size,selector):targets.update(row['replacements'])
 actual=set(ledger['exact_references'])&set(raw);need(actual==set(targets),'German native exact membership differs')
 need(set(targets)<=set(prev),'German requested native family is missing exact target')
 out={}
 for n,p in targets.items():
  need(sha(raw[n]) in (p['old_sha256'],p['new_sha256']),'German native prior source differs')
  out[n]=build(p['station'],size,style,base,ledger)
 return out
