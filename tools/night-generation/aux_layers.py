"""Rebind current auxiliary inventory to the exact approved Warder frames.
A review candidate, not a publication; uses existing logo pixels only.
"""
from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw,ImageOps
import io,zipfile,hashlib,json
ROOT=Path('picon-new-style-bulk')
S=ROOT/'aux-source'
T=ROOT/'approved-templates'
FAMILY={'black':'b','white':'w','mirror':'mirror_glass'}
GROUPS={'piconProv':'piconProv','piconSat':'piconSat','piconCam':'piconCam','piconWeather':'picWeaInf'}
RESAMPLE=Image.Resampling.LANCZOS
def read_zip(f):
    with zipfile.ZipFile(f) as z:
        return {Path(n).name:z.read(n) for n in z.namelist() if n.lower().endswith('.png')}
def sources(group):
    q={}
    for fam,ext in FAMILY.items():
        f=S/(group+'-'+ext+'.zip')
        q[fam]=read_zip(f)
        if fam=='white' and group=='piconProv':
            for e in sorted(S.glob('piconProv-w-v2-extension-*.zip')):q[fam].update(read_zip(e))
    f=S/(group+'-220.zip')
    q['transparent']=read_zip(f) if f.exists() else {}
    return q
def rgba(raw):
    return Image.open(io.BytesIO(raw)).convert('RGBA')
def base(family,size):
    return Image.open(S/(family+'-sablona.png')).convert('RGBA').resize(size,RESAMPLE)
def arr(im):return np.asarray(im,dtype=np.float32)
def matte_min(c,b):
    v=c-b
    return np.max(np.where(v>0,v/np.maximum(255-b,1),-v/np.maximum(b,1)),axis=2)
def recover(raw,family,other=None):
    orig=rgba(raw);b=arr(base(family,orig.size));c=arr(orig)
    diff=c[:,:,:3]-b[:,:,:3]
    active=np.max(np.abs(diff),axis=2)>2
    # In the original composite the logo lives on the opaque interior.
    # Preserve the logo pixels and do not transfer the old frame perimeter.
    a=matte_min(c[:,:,:3],b[:,:,:3])
    if other is not None and family in ('black','white'):
        d=arr(rgba(other).resize(orig.size,RESAMPLE));bb=arr(base('white' if family=='black' else 'black',orig.size))
        vector=b[:,:,:3]-bb[:,:,:3]
        delta=c[:,:,:3]-d[:,:,:3]
        estimate=1-np.sum(delta*vector,axis=2)/np.maximum(np.sum(vector*vector,axis=2),1)
        a=np.maximum(a,np.maximum(estimate,matte_min(d[:,:,:3],bb[:,:,:3])))
    # For single opaque sources this reconstructs a bounded alpha layer; high
    # contrast logo components retain their original colour.
    a=np.where(active,np.clip(a,0,1),0)
    # Remove sub-2 level rounding residuals on the old background.
    a=np.where(a<3/255,0,a)
    rgb=np.clip((c[:,:,:3]-b[:,:,:3]*(1-a[:,:,None]))/np.maximum(a[:,:,None],1e-6),0,255)
    layer=np.dstack((rgb,a*255)).round().astype('uint8')
    layer[a==0]=0
    return Image.fromarray(layer,'RGBA')
