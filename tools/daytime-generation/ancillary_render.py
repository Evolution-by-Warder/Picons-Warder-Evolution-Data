import hashlib,io
from PIL import Image,ImageOps
import numpy as np
sha=lambda b:hashlib.sha256(b).hexdigest()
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
def encoded(im):
 b=io.BytesIO();im.save(b,'PNG',compress_level=3);return b.getvalue()
