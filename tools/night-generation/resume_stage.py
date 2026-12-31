#!/usr/bin/env python3
"""Resume only failed nightly draft outputs using one scoped owner marker.
Verified uploaded assets remain immutable. Explicit unfinished starter recovery only. No activation.
"""
import argparse,hashlib,io,json,os,re,shutil,subprocess,sys,tempfile,zipfile
from pathlib import Path
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from PIL import Image
import public_stage as ps
import resume_http as net
import ancillary_stage as anc
import native_reconcile_stage as nat
from oled_gallery_stage import prepare
from prepare_source import read,RAW
HERE=Path(__file__).resolve().parent;MARKER='.warder-night-resume/approve.json'
SCOPE='608e541d5b608dc5544c7feb7006d0a4cfb5e6d10975305b1de85df35698fa33';MANIFEST='6cfe8f875559d338d7e431446e94688718a41df05fa567b60f087ed016febe89';CAPSULE='29a3d1c65084f96d91785548ca62e7ee2b4e9e02'
TARGETS={'station':CAPSULE,'oled':'c036c4700255bd399d2a7e807c8a29dc9ce54736','aux':'9a3d5d0af7b41010d526489fa25d3a4f995b51a1','native':'0cd407c5208848ddddc22c07d88896472a60f4de'}
need=ps.need;J=ps.J;sha=ps.sha;fh=ps.fh
ps.api=net.api;ps.get=net.get_binary

def gate(m,path,key):
 e=ps.read_json(Path(os.environ['GITHUB_EVENT_PATH']).read_bytes());h=os.environ['GITHUB_SHA']
 need(os.environ.get('GITHUB_ACTIONS')=='true' and os.environ.get('GITHUB_REPOSITORY')==ps.REPO and os.environ.get('GITHUB_REPOSITORY_ID')==str(ps.RID) and os.environ.get('GITHUB_REF')=='refs/heads/main' and os.environ.get('GITHUB_ACTOR_ID')=='44697180' and os.environ.get('GITHUB_EVENT_NAME')=='push' and e['repository']['id']==ps.RID and e['repository']['private'] is False and e['sender']['id']==44697180 and e['after']==h and not e['forced'] and not e['deleted'],'Owner-only event')
 need(path.as_posix()==MARKER and set(m)=={'format','reviewed_source','capsule_source','input_release_id','input_tag','manifest_sha256','scope_sha256','jobs'} and m['format']=='warder-night-resume-owner-v1' and m['reviewed_source']==e['before'],'Review marker identity')
 need(m['capsule_source']==CAPSULE and m['input_release_id']==505638962 and m['input_tag']=='warder-night-input-6cfe8f875559d338' and m['manifest_sha256']==MANIFEST and m['scope_sha256']==SCOPE,'Exact approved sealed input')
 need(subprocess.check_output(['git','diff','--name-status',e['before'],e['after']],text=True).strip() in ('A\t'+MARKER,'M\t'+MARKER),'Only marker')
 need(subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip()==h,'Wrong worktree')
 need(isinstance(m['jobs'],dict) and 1<=len(m['jobs'])<=71 and key in m['jobs'],'Exact failed job selection')
 for n,j in m['jobs'].items():
  need(set(j)=={'kind','style','existing_id'} and j['kind'] in TARGETS and (j['existing_id'] is None or type(j['existing_id']) is int and j['existing_id']>0),'Job shape')
  k,s=j['kind'],j['style'];need(n==k+':'+s and ((k in ('station','oled') and s in ps.STYLES) or (k=='aux' and s=='aux') or (k=='native' and s in ('50x30-black','50x30-white','400x240-black','400x240-white'))),'Unknown retry job')
 return m['jobs'][key]

def final_stage(kind,style,out,receipt,marker):
 if kind=='aux':
  tag,receipt,h=anc.output_receipt('aux',out.parent/'picon-new-style-bulk',out)
  name='Warder complete aux';body='WARDER FULL MASTER REBUILD '+SCOPE+'; draft only, no signed pointer activation.'
 else:
  old=out/(style+'.json');h=fh(old);old.rename(out/(h+'.receipt.json'));tag='piconframes-'+style.replace('_','-')+'-'+SCOPE[:16];name='Warder full night '+style;body='WARDER FULL MASTER REBUILD '+SCOPE+'; draft only, no signed pointer activation.'
 r=net.draft(tag,marker,name,body);a=ps.inv(r['id']);files={p.name:p for p in out.iterdir() if p.is_file()};need(set(a)<=set(files) and len(files)<=198,'Unexpected retained candidate assets')
 # Preflight every retained uploaded byte before any mutation.
 for n,x in a.items():
  if net.asset_exact(x,files[n]):continue
  spec=net.STARTER_RECOVERY.get(r['id'])
  need(spec is not None and x['id']==spec[0] and n==spec[1] and x['state']=='starter' and x['digest'] is None,'Retained draft digest differs')
 retained=0
 for n,p in sorted(files.items()):
  if n in a:
   if net.asset_exact(a[n],p):retained+=1;continue
   net.recover_exact_starter(r,a[n],p,ps.inv)
  net.upload_file(r,p,ps.inv)
 a=ps.inv(r['id']);need(set(a)==set(files),'Incomplete remote draft')
 for n,p in files.items():need(net.asset_exact(a[n],p),'Remote readback digest/extent mismatch')
 q=net.api(f'{ps.API}/releases/{r["id"]}');need(q['draft'] and q['prerelease'] and q['tag_name']==tag and q['target_commitish']==marker['reviewed_source'],'Draft state changed')
 print('NIGHT_RESUME_OUTPUT',kind,style,r['id'],tag,h,len(files),sum(x.get('png_count',x.get('count',0)) for x in receipt['packages']),sum(x['bytes'] for x in receipt['packages']),'retained',retained,'uploaded',len(files)-retained,'holds',len(receipt.get('held_prior_native_members',[])),flush=True)

