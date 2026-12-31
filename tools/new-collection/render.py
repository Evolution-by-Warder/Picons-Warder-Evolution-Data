from pathlib import Path
import json,hashlib,zipfile,io,sys,collections,concurrent.futures,os,time
from PIL import Image,ImageOps
import numpy as np
W=Path('picon-new-style-bulk');R=W/'raw';O=W/'rendered';O.mkdir(exist_ok=True)
sys.path.insert(0,str(W/'recipe'));import delta_layer as D
sha=lambda b:hashlib.sha256(b).hexdigest()
F=('black','white','mirror_glass')
STYLE=['mirror_gold','mirror_sapphire','mirror_ruby','mirror_emerald','mirror_silver','mirror_diamond','freeze_frame_dark','freeze_frame_white','freeze_frame_mirror','freeze_frame_transparent','ice_dark','ice_white','ice_mirror','ice_transparent']
# ICE mirror uses the very same approved dark ice backing; only authentic reflection differs.
if not (W/'templates/ice_mirror.png').exists():Image.open(W/'templates/ice_dark.png').save(W/'templates/ice_mirror.png')
T={s:Image.open(W/'templates'/(s+'.png')).convert('RGBA') for s in STYLE}
assert set(T)==set(STYLE) and all(t.size==(220,132) for t in T.values())
records=json.loads((W/'recipe/approved-records.json').read_text())
transport=next(p for p in (W/'recipe/approved').iterdir() if len(p.name)==64)
assert sha(transport.read_bytes())==transport.name
def crop_art(im):
 im=im.convert('RGBA');bb=im.getchannel('A').getbbox()
 if not bb:raise ValueError('empty logo')
 return im.crop(bb)
def fit(im,maxsize,up=False):
 im=crop_art(im);scale=min(maxsize[0]/im.width,maxsize[1]/im.height)
 if not up:scale=min(1.,scale)
 size=(max(1,round(im.width*scale)),max(1,round(im.height*scale)))
 if size!=im.size:im=im.resize(size,Image.Resampling.LANCZOS)
 return crop_art(im)
