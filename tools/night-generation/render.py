from pathlib import Path
import json,hashlib,zipfile,io,sys,collections,concurrent.futures,os,time
from PIL import Image,ImageOps
import numpy as np
W=Path('picon-new-style-bulk');R=W/'raw';O=W/'rendered'
sys.path.insert(0,str(W/'recipe'));import delta_layer as D
sha=lambda b:hashlib.sha256(b).hexdigest()
records=json.loads((W/'recipe/approved-records.json').read_text())
active_receipt=json.loads((W/'recipe/active/correction.json').read_text())
transport=W/'recipe/active'/active_receipt['active_transport_sha256']
assert sha(transport.read_bytes())==transport.name and transport.stat().st_size==active_receipt['active_transport_bytes']
assert not any(r.get('patch_sha256')==active_receipt['removed_patch_sha256'] for r in records.values())
with zipfile.ZipFile(transport) as _approved_active:
 assert active_receipt['removed_patch_sha256'] not in _approved_active.namelist()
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
