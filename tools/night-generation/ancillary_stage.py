#!/usr/bin/env python3
"""Replay approved auxiliary/DAB/gallery data and stage separate owner-gated drafts."""
import argparse,concurrent.futures,hashlib,io,json,os,re,shutil,subprocess,sys,tempfile,time,urllib.request,zipfile
from pathlib import Path
from PIL import Image
from public_stage import (gate,input_files,api,inv,need,sha,fh,gh,J,read_json,PUB,API,REPO,MARKER_PATH)
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from prepare_source import read,RAW,RELEASES
HERE=Path(__file__).resolve().parent
def signed_doc(base,name,expected=None):
 def fetch(n,limit):
  with urllib.request.urlopen(urllib.request.Request(RAW+base+'/catalogue/'+n,headers={'User-Agent':'Warder signed input'}),timeout=60) as f:b=f.read(limit+1)
  need(0<len(b)<=limit,'Signed document bounds');return b
 b=fetch(name,2*1024*1024);s=fetch(name+'.sig',64)
 need(len(s)==64 and (expected is None or sha(b)==expected),'Exact signed document digest')
 Ed25519PublicKey.from_public_bytes(PUB).verify(s,b);return b,read_json(b)
def signed_asset(v,h,target):
 n=v['assets'][h];tag=v['asset_release_tags'].get(h,v['release_tag']);need(re.fullmatch(r'[A-Za-z0-9_.-]+',tag) and 0<n<=240*1024*1024,'Signed asset bounds')
 b=read(RELEASES+tag+'/'+h+'.zip',n,h);need(len(b)==n,'Signed asset extent');target.write_bytes(b)
def pinned_public(url,target,expected,maxlen):
 # These are the two fixed previous approved official art donors, not new lookups.
 with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'Warder approved artwork'}),timeout=90) as f:b=f.read(maxlen+1)
 need(0<len(b)<=maxlen and sha(b)==expected,'Exact pinned original');target.write_bytes(b)
def sources(kind,root,w,scope,v):
 base=scope['data_base'];s=root/'aux-source'
 if kind=='aux':
  rows=[(x['asset_id'],x['archive_sha256']) for x in v['auxiliary'] if x['asset_id'].startswith(('piconProv-','piconSat-'))]
  rows.extend((k,x['sha256']) for k,x in v['skin_assets'].items() if k.startswith('piconCam-'))
  need(len(rows)==17 and len(dict(rows))==len(rows),'Auxiliary source inventory')
  with concurrent.futures.ThreadPoolExecutor(5) as pool:list(pool.map(lambda p:signed_asset(v,p[1],s/(p[0]+'.zip')),rows))
  pinned_public('https://cdn.jsdelivr.net/gh/selfhst/icons/png/oscam.png',s/'oscam-original.png','8b71f8effb4dfea13fbd817c25a06ae398cfc9f6fd33fe3d8b664596e3dd36ad',1024*1024)
  pinned_public('https://upload.wikimedia.org/wikipedia/commons/1/19/Mooz_Dance_Logo.png',s/'mooz-dance-original.png','c3b49daa451e6c5e1b1fa2aa63fa808fd5d0d8addfeed348b925725d6176438c',1024*1024)
 elif kind=='weather':
  b,aux=signed_doc(base,'aux-frames-v1.json');need(aux['catalogue_sha256']==scope['baseline_v3_sha256'],'Static weather signed base')
  records=[r for r in aux['packages'] if r['group']=='aux-weather' and r['style']=='transparent'];need(len(records)==1 and records[0]['png_count']==48,'Exact static weather source');r=records[0];tag=aux['release_tag']
  need(re.fullmatch(r'[A-Za-z0-9_.-]+',tag) and 0<r['bytes']<=10*1024*1024,'Static weather extent')
  b=read(RELEASES+tag+'/'+r['sha256']+'.zip',r['bytes'],r['sha256']);need(len(b)==r['bytes'],'Static weather extent');(s/'weather-transparent-signed.zip').write_bytes(b)
  b=read('https://raw.githubusercontent.com/Evolution-by-Warder/FullHDGlass-Warder-Evolution/f02c8dae82d718da9ffe1434d09393525aae01fb/assets/warder/downloads/weather/animated/Warder-Weather-Motion.zip',20058464,'9552efe4affd65622d069afc00f13a8b0f9b96136d2b42d3f2aebb173e9e55c5');need(len(b)==20058464,'Motion extent');(s/'Warder-Weather-Motion.zip').write_bytes(b)
 elif kind=='dab':
  need(set(v['dab'])=={'transparent','black','white','mirror_glass'},'Exact DAB source styles')
  with concurrent.futures.ThreadPoolExecutor(4) as pool:list(pool.map(lambda p:signed_asset(v,p[1]['sha256'],s/('dab-'+p[0]+'.zip')),v['dab'].items()))
 elif kind=='gallery':
  seed=read_json((root/'expected/gallery.json').read_bytes());b,d=signed_doc(base,'recent-gallery-v1.json',seed['source_gallery_sha256'])
  need(d['catalogue_sha256']==scope['baseline_v3_sha256'] and [(r['selector'],r['name']) for r in d['items']]==[(r['selector'],r['name']) for r in seed['items']],'Exact gallery source ordering')
  (w/'source-gallery-v1.json').write_bytes(b)
