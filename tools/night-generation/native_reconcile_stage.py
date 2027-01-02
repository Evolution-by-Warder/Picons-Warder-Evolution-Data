#!/usr/bin/env python3
"""Stage all existing native classic sizes from actual signed native originals.
No activation. Exact native source/family membership is reconciled, no upscaled 220 artwork.
"""
import argparse,collections,hashlib,io,json,os,re,subprocess,sys,tempfile,zipfile,shutil
from pathlib import Path
from PIL import Image
import numpy as np
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from public_stage import (input_files,api,need,sha,fh,J,read_json,PUB,API,REPO,RID,target,upload)
from prepare_source import read,RAW,RELEASES,REF
from active_source_alias_rebind import apply_native as _apply_active_mbc_native
def _mbc_native_rebind(raw,selector,resolution):
 data=Path(__file__).with_name('mbc-masr-comedy-20270101.json').read_bytes()
 need(sha(data)=='a160f02cd95bc862ba813fa76f226a66d26edf0e129338f5b0ccf288a4fd48d3','canonical MBC source ledger')
 return _apply_active_mbc_native(raw,selector,resolution,read_json(data))
from active_source_additions import native as _sabhah_native
import active_german_rebind as _german
def _german_native(sel,res,family,scope,raw,prev,base):
 b=Path(__file__).with_name('german-source-ledger.json').read_bytes()
 need(sha(b)=='d62f6225d8fd49016e88e0ff6b3ae85db13dd2f9e7396a7d8961c1673088a8b0','canonical German native ledger')
 ledger=read_json(b)
 need(ledger['master_manifest_sha256']==scope['master_manifest_sha256'],'German locked master ledger')
 return _german.native(sel,res,family,ledger,raw,prev,base)

def _sabhah_native_additions(sel,res,family,scope,raw,prev):
 data=Path(__file__).with_name('sabhah-20270101.json').read_bytes()
 need(sha(data)=='443651059604056dba7e816c4709c32b7e2fe8490da4c80d82aef211eace2338','canonical Sabhah source ledger')
 return _sabhah_native(sel,res,family,read_json(data),scope['master_manifest_sha256'],raw,prev)
SIZES=('50x30','400x240');FAMILIES=('transparent','black','white');MARKER='.warder-night-native-reconcile/approve.json'
def gate(m,path,expected_path=MARKER,expected_format='warder-night-native-reconcile-owner-v1'):
 e=read_json(Path(os.environ['GITHUB_EVENT_PATH']).read_bytes());h=os.environ['GITHUB_SHA'];need(os.environ.get('GITHUB_ACTIONS')=='true' and os.environ.get('GITHUB_REPOSITORY')==REPO and os.environ.get('GITHUB_REPOSITORY_ID')==str(RID) and os.environ.get('GITHUB_REF')=='refs/heads/main' and os.environ.get('GITHUB_ACTOR_ID')=='44697180' and os.environ.get('GITHUB_EVENT_NAME')=='push' and e['repository']['id']==RID and e['repository']['private'] is False and e['sender']['id']==44697180 and e['after']==h and not e['forced'] and not e['deleted'],'Owner marker event')
 need(path.as_posix()==expected_path and set(m)=={'format','reviewed_source','capsule_source','input_release_id','input_tag','manifest_sha256','scope_sha256'} and m['format']==expected_format and m['reviewed_source']==e['before'],'Exact owner native marker');need(subprocess.check_output(['git','diff','--name-status',e['before'],e['after']],text=True).strip() in ('A\t'+expected_path,'M\t'+expected_path),'Only marker')
 need(re.fullmatch(r'[a-f0-9]{40}',m['capsule_source']) and re.fullmatch(r'[a-f0-9]{64}',m['scope_sha256']) and re.fullmatch(r'[a-f0-9]{64}',m['manifest_sha256']),'Exact signed source identifiers')
def zinfo(n):
 i=zipfile.ZipInfo(n,(1980,1,1,0,0,0));i.external_attr=0o100644<<16;return i
def read_rows(v,rows,size):
 out={}
 for r in sorted(rows,key=lambda a:a['part_index']):
  h=r['sha256'];n=v['assets'][h];tag=v['asset_release_tags'].get(h,v['release_tag']);need(re.fullmatch(r'[A-Za-z0-9_.-]+',tag) and 0<n<=240*1024**2,'Native signed source bound')
  b=read(RELEASES+tag+'/'+h+'.zip',n,h);need(len(b)==n,'Native exact source zip')
  with zipfile.ZipFile(io.BytesIO(b)) as z:
   names=z.namelist();need(len(names)==len(set(names)) and not set(names)&set(out) and z.testzip() is None,'Native exact unique source member set')
   for name in names:
    need(REF.fullmatch(name),'Native exact service reference');raw=z.read(name);im=Image.open(io.BytesIO(raw));im.load();need(im.format=='PNG' and im.size==size and im.convert('RGBA').getchannel('A').getbbox(),'Native original dimensions/alpha');out[name]=raw
 return out
