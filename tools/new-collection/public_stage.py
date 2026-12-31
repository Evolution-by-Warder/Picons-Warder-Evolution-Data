#!/usr/bin/env python3
"""Public free CI: recreate exact approved archives and stage them, never update signed pointers."""
import argparse,hashlib,json,os,re,shutil,subprocess,sys,tempfile,time,zipfile
from pathlib import Path
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
HERE=Path(__file__).resolve().parent
REPO='Evolution-by-Warder/Picons-Warder-Evolution-Data';API='repos/'+REPO;RID=1488233238
PUB=bytes.fromhex('6d122b2dc72c25e266804afca50274d43ca6f15d7dfe51c95f7cfe0aeb090bc7')
sha=lambda b:hashlib.sha256(b).hexdigest()
fh=lambda p:hashlib.file_digest(p.open('rb'),'sha256').hexdigest()
def need(x,msg):
 if not x:raise ValueError(msg)
def gh(args,out=None):
 if out:
  with out.open('wb') as f:subprocess.run(['gh',*args],stdout=f,stderr=subprocess.PIPE,check=True)
 else:return subprocess.check_output(['gh',*args],stderr=subprocess.PIPE)
def api(path,method=None,fields=None):
 need(path.startswith(API+'/'),'Repo scope')
 args=['api',path]
 if method:args+=['--method',method]
 for k,v in (fields or {}).items():args+=['-F',k+'='+str(v).lower()] if isinstance(v,bool) else ['-f',k+'='+str(v)]
 return json.loads(gh(args))
def inv(rid):
 result={}
 for n in (1,2,3):
  page=api(f'{API}/releases/{rid}/assets?per_page=100&page={n}')
  for a in page:need(a['name'] not in result,'Duplicate asset');result[a['name']]=a
  if len(page)<100:break
 need(len(result)<=198,'Asset count limit');return result
def get(a,target,n,digest=None):
 need(a['size']==n or (n is None and 0<a['size']<=4*1024*1024),'Asset size')
 gh(['api',f'{API}/releases/assets/{a["id"]}','-H','Accept: application/octet-stream'],target)
 need(target.stat().st_size==a['size'] and a['digest']=='sha256:'+fh(target) and (digest is None or fh(target)==digest),'Exact input asset')
def gate(marker):
 e=json.loads(Path(os.environ['GITHUB_EVENT_PATH']).read_bytes())
 need(os.environ.get('GITHUB_REPOSITORY')==REPO and os.environ.get('GITHUB_REPOSITORY_ID')==str(RID) and os.environ.get('GITHUB_REF')=='refs/heads/main' and os.environ.get('GITHUB_ACTOR_ID')=='44697180' and os.environ.get('GITHUB_EVENT_NAME')=='push' and e['repository']['id']==RID and e['repository']['private'] is False and e['sender']['id']==44697180 and e['after']==os.environ['GITHUB_SHA'] and not e['forced'] and not e['deleted'],'Owner marker event')
 need(set(marker)=={'format','reviewed_source','input_release_id','input_tag','manifest_sha256','scope_sha256'} and marker['format']=='warder-new-collection-generation-owner-v1' and marker['reviewed_source']==e['before'],'Exact source marker')
 need(subprocess.check_output(['git','diff','--name-status',e['before'],e['after']],text=True).strip() in ('A\t.warder-new-collection/approve.json','M\t.warder-new-collection/approve.json'),'Only approval marker')
def input_files(marker,work):
 r=api(f'{API}/releases/{marker["input_release_id"]}');need(r['draft'] and not r['prerelease'] and r['tag_name']==marker['input_tag'] and r['target_commitish']==marker['reviewed_source'],'Input draft identity')
 a=inv(r['id']);need(set(a)=={'manifest.json','manifest.sig','capsule.zip'},'Input asset set')
 get(a['manifest.json'],work/'manifest.json',None,marker['manifest_sha256']);get(a['manifest.sig'],work/'manifest.sig',64)
 raw=(work/'manifest.json').read_bytes();Ed25519PublicKey.from_public_bytes(PUB).verify((work/'manifest.sig').read_bytes(),raw);m=json.loads(raw)
 need(m['format']=='warder-new-collection-signed-input-v1' and m['scope_sha256']==marker['scope_sha256'] and m['public_source']==marker['reviewed_source'] and 0<m['capsule_bytes']<=128*1024*1024,'Signed capsule scope')
 get(a['capsule.zip'],work/'capsule.zip',m['capsule_bytes'],m['capsule_sha256'])
 root=work/'picon-new-style-bulk';root.mkdir();(root/'release').mkdir();(root/'recipe'/'approved').mkdir(parents=True)
 with zipfile.ZipFile(work/'capsule.zip') as z:
  need(set(z.namelist())==set(m['files']) and len(z.namelist())==len(m['files']),'Exact capsule inventory')
  for n,x in m['files'].items():
   need(re.fullmatch(r'(scope\.json|corrected-refs\.json|(?:templates|raw|official|recipe|expected)/[A-Za-z0-9_.-]+)',n) and 0<x['bytes']<=128*1024*1024,'Safe input name')
   b=z.read(n);need(len(b)==x['bytes'] and sha(b)==x['sha256'],'Signed input hash')
   if n in ('scope.json','corrected-refs.json'):p=root/'release'/n
   elif n.startswith('recipe/'):p=root/'recipe'/'approved'/Path(n).name
   elif n.startswith('official/'):p=work/'sat-manager-fix'/'source-logos'/Path(n).name
   else:p=root/n
   p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b)
 scope=json.loads((root/'release'/'scope.json').read_bytes());need(sha((root/'release'/'scope.json').read_bytes())==marker['scope_sha256'] and scope['baseline_v3_sha256']==m['baseline_v3_sha256'],'Scope identity')
 need(len(scope['expected_receipts'])==14 and scope['count']['refs']==51193,'Complete style scope')
 return scope,root