def output_receipt(kind,root,out):
 receipt=read_json((out/(kind+'.json')).read_bytes());expected=(root/'release/scope.json').read_bytes();masters=read_json((root/'warder-master-geometry/manifest.json').read_bytes());need(receipt.get('master_manifest_sha256',receipt.get('master_sha256'))==sha((root/'warder-master-geometry/manifest.json').read_bytes()),'Exact new master receipt')
 if kind in ('aux','weather'):
  receipt['approval_receipt_sha256']=sha(expected)
  receipt['packages'].sort(key=lambda r:(r['group'],r['style']));need(len(receipt['packages'])==(108 if kind=='aux' else 72) and len({(r['group'],r['style']) for r in receipt['packages']})==len(receipt['packages']),'Full ancillary coverage')
  for r in receipt['packages']:
   orig=out/r['file'];need(fh(orig)==r['sha256'] and orig.stat().st_size==r['bytes'],'Final exact package digest')
   with zipfile.ZipFile(orig) as z:
    names=z.namelist();need(len(names)==r['count'] and z.testzip() is None,'Final auxiliary inventory')
    idx={n:sha(z.read(n)) for n in names};need(sha(json.dumps(idx,sort_keys=True,separators=(',',':')).encode())==r['index_sha256'],'Final index pin')
    res=sorted({Image.open(io.BytesIO(z.read(n))).size for n in names});need(len(res)==1,'Package resolution')
    r.update(root='' if r['group'].startswith('weather-') else r['group'],resolution='%dx%d'%res[0],png_count=r['count'],unpacked_bytes=sum(z.getinfo(n).file_size for n in names),files=idx,probes={n:idx[n] for n in sorted(idx)[:2]+sorted(idx)[-2:]})
   dest=out/(r['sha256']+'.zip');orig.rename(dest)
  tag=('piconframes-night-aux-' if kind=='aux' else 'weather-cards-night-')+sha(expected)[:(16 if kind=='aux' else 20)]
 elif kind=='dab':
  need(len(receipt['packages'])==36 and len({r['style'] for r in receipt['packages']})==36 and all(r['count']==426 for r in receipt['packages']),'Full DAB variants')
  for r in receipt['packages']:
   orig=out/r['file'];need(fh(orig)==r['sha256'] and orig.stat().st_size==r['bytes'],'Final DAB bytes')
   r['png_count']=r['count'];orig.rename(out/(r['sha256']+'.zip'))
  tag='dabframes-night-'+sha(expected)[:16]
 else:
  for style,r in receipt['pages'].items():
   orig=out/(style+'.zip');need(fh(orig)==r['sha256'] and orig.stat().st_size==r['bytes'],'Final gallery bytes')
   dest=out/(r['sha256']+'.zip');orig.rename(dest)
  tag='picongallery-v2-'+receipt['source_gallery_sha256'][:16]+'-'+receipt['master_sha256'][:12]
 # Content-address all public output including receipts. No active manifest/sig.
 raw=J(receipt);old=out/(kind+'.json');old.unlink();(out/(sha(raw)+'.receipt.json')).write_bytes(raw)
 return tag,receipt,sha(raw)