def main():
 p=argparse.ArgumentParser();p.add_argument('--job',required=True);p.add_argument('--marker',type=Path,required=True);a=p.parse_args();m=ps.read_json(a.marker.read_bytes());job=gate(m,a.marker,a.job);kind=job['kind'];style=job['style'];net.diagnostic()
 sm={k:m[k] for k in ('input_release_id','input_tag','manifest_sha256','scope_sha256')};sm['reviewed_source']=m['capsule_source']
 tm={'reviewed_source':TARGETS[kind],'scope_sha256':SCOPE,'existing_id':job['existing_id']}
 with tempfile.TemporaryDirectory() as td:
  w=Path(td);scope,root=ps.input_files(sm,w);out=w/'output'
  if kind in ('station','oled'):
   env=prepare(w,root,scope);script='produce_oled.py' if kind=='oled' else 'produce_style.py';subprocess.run([sys.executable,'-EsB',str(root/'release'/script),'--style',style,'--out',str(out)],cwd=w,env=env,check=True)
   old=out/(style+'.json');receipt=ps.read_json(old.read_bytes());need(receipt['source_ref_count']==51114 and sum(x['png_count'] for x in receipt['packages'])==51114,'Complete exact current coverage')
   if kind=='oled':
    need(all(x['resolution']=='96x64' for x in receipt['packages']),'OLED dimensions');style='oled-96x64-'+style;receipt.update(style=style,source_coverage='current-warder-reference-map-not-legacy-native',legacy_archive_coverage_verified=False,geometry='96x58 proportional card centered in 96x64 RGBA');
    for x in receipt['packages']:x['style']=style
    old.unlink();(out/(style+'.json')).write_bytes(J(receipt))
  else:
   raw=read(RAW+scope['data_base']+'/catalogue/v3.json',4*1024**2,scope['baseline_v3_sha256']);sig=read(RAW+scope['data_base']+'/catalogue/v3.json.sig',64,scope['baseline_v3_sig_sha256']);Ed25519PublicKey.from_public_bytes(ps.PUB).verify(sig,raw);v=ps.read_json(raw)
   if kind=='aux':
    (w/'v3.json').write_bytes(raw);(w/'v3.json.sig').write_bytes(sig)
    for n in ('aux_layers.py','cam_contrast.py','ancillary_render.py','render.py','produce_aux.py','produce_dab.py','prepare_source.py'):shutil.copyfile(HERE/n,root/n)
    shutil.copyfile(HERE/'delta_layer.py',root/'recipe/delta_layer.py');env=os.environ.copy();env.pop('GH_TOKEN',None);env.pop('GITHUB_TOKEN',None);anc.sources('aux',root,w,scope,v);subprocess.run([sys.executable,'-EsB',str(root/'produce_aux.py'),'--kind','aux','--out',str(out)],cwd=w,env=env,check=True);receipt=ps.read_json((out/'aux.json').read_bytes())
   else:
    res,family=style.split('-');fallback=None;cwd=Path.cwd()
    if res=='50x30':
     prepare(w,root,scope);os.chdir(w);sys.path.insert(0,str(root/'release'));import produce_style as original
     def fallback(sel,ref,family):
      g=original.mem.get(sel,{}).get(ref)
      if g is None:return None
      with zipfile.ZipFile(original.R.transport) as z:card=original.png_for(original.groups[g],family,Image.open(original.masters[family]).convert('RGBA'),z)
      im=Image.open(io.BytesIO(card)).convert('RGBA').resize((50,30),Image.Resampling.LANCZOS);b=io.BytesIO();im.save(b,'PNG',compress_level=3);return b.getvalue()
    try:receipt=nat.produce(v,scope,root,res,family,out,fallback=fallback)
    finally:os.chdir(cwd)
    style=receipt['style']
  final_stage(kind,style,out,receipt,tm)
if __name__=='__main__':main()