def composite(raw,base,family):
 # Native raw logo artwork only. No composited artwork used as generation input.
 # Preserve chromatic artwork and apply existing neutral-only contrast rule.
 if family=='transparent':return raw
 art=Image.open(io.BytesIO(raw)).convert('RGBA');a=np.array(art);on=a[:,:,3]>10;rgb=a[:,:,:3];p=rgb[on].astype(int)
 if len(p) and not np.any(np.max(p,axis=1)-np.min(p,axis=1)>5):
  lum=np.median(p.mean(axis=1));flip=lum<90 if family=='black' else lum>165
  if flip:a[:,:,:3][a[:,:,3]>0]=255-rgb[a[:,:,3]>0];art=Image.fromarray(a,'RGBA')
 bb=art.getchannel('A').getbbox();need(bb is not None,'Empty native original');art=art.crop(bb);size=base.size;limit=(max(1,round(size[0]*192/220)),max(1,round(size[1]*104/132)));art.thumbnail(limit,Image.Resampling.LANCZOS)
 im=base.copy();im.alpha_composite(art,((size[0]-art.width+1)//2,(size[1]-art.height+1)//2));im.putalpha(base.getchannel('A'));b=io.BytesIO();im.save(b,'PNG',compress_level=3);return b.getvalue()
def produce(v,scope,root,res,family,out,source=read_rows,selected=None,fallback=None):
 size=tuple(map(int,res.split('x')));style='native-'+res+'-'+family;tpl=root/'warder-master-geometry/templates'/('original-'+family+'.png');m=read_json((tpl.parent.parent/'manifest.json').read_bytes());need(fh(tpl)==m['templates'][tpl.name] and fh(tpl.parent.parent/'manifest.json')==scope['master_manifest_sha256'],'Exact native master');base=Image.open(tpl).convert('RGBA').resize(size,Image.Resampling.LANCZOS)
 groups=collections.defaultdict(list);old=collections.defaultdict(list)
 for r in v['channels']:
  if r['resolution']!=res:continue
  if r['family']=='channel-transparent':groups[r['selector_id']].append(r)
  if r['family']=='channel-'+family:old[r['selector_id']].append(r)
 need(set(groups)==set(old) and len(groups)==56,'Exact native selector inventory')
 if selected:groups={k:groups[k] for k in selected};old={k:old[k] for k in selected}
 dab=set(v['dab']['transparent']['files']);removed={(x['selector'],x['ref']) for x in scope['dab_duplicate_refs']};out.mkdir(parents=True,exist_ok=True);rows=[];indexes={};source_counts={};prior_counts={};separated=[];fallback_50=[];held_native=[];native_ref_differences=[]
 for sel,refs in sorted(groups.items()):
  raw=source(v,refs,size);prev=raw if family=='transparent' else source(v,old[sel],size);raw=_mbc_native_rebind(raw,sel,res);prior_counts[sel]=len(prev)
  additions=_sabhah_native_additions(sel,res,family,scope,raw,prev)
  german=_german_native(sel,res,family,scope,raw,prev,base)
  need(not set(german)&set(additions),'German/Sabhah native disjoint')
  additions.update(german)
  exact_source=set(raw);desired=set(prev);missing=sorted(desired-exact_source);extra=sorted(exact_source-desired)
  if missing or extra:native_ref_differences.append({'selector':sel,'prior_style_only':missing,'transparent_only':extra})
  # Keep the prior native family reference keys. New 220 artwork is usable at
  # 50x30 only by downsampling an exact verified source, never upscaling for 400.
  raw={n:raw[n] for n in desired&exact_source};retained={}
  for n in missing:
   if n in additions:continue
   if res=='50x30' and fallback is not None:
    data=fallback(sel,n,family)
    if data is not None:raw[n]=data;fallback_50.append([sel,n]);continue
   retained[n]=prev[n];held_native.append({'selector':sel,'ref':n,'sha256':sha(prev[n]),'reason':'exact original native transparent source absent; prior bytes unchanged'})
  raw.update(retained)
  raw.update(additions)
  fallback_50.extend([sel,n] for n in additions)
  for n in list(raw):
   if n.startswith('4115_'):
    need((sel,n) in removed and n in dab,'Unreconciled native DAB');separated.append([sel,n]);del raw[n]
  source_counts[sel]=len(raw);source_hash=sha(J({n:sha(b) for n,b in sorted(raw.items())}));part=0;idx={};total=0;parts=[];tmp=out/'part.tmp';z=zipfile.ZipFile(tmp,'w',zipfile.ZIP_STORED);cap=120*1024**2
  def finish():
   nonlocal part,idx,total,z
   z.close();n=tmp.stat().st_size;need(0<n<=cap,'Native part bound');h=fh(tmp);dest=out/(h+'.zip');tmp.rename(dest)
   with zipfile.ZipFile(dest) as q:
    need(q.testzip() is None and set(q.namelist())==set(idx),'Exact native ZIP inventory')
    for key,d in idx.items():
     b=q.read(key);img=Image.open(io.BytesIO(b));img.load();need(sha(b)==d and img.size==size and img.format=='PNG','Exact native PNG readback')
   data=J(idx);ih=sha(data);indexes[ih]=data;parts.append({'selector_id':sel,'style':style,'resolution':res,'part_index':part,'sha256':h,'bytes':n,'png_count':len(idx),'index':{'sha256':ih,'bytes':len(data)},'source_index_sha256':source_hash});part+=1;idx={};total=0
  for n,b in sorted(raw.items()):
   data=b if n in retained or [sel,n] in fallback_50 else composite(b,base,family);budget=len(data)+2*len(n)+200
   if idx and total+budget>cap:finish();z=zipfile.ZipFile(tmp,'w',zipfile.ZIP_STORED)
   z.writestr(zinfo(n),data);idx[n]=sha(data);total+=budget
  if idx:finish()
  else:z.close();tmp.unlink()
  need(sum(p['png_count'] for p in parts)==len(raw),'Complete exact native references')
  for p in parts:p['part_count']=len(parts)
  rows+=parts;print(style,sel,len(raw),len(parts),flush=True)
 with zipfile.ZipFile(out/'indices.tmp','w',zipfile.ZIP_STORED) as z:
  for h,b in sorted(indexes.items()):z.writestr(zinfo(h+'.json'),b)
 ix=out/'indices.tmp';h=fh(ix);n=ix.stat().st_size;ix.rename(out/(h+'.picon-index.zip'));receipt={'style':style,'master_template_sha256':m['templates'][tpl.name],'master_manifest_sha256':scope['master_manifest_sha256'],'source_ref_count':sum(source_counts.values()),'native_source_counts':source_counts,'prior_native_counts':prior_counts,'separated_dab':separated,'native_ref_differences':native_ref_differences,'verified_50_downsample':fallback_50,'held_prior_native_members':held_native,'packages':rows,'index_bundle':{'sha256':h,'bytes':n},'original_native_input':True};(out/(style+'.json')).write_bytes(J(receipt));return receipt

def main():
 p=argparse.ArgumentParser();p.add_argument('--resolution',choices=SIZES,required=True);p.add_argument('--family',choices=FAMILIES,required=True);p.add_argument('--marker',type=Path,required=True);a=p.parse_args();m=read_json(a.marker.read_bytes());gate(m,a.marker)
 source_marker={k:m[k] for k in ('input_release_id','input_tag','manifest_sha256','scope_sha256')};source_marker['reviewed_source']=m['capsule_source']
 with tempfile.TemporaryDirectory() as td:
  work=Path(td);scope,root=input_files(source_marker,work);v=read(RAW+scope['data_base']+'/catalogue/v3.json',4*1024**2,scope['baseline_v3_sha256']);sig=read(RAW+scope['data_base']+'/catalogue/v3.json.sig',64,scope['baseline_v3_sig_sha256']);Ed25519PublicKey.from_public_bytes(PUB).verify(sig,v);out=work/'output';fallback=None
  if a.resolution=='50x30' and a.family!='transparent':
   # Build a small bound lookup from the exact current corrected 220 source.
   from oled_gallery_stage import prepare
   env=prepare(work,root,scope);cwd=Path.cwd();os.chdir(work)
   sys.path.insert(0,str(root/'release'));import produce_style as original
   def fallback(sel,ref,family):
    g=original.mem.get(sel,{}).get(ref)
    if g is None:return None
    with zipfile.ZipFile(original.R.transport) as z:
     card=original.png_for(original.groups[g],family,Image.open(original.masters[family]).convert('RGBA'),z)
    im=Image.open(io.BytesIO(card)).convert('RGBA').resize((50,30),Image.Resampling.LANCZOS);b=io.BytesIO();im.save(b,'PNG',compress_level=3);return b.getvalue()
  else:cwd=Path.cwd()
  try:r=produce(read_json(v),scope,root,a.resolution,a.family,out,fallback=fallback)
  finally:os.chdir(cwd)
  q=target(r['style'],m);upload(q,r['style'],out,r,m)
if __name__=='__main__':main()