def fit_layer(im,size,limit=None):
    im=im.convert('RGBA');b=im.getbbox()
    if not b:raise ValueError('Empty logo')
    part=im.crop(b)
    if limit is None:limit=(size[0]-16,size[1]-16)
    part.thumbnail(limit,RESAMPLE)
    out=Image.new('RGBA',size);out.alpha_composite(part,((size[0]-part.width)//2,(size[1]-part.height)//2))
    return out
def special_layer(group,name,family,size):
    if group=='piconCam' and name=='OScam-fs8.png':
        src=Image.open(S/'oscam-original.png').convert('RGBA');x=arr(src)
        alpha=(np.max(x[:,:,:3],axis=2)*x[:,:,3]/255).round().astype('uint8')
        mask=Image.fromarray(alpha,'L');col=(0,0,0,255) if family=='white' else (255,255,255,255)
        logo=Image.new('RGBA',src.size,col);logo.putalpha(mask)
        if family=='mirror':
            # Identical approved split-line geometry and mirrored lettering.
            part=logo.crop(logo.getbbox());part.thumbnail((100,51),RESAMPLE)
            out=Image.new('RGBA',size);x=(size[0]-part.width)//2;y=(65-part.height)//2
            out.alpha_composite(part,(x,y));ref=ImageOps.flip(part);ref.putalpha(ref.getchannel('A').point(lambda a:int(a*.75)));out.alpha_composite(ref,(x,67+y))
            return out
        return fit_layer(logo,size,(int(size[0]*.72),int(size[1]*.70)))
    if group=='piconProv' and name=='DGB3.png':
        # The owner-approved MOOZ wordmark is the top yellow section, not
        # the "dance" descriptor underneath it.
        logo=Image.open(S/'mooz-dance-original.png').convert('RGBA').crop((0,0,477,104))
        if family=='mirror':
            part=logo.crop(logo.getbbox());part.thumbnail((182,50),RESAMPLE)
            out=Image.new('RGBA',size);x=(size[0]-part.width)//2;y=(65-part.height)//2;out.alpha_composite(part,(x,y))
            ref=ImageOps.flip(part);ref.putalpha(ref.getchannel('A').point(lambda a:int(a*.70)));out.alpha_composite(ref,(x,67+y));return out
        return fit_layer(logo,size)
    return None
def recolor_neutrals(layer, family):
    # Preserve coloured artwork; only force near-white neutral text dark on a light panel.
    x=np.array(layer);rgb=x[:,:,:3].astype(np.int16);neutral=rgb.max(2)-rgb.min(2)<=22
    if family=='white':
        light=neutral&(rgb.mean(2)>=175)&(x[:,:,3]>0)
        x[light,:3]=np.clip(255-rgb[light],0,255)
    return Image.fromarray(x,'RGBA')
def mirror_from_layer(layer):
    part=layer.crop(layer.getbbox())
    part.thumbnail((194,54),RESAMPLE)
    out=Image.new('RGBA',(220,132));x=(220-part.width)//2;y=(64-part.height)//2
    out.alpha_composite(part,(x,y))
    ref=ImageOps.flip(part)
    a=np.asarray(ref.getchannel('A'),dtype=np.float32);fade=np.linspace(.78,.32,ref.height)[:,None]
    ref.putalpha(Image.fromarray((a*fade).round().astype('uint8'),'L'))
    out.alpha_composite(ref,(x,68+y))
    return out
def layer_for(group,name,family,q):
    size=(220,132) if family=='mirror' or group in ('piconProv','piconSat') else (150,90)
    special=special_layer(group,name,family,size)
    if special is not None:return special
    if family=='mirror':
        if q['black'].get(name) or q['transparent'].get(name) or q['white'].get(name):
            return mirror_from_layer(layer_for(group,name,'black',q))
        if q['mirror'].get(name):
            return recover(q['mirror'][name],'mirror')
    if group=='piconProv' and name=='1 Cent.png' and family!='mirror':
        src=rgba(q['black'][name]);ly=recover(q['black'][name],'black')
        x=np.array(src);a=np.array(ly.getchannel('A'));mask=a>8
        ys,xs=np.where(mask);bounds=(xs.min(),ys.min(),xs.max()+1,ys.max()+1)
        part=src.crop(bounds);pixels=np.array(part)
        # Background removal limited to white connected to the crop perimeter.
        white=(pixels[:,:,:3].min(2)>225)&((pixels[:,:,:3].max(2).astype(int)-pixels[:,:,:3].min(2))<35)
        from collections import deque
        seen=np.zeros(white.shape,dtype=bool);h,w=white.shape
        todo=deque([(0,i) for i in range(w)]+[(h-1,i) for i in range(w)]+[(i,0) for i in range(h)]+[(i,w-1) for i in range(h)])
        while todo:
            y,xp=todo.popleft()
            if not (0<=y<h and 0<=xp<w) or seen[y,xp] or not white[y,xp]:continue
            seen[y,xp]=True;todo.extend(((y-1,xp),(y+1,xp),(y,xp-1),(y,xp+1)))
        pixels[seen]=0
        return fit_layer(Image.fromarray(pixels,'RGBA'),size)
    if group=='piconCam' and family=='white' and q['black'].get(name):
        return recolor_neutrals(recover(q['black'][name],'black',q['white'].get(name)),family)
    raw=q[family].get(name)
    if raw is not None:
        other=q['white' if family=='black' else 'black'].get(name) if family!='mirror' else None
        layer=recover(raw,family,other)
        if family=='white' and group=='piconCam':layer=recolor_neutrals(layer,family)
        return layer
    transparent=q['transparent'].get(name)
    if transparent is not None:return recolor_neutrals(fit_layer(rgba(transparent),size),family)
    fallback='white' if family=='black' else 'black'
    if family!='mirror' and q[fallback].get(name):
        layer=recover(q[fallback][name],fallback,q[family].get(name)).resize(size,RESAMPLE)
        if name=='1 Cent.png':
            # The old source is an opaque photograph. Restore exactly its
            # original interior colours rather than making the coin translucent.
            original=rgba(q[fallback][name])
            a=np.array(layer)
            mask=a[:,:,3]>6
            a[mask,:3]=np.array(original)[mask,:3]
            a[mask,3]=255
            layer=Image.fromarray(a,'RGBA')
        return recolor_neutrals(layer,family) if name!='1 Cent.png' else layer
    raise ValueError(f'No source {group}/{name}/{family}')