def center(im,maxsize,up=False):
 im=fit(im,maxsize,up);l=Image.new('RGBA',(220,132));l.alpha_composite(im,((220-im.width+1)//2,(132-im.height+1)//2));return l
def reflection(im,width,up=False):
 im=fit(im,(width,57),up);layer=Image.new('RGBA',(220,132));x=(220-im.width+1)//2;layer.alpha_composite(im,(x,64-im.height));refl=ImageOps.flip(im);a=np.array(refl.getchannel('A'),dtype=float);a*=np.linspace(.96,.60,refl.height)[:,None];refl.putalpha(Image.fromarray(np.rint(a).astype('uint8'),'L'));layer.alpha_composite(refl,(x,68));return layer
def mono_variant(raw,f):
 # Preserve all chromatic source artwork. Only visibly neutral monochrome receives a contrast variant.
 a=np.array(raw.convert('RGBA'));rgb=a[:,:,:3];on=a[:,:,3]>10
 if not np.any(on):raise ValueError('empty alpha')
 p=rgb[on].astype(int)
 if np.any(np.max(p,axis=1)-np.min(p,axis=1)>5):return raw.copy()
 lum=np.median(p.mean(axis=1));flip=(lum<90 if f in ('black','mirror_glass') else lum>165)
 if flip:
  a[:,:,:3][a[:,:,3]>0]=255-rgb[a[:,:,3]>0]
  return Image.fromarray(a,'RGBA')
 return raw.copy()
def logo_for(raw_im,raw_bytes,f,key,z):
 if key=='raw':return mono_variant(raw_im,f),False
 if key.startswith('official:'):
  brand=key.split(':',1)[1];v='default' if f=='white' else 'light';path=Path('sat-manager-fix/source-logos')/f'{brand}.{v}{"-render" if brand=="canalhollywood" else ""}.png'
  return Image.open(path).convert('RGBA'),False
 r=records[f+'/'+key]
 # Several signed source hashes produce one identical approved transparent layer.
 # The recipe membership, not the representative file's SHA alone, binds the exact layer.
 if r['mode']=='EXACT_BASE':
  if r['source_sha256']!=sha(raw_bytes):
   test=D.prefit_204(raw_im) if r.get('geometry')=='PREFIT_204' else raw_im
   if sha(D.png(D.base_layer(test,f)))!=key:
    # Approved membership can share one exact layer from a different source encoding/geometry.
    # Materialize that exact approved transparent layer from its original representative.
    representative=(R/(r['source_sha256']+'.png')).read_bytes()
    b=D.materialize(representative,r)
    l=Image.open(io.BytesIO(b)).convert('RGBA')
    if f=='mirror_glass':l=l.crop((0,0,220,66))
    return crop_art(l),True
  return raw_im.copy(),False
 if r['mode']=='RGB_DELTA':
  representative=raw_bytes if r['source_sha256']==sha(raw_bytes) else (R/(r['source_sha256']+'.png')).read_bytes()
  b=D.materialize(representative,r,z.read(r['patch_sha256']))
 elif r['mode']=='FALLBACK_LAYER':
  b=z.read(r['fallback_sha256']);assert sha(b)==r['layer_sha256']
 else:raise ValueError('unknown approved layer')
 l=Image.open(io.BytesIO(b)).convert('RGBA')
 if f=='mirror_glass':l=l.crop((0,0,220,66))
 return crop_art(l),True
def encoded(im):
 b=io.BytesIO();im.save(b,'PNG',compress_level=3);return b.getvalue()
def shard(i,items):
 date=(1980,1,1,0,0,0);temp=O/f'{i:03}.tmp';dest=O/f'{i:03}.zip';meta=O/f'{i:03}.json'
 if dest.exists() and meta.exists():
  d=json.loads(meta.read_text());assert set(d['groups'])=={k for k,_ in items} and sha(dest.read_bytes())==d['zip_sha256'];return i,len(items),d['png'],dest.stat().st_size
 wrap=zipfile.ZipFile(transport);rst={};cost=0
 with zipfile.ZipFile(temp,'w',zipfile.ZIP_STORED) as out:
  for key,g in items:
   raw_bytes=(R/(g['source']+'.png')).read_bytes();assert sha(raw_bytes)==g['source'];raw=Image.open(io.BytesIO(raw_bytes)).convert('RGBA');assert raw.size==(220,132)
   black,ub=logo_for(raw,raw_bytes,'black',g['layers']['black'],wrap)
   white,uw=logo_for(raw,raw_bytes,'white',g['layers']['white'],wrap)
   mirror,um=logo_for(raw,raw_bytes,'mirror_glass',g['layers']['mirror_glass'],wrap)
   layers={'mirror':reflection(mirror,192,um),'film_mirror':reflection(mirror,164,um),'ice_mirror':reflection(mirror,182,um),
    'film_black':center(black,(164,98),ub),'film_white':center(white,(164,98),uw),'film_transparent':center(raw,(164,98)),
    'ice_black':center(black,(182,93),ub),'ice_white':center(white,(182,93),uw),'ice_transparent':center(raw,(182,93))}
   vals={}
   for s in STYLE:
    if s.startswith('mirror_'):l=layers['mirror']
    elif s=='freeze_frame_mirror':l=layers['film_mirror']
    elif s=='freeze_frame_dark':l=layers['film_black']
    elif s=='freeze_frame_white':l=layers['film_white']
    elif s=='freeze_frame_transparent':l=layers['film_transparent']
    elif s=='ice_mirror':l=layers['ice_mirror']
    elif s=='ice_dark':l=layers['ice_black']
    elif s=='ice_white':l=layers['ice_white']
    else:l=layers['ice_transparent']
    art=Image.alpha_composite(T[s],l)
    if s.startswith('mirror_') or s.endswith('_mirror'):art.putalpha(T[s].getchannel('A'))
    b=encoded(art);assert b[:8]==b'\x89PNG\r\n\x1a\n';h=sha(b);vals[s]=h;info=zipfile.ZipInfo(key+'/'+s+'.png',date);out.writestr(info,b);cost+=len(b)
   rst[key]=vals
 wrap.close();temp.rename(dest)
 # Shard is verified in one pass as it completes, no separate repeated rendering.
 with zipfile.ZipFile(dest) as z:
  assert len(z.namelist())==len(items)*len(STYLE) and z.testzip() is None
  for k,vals in rst.items():
   for s,h in vals.items():
    b=z.read(k+'/'+s+'.png');assert sha(b)==h;im=Image.open(io.BytesIO(b));assert im.size==(220,132) and im.format=='PNG'
 dg=hashlib.file_digest(dest.open('rb'),'sha256').hexdigest();d={'shard':i,'groups':rst,'png':len(items)*len(STYLE),'zip_sha256':dg,'bytes':dest.stat().st_size}
 meta.write_text(json.dumps(d,sort_keys=True,separators=(',',':')));return i,len(items),d['png'],d['bytes']
if __name__=='__main__':
 groups=json.loads((W/'render-groups.json').read_text());items=sorted(groups.items());step=120
 chunks=[items[i:i+step] for i in range(0,len(items),step)];print('START',len(groups),'unique groups; shards',len(chunks),'styles',len(STYLE),flush=True)
 total=0;png=0;errors=[];done=[]
 with concurrent.futures.ProcessPoolExecutor(max_workers=8) as pool:
  jobs={pool.submit(shard,i,ch):i for i,ch in enumerate(chunks)}
  for ff in concurrent.futures.as_completed(jobs):
   try:
    i,n,p,b=ff.result();total+=n;png+=p;done.append(i);print('DONE',i,n,total,len(groups),png,b,flush=True)
   except Exception as e:
    errors.append((jobs[ff],repr(e),str(e.__cause__)));print('ERROR',errors[-1],flush=True)
   (W/'render-progress.json').write_text(json.dumps({'groups_done':total,'groups_total':len(groups),'png_done':png,'completed_shards':sorted(done),'errors':errors},indent=2))
 assert not errors and total==len(groups)
 membership=json.loads((W/'render-membership.json').read_text());assert sum(map(len,membership.values()))==51193 and {k for d in membership.values() for k in d.values()}==set(groups)
 print('COMPLETE',total,png,51193*len(STYLE),'selector/ref style mappings',flush=True)
