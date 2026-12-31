"""Generic digest-pinned RGBA layer materialization, no classification or mask generation."""
import hashlib,io,struct,zlib
import numpy as np
from PIL import Image,ImageOps
SIZE=(220,132);PIXELS=220*132;MASK_BYTES=(PIXELS+7)//8
def sha(data):return hashlib.sha256(data).hexdigest()
def centered(source,maxsize,center):
 im=source.convert('RGBA');box=im.getchannel('A').getbbox()
 if box is None:raise ValueError('empty source alpha')
 crop=im.crop(box);crop.thumbnail(maxsize,Image.Resampling.LANCZOS)
 bb=crop.getchannel('A').getbbox()
 if bb is None:raise ValueError('empty resized alpha')
 crop=crop.crop(bb)
 x=int(np.floor(center[0]-crop.width/2+.5));y=int(np.floor(center[1]-crop.height/2+.5))
 if x<0 or y<0 or x+crop.width>220 or y+crop.height>132:raise ValueError('visible art clipped')
 layer=Image.new('RGBA',SIZE);layer.alpha_composite(crop,(x,y));actual=layer.getchannel('A').getbbox()
 if abs((actual[0]+actual[2])/2-center[0])>.5 or abs((actual[1]+actual[3])/2-center[1])>.5:raise ValueError('center tolerance')
 return layer,actual
def prefit_204(source):
 # Generic earlier proportional prefit geometry, no brand/classification.
 crop=source.convert('RGBA').crop(source.getchannel('A').getbbox())
 scale=min(1.,204/crop.width,116/crop.height)
 size=(max(1,round(crop.width*scale)),max(1,round(crop.height*scale)))
 if size!=crop.size:crop=crop.resize(size,Image.Resampling.LANCZOS)
 out=Image.new('RGBA',SIZE);out.alpha_composite(crop,((220-crop.width)//2,(132-crop.height)//2))
 return out
def base_layer(source,family):
 if family in ('black','white'):return centered(source,(192,104),(110.,66.))[0]
 if family!='mirror_glass':raise ValueError('family')
 top,bb=centered(source,(174,50),(110.,33.));logo=top.crop(bb);refl=ImageOps.flip(logo)
 a=refl.getchannel('A').tobytes();tables=[bytes(round(v*(.96-.36*y/max(1,refl.height-1))) for v in range(256)) for y in range(refl.height)]
 refl.putalpha(Image.frombytes('L',refl.size,b''.join(a[y*refl.width:(y+1)*refl.width].translate(tables[y]) for y in range(refl.height))))
 out=top.copy();out.alpha_composite(refl,(bb[0],132-bb[3]));return out
def png(im):
 b=io.BytesIO();im.save(b,'PNG',compress_level=6);return b.getvalue()
def apply_delta(base,patch):
 if len(patch)<8 or patch[:4]!=b'WFD1':raise ValueError('delta format')
 count=struct.unpack('>I',patch[4:8])[0]
 if count>PIXELS:raise ValueError('delta count')
 expected=MASK_BYTES+3*count
 d=zlib.decompressobj();raw=d.decompress(patch[8:],expected+1)
 if len(raw)!=expected or not d.eof or d.unused_data or d.unconsumed_tail:raise ValueError('delta bound')
 ad=np.array(base,dtype=np.uint8).reshape((PIXELS,4))
 mask=np.unpackbits(np.frombuffer(raw[:MASK_BYTES],dtype=np.uint8))[:PIXELS].astype(bool)
 if int(mask.sum())!=count:raise ValueError('delta mask count')
 ad[mask,:3]=np.frombuffer(raw[MASK_BYTES:],dtype=np.uint8).reshape(count,3)
 return Image.fromarray(ad.reshape((132,220,4)))
def materialize(source_raw,record,patch=None):
 if sha(source_raw)!=record['source_sha256']:raise ValueError('source digest')
 with Image.open(io.BytesIO(source_raw)) as src:
  if src.format!='PNG' or src.size!=SIZE or getattr(src,'is_animated',False):raise ValueError('source format')
  geometry=record.get('geometry','CENTER')
  if geometry=='PREFIT_204':
   if record['family'] not in ('black','white'):raise ValueError('prefit geometry scope')
   src=prefit_204(src.convert('RGBA'))
  elif geometry!='CENTER':raise ValueError('geometry')
  layer=base_layer(src,record['family'])
 if record['mode']=='RGB_DELTA':
  if patch is None or sha(patch)!=record['patch_sha256']:raise ValueError('patch digest')
  layer=apply_delta(layer,patch)
 elif record['mode']!='EXACT_BASE':raise ValueError('unsupported mode')
 data=png(layer)
 if sha(data)!=record['layer_sha256']:raise ValueError('approved layer digest differs')
 return data

