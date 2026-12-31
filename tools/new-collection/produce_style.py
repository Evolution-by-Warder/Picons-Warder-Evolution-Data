#!/usr/bin/env python3
"""Per-style reproducible receiver archives. Input is approved original layers, not rendered picons."""
import argparse,collections,hashlib,io,json,os,sys,tempfile,zipfile
from pathlib import Path
from PIL import Image
ROOT=Path('picon-new-style-bulk')
sys.path.insert(0,str(ROOT.resolve()))
import render as R
J=lambda x:json.dumps(x,ensure_ascii=True,sort_keys=True,separators=(',',':')).encode()
sha=R.sha
def make(group,style,transport):
 b=(R.R/(group['source']+'.png')).read_bytes()
 if sha(b)!=group['source']:raise ValueError('Source hash')
 raw=Image.open(io.BytesIO(b)).convert('RGBA')
 if raw.size!=(220,132):raise ValueError('source extent')
 if style.startswith('mirror_'):f='mirror_glass';size=192
 elif style.endswith('_mirror'):f='mirror_glass';size=164 if style.startswith('freeze_frame_') else 182
 elif style.endswith('_transparent'):f=None;size=(164,98) if style.startswith('freeze_frame_') else (182,93)
 elif style.endswith('_dark'):f='black';size=(164,98) if style.startswith('freeze_frame_') else (182,93)
 elif style.endswith('_white'):f='white';size=(164,98) if style.startswith('freeze_frame_') else (182,93)
 else:raise ValueError('unknown style')
 if f is None:l=R.center(raw,size)
 else:
  art,up=R.logo_for(raw,b,f,group['layers'][f],transport)
  l=R.reflection(art,size,up) if f=='mirror_glass' else R.center(art,size,up)
 art=Image.alpha_composite(R.T[style],l)
 if f=='mirror_glass':art.putalpha(R.T[style].getchannel('A'))
 return R.encoded(art)
def zinfo(n):
 i=zipfile.ZipInfo(n,(1980,1,1,0,0,0));i.external_attr=0o100644<<16;return i
def produce(style,manifest,membership,groups,out,expected=None):
 if style not in R.STYLE:raise ValueError('style')
 if len(membership)!=64 or sum(map(len,membership.values()))!=51193:raise ValueError('source coverage')
 if sha(J(membership))!=manifest['membership_sha256'] or sha(J(groups))!=manifest['group_map_sha256']:raise ValueError('exact membership')
 if set(groups)!={g for rs in membership.values() for g in rs.values()}:raise ValueError('group coverage')
 if sha(R.transport.read_bytes())!=manifest['original_recipe_transport_sha256']:raise ValueError('layer transport')
 key='glass_mirror_glass_'+style[7:] if style.startswith('mirror_') else style
 cap=(240 if 'mirror' in style else 120)*1024*1024
 out.mkdir(parents=True,exist_ok=True)
 packages=[];indexes={}
 with tempfile.TemporaryDirectory() as tmp,zipfile.ZipFile(R.transport) as transport:
  cache=Path(tmp)
  for selector,refs in sorted(membership.items()):
   source_index=sha(J({n:groups[k]['source'] for n,k in refs.items()}));part=0;rows={};total=0
   p=out/'part.tmp';z=zipfile.ZipFile(p,'w',compression=zipfile.ZIP_STORED);parts=[]
   def finish():
    nonlocal z,rows,total,part
    z.close();size=p.stat().st_size
    if not 0<size<=cap:raise ValueError('part size')
    h=hashlib.file_digest(p.open('rb'),'sha256').hexdigest()
    dest=out/(h+'.zip');p.rename(dest)
    with zipfile.ZipFile(dest) as q:
     if q.testzip() is not None or len(q.infolist())!=len(rows):raise ValueError('ZIP inventory')
     for n,v in rows.items():
      b=q.read(n)
      if sha(b)!=v or Image.open(io.BytesIO(b)).size!=(220,132):raise ValueError('exact PNG')
    data=J(rows);ih=sha(data);indexes[ih]=data
    parts.append({'selector_id':selector,'style':key,'resolution':'220x132','part_index':part,'sha256':h,'bytes':size,'png_count':len(rows),'index':{'sha256':ih,'bytes':len(data)},'source_index_sha256':source_index})
    part+=1;rows={};total=0
   for n,k in sorted(refs.items()):
    path=cache/(k+'.png')
    if not path.exists():path.write_bytes(make(groups[k],style,transport))
    b=path.read_bytes();h=sha(b);projected=len(b)+2*len(n)+200
    if rows and total+projected>cap:
     finish();z=zipfile.ZipFile(p,'w',compression=zipfile.ZIP_STORED)
    z.writestr(zinfo(n),b);rows[n]=h;total+=projected
   if rows:finish()
   if sum(v['png_count'] for v in parts)!=len(refs):raise ValueError('parts coverage')
   for v in parts:v['part_count']=len(parts)
   packages+=parts
 bundle=out/(key+'.picon-index.zip')
 with zipfile.ZipFile(bundle,'w',compression=zipfile.ZIP_STORED) as z:
  for h,b in sorted(indexes.items()):z.writestr(zinfo(h+'.json'),b)
 digest=hashlib.file_digest(bundle.open('rb'),'sha256').hexdigest()
 receipt={'style':key,'packages':packages,'index_bundle':{'sha256':digest,'bytes':bundle.stat().st_size}}
 if expected is not None and J(receipt)!=J(expected):raise ValueError('Output differs from locally verified exact release receipt')
 bundle.rename(out/(digest+'.picon-index.zip'))
 (out/(key+'.json')).write_bytes(J(receipt))
 return receipt
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--style',required=True,choices=R.STYLE);p.add_argument('--out',required=True,type=Path);p.add_argument('--scope',required=True,type=Path);p.add_argument('--expected',type=Path);a=p.parse_args()
 print(produce(a.style,json.loads(a.scope.read_bytes()),json.loads((ROOT/'render-membership.json').read_bytes()),json.loads((ROOT/'render-groups.json').read_bytes()),a.out,json.loads(a.expected.read_bytes()) if a.expected else None)['style'])