def target(style,scope,marker):
 if style in scope['mirror_releases']:
  r=scope['mirror_releases'][style];q=api(f'{API}/releases/{r["id"]}')
  need(q['tag_name']==r['tag'] and not q['draft'] and not q['prerelease'],'Existing Mirror tag differs')
  return q
 tag='warder-collection-'+style+'-'+marker['scope_sha256'][:16];matches=[]
 for page in range(1,151):
  a=api(f'{API}/releases?per_page=3&page={page}');matches.extend(x for x in a if x['tag_name']==tag)
  if matches or len(a)<3:break
 need(len(matches)<=1,'Ambiguous candidate release')
 r=matches[0] if matches else api(API+'/releases','POST',{'tag_name':tag,'target_commitish':os.environ['GITHUB_SHA'],'name':'Warder '+style,'body':'WARDER COMPLETE COLLECTION '+marker['scope_sha256'],'draft':True,'prerelease':True,'make_latest':'false'})
 need(r['draft'] and r['prerelease'] and r['tag_name']==tag,'Wrong candidate');return r
def upload(r,style,out,receipt,scope,marker):
 a=inv(r['id']);files={p.name:p for p in out.iterdir() if p.is_file()}
 # Use content-addressed receipt name so existing releases and signed older URLs stay intact.
 oldname=style+'.json';rp=files.pop(oldname);h=fh(rp);p=out/(h+'.receipt.json');rp.rename(p);files[p.name]=p
 need(len(set(a)|set(files))<=198,'Mirror asset capacity')
 for n,p in sorted(files.items()):
  x=a.get(n)
  if x:
   need(x['state']=='uploaded' and x['size']==p.stat().st_size and x['digest']=='sha256:'+fh(p),'Retained asset differs')
   continue
  gh(['release','upload',r['tag_name'],str(p),'--repo',REPO])
  # Pacing aligns with existing public project release flow.
  time.sleep(7.6)
 a=inv(r['id'])
 for n,p in files.items():
  x=a[n];need(x['state']=='uploaded' and x['size']==p.stat().st_size and x['digest']=='sha256:'+fh(p),'Remote distribution bytes differ')
 print('COLLECTION_OUTPUT',style,r['id'],r['tag_name'],h,len(files),sum(x['png_count'] for x in receipt['packages']),flush=True)
def main():
 p=argparse.ArgumentParser();p.add_argument('--style',required=True);p.add_argument('--marker',type=Path,required=True);args=p.parse_args()
 marker=json.loads(args.marker.read_bytes());gate(marker)
 with tempfile.TemporaryDirectory() as td:
  w=Path(td);scope,root=input_files(marker,w)
  style=args.style;sid='glass_mirror_glass_'+style[7:] if style.startswith('mirror_') else style
  need(sid+'.json' in scope['expected_receipts'],'Style not approved')
  for name in ('render.py','prepare_source.py','produce_style.py'):
   shutil.copyfile(HERE/name,root/name if name=='render.py' else root/'release'/name)
  shutil.copyfile(HERE/'delta_layer.py',root/'recipe'/'delta_layer.py')
  env=os.environ.copy();env.pop('GH_TOKEN',None);env.pop('GITHUB_TOKEN',None)
  subprocess.run([sys.executable,str(root/'release'/'prepare_source.py'),'--scope',str(root/'release'/'scope.json')],cwd=w,env=env,check=True)
  out=w/'output';expected=root/'expected'/(sid+'.json')
  subprocess.run([sys.executable,str(root/'release'/'produce_style.py'),'--scope',str(root/'release'/'scope.json'),'--style',style,'--expected',str(expected),'--out',str(out)],cwd=w,env=env,check=True)
  r=target(sid,scope,marker);upload(r,sid,out,json.loads(expected.read_bytes()),scope,marker)
if __name__=='__main__':main()