def stage(kind,tag,marker,out,receipt,h):
 matches=[]
 for page in range(1,151):
  a=api(f'{API}/releases?per_page=3&page={page}');matches.extend(x for x in a if x['tag_name']==tag)
  if matches or len(a)<3:break
 else:raise ValueError('Draft lookup bound')
 need(len(matches)<=1,'Ambiguous candidate')
 r=matches[0] if matches else api(API+'/releases','POST',{'tag_name':tag,'target_commitish':marker['reviewed_source'],'name':'Warder complete '+kind,'body':'WARDER FULL MASTER REBUILD '+marker['scope_sha256']+'; draft only, no signed pointer activation.','draft':True,'prerelease':True,'make_latest':'false'})
 need(r['draft'] and r['prerelease'] and r['tag_name']==tag and r['target_commitish']==marker['reviewed_source'],'Wrong candidate draft; no modification allowed')
 a=inv(r['id']);files={p.name:p for p in out.iterdir() if p.is_file()}
 need(set(a)<=set(files) and len(files)<=198,'Unexpected candidate draft assets')
 for n,p in sorted(files.items()):
  x=a.get(n)
  if x:
   need(x['state']=='uploaded' and x['size']==p.stat().st_size and x['digest']=='sha256:'+fh(p),'Retained draft differs')
   continue
  gh(['release','upload',tag,str(p),'--repo',REPO]);time.sleep(7.6)
 a=inv(r['id']);need(set(a)==set(files),'Incomplete remote draft')
 for n,p in files.items():need(a[n]['state']=='uploaded' and a[n]['size']==p.stat().st_size and a[n]['digest']=='sha256:'+fh(p),'Remote bytes differ')
 q=api(f'{API}/releases/{r["id"]}');need(q['draft'] and q['prerelease'] and q['tag_name']==tag,'Draft status changed')
 print('NIGHT_ANCILLARY_OUTPUT',kind,r['id'],tag,h,len(files),flush=True)
def main():
 p=argparse.ArgumentParser();p.add_argument('--kind',choices=('aux','weather','dab'),required=True);p.add_argument('--marker',type=Path,required=True);args=p.parse_args()
 marker=read_json(args.marker.read_bytes());from native_stage import gate as retry_gate;retry_gate(marker,args.marker,'.warder-night-ancillary/approve.json','warder-night-ancillary-owner-v1');source_marker={k:marker[k] for k in ('input_release_id','input_tag','manifest_sha256','scope_sha256')};source_marker['reviewed_source']=marker['capsule_source']
 with tempfile.TemporaryDirectory() as td:
  w=Path(td);scope,root=input_files(source_marker,w)
  for n,k in [('v3.json','baseline_v3_sha256'),('v3.json.sig','baseline_v3_sig_sha256')]:
   b=subprocess.check_output(['git','show',marker['reviewed_source']+':catalogue/'+n]);need(sha(b)==scope[k],'Generator source moved signed baseline');(w/n).write_bytes(b)
  Ed25519PublicKey.from_public_bytes(PUB).verify((w/'v3.json.sig').read_bytes(),(w/'v3.json').read_bytes());v=read_json((w/'v3.json').read_bytes())
  for n in ('aux_layers.py','cam_contrast.py','ancillary_render.py','render.py','produce_aux.py','produce_dab.py','prepare_source.py'):shutil.copyfile(HERE/n,root/n)
  shutil.copyfile(HERE/'delta_layer.py',root/'recipe/delta_layer.py')
  env=os.environ.copy();env.pop('GH_TOKEN',None);env.pop('GITHUB_TOKEN',None)
  sources(args.kind,root,w,scope,v);out=w/'output'
  if args.kind=='gallery':subprocess.run([sys.executable,'-EsB',str(root/'prepare_source.py'),'--scope',str(root/'release/scope.json')],cwd=w,env=env,check=True)
  cmd={'aux':['produce_aux.py','--kind','aux'],'weather':['produce_aux.py','--kind','weather'],'dab':['produce_dab.py'],'gallery':['produce_gallery.py']}[args.kind]
  subprocess.run([sys.executable,'-EsB',str(root/cmd[0]),*cmd[1:],'--out',str(out)],cwd=w,env=env,check=True)
  tag,receipt,h=output_receipt(args.kind,root,out);stage(args.kind,tag,marker,out,receipt,h)
if __name__=='__main__':main()
