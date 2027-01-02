#!/usr/bin/env python3
"""Owner-authorized public runner. Reconstruct, verify, stage drafts; never activate."""
import argparse,hashlib,io,json,os,re,shutil,stat,subprocess,sys,tempfile,time,zipfile
from pathlib import Path
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from PIL import Image
HERE=Path(__file__).resolve().parent
REPO='Evolution-by-Warder/Picons-Warder-Evolution-Data';API='repos/'+REPO;RID=1488233238
PUB=bytes.fromhex('6d122b2dc72c25e266804afca50274d43ca6f15d7dfe51c95f7cfe0aeb090bc7')
sha=lambda b:hashlib.sha256(b).hexdigest();fh=lambda p:hashlib.file_digest(p.open('rb'),'sha256').hexdigest()
J=lambda x:json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()
HEX=re.compile(r'[a-f0-9]{64}\Z');COMMIT=re.compile(r'[a-f0-9]{40}\Z')
STYLES=('freeze_frame_dark', 'freeze_frame_mirror', 'freeze_frame_transparent', 'freeze_frame_white', 'glass_black_diamond', 'glass_black_emerald', 'glass_black_gold', 'glass_black_ruby', 'glass_black_sapphire', 'glass_black_silver', 'glass_mirror_glass_diamond', 'glass_mirror_glass_emerald', 'glass_mirror_glass_gold', 'glass_mirror_glass_ruby', 'glass_mirror_glass_sapphire', 'glass_mirror_glass_silver', 'glass_transparent_diamond', 'glass_transparent_emerald', 'glass_transparent_gold', 'glass_transparent_ruby', 'glass_transparent_sapphire', 'glass_transparent_silver', 'glass_white_diamond', 'glass_white_emerald', 'glass_white_gold', 'glass_white_ruby', 'glass_white_sapphire', 'glass_white_silver', 'ice_dark', 'ice_mirror', 'ice_transparent', 'ice_white', 'black', 'mirror_glass', 'transparent', 'white')
MASTERS={f'glass-{family}-{c}.png' for family in ('black','white','mirror','transparent') for c in ('gold','sapphire','ruby','emerald','silver','diamond')}|{f'{f}-{c}.png' for f in ('freeze-frame','ice') for c in ('dark','white','mirror','transparent')}|{f'original-{c}.png' for c in ('black','white','mirror','transparent')}
MARKER_PATH='.warder-night-generation/approve.json'
SCOPE_FIELDS={'correction_sha256','active_transport_sha256','active_transport_bytes','amc_alias','ancillary','al24_alias','base_group_map_sha256','base_membership_sha256','baseline_v3_sha256','baseline_v3_sig_sha256','corrected_refs_sha256','count','dab_duplicate_refs','data_base','final_membership_sha256','format','group_map_sha256','master_manifest_sha256','membership_sha256','new_raw','no_ipk','official_art','original_recipe_transport_sha256','pending_sat_refs','recipe_manifest_sha256','removed_dab_sha256','source_membership_sha256','styles'}
def need(ok,msg):
 if not ok:raise ValueError(msg)
def read_json(raw):
 def pairs(x):
  d={}
  for k,v in x:
   need(k not in d,'Duplicate JSON key');d[k]=v
  return d
 return json.loads(raw,object_pairs_hook=pairs)
def gh(args,out=None):
 if out:
  with out.open('wb') as f:subprocess.run(['gh',*args],stdout=f,stderr=subprocess.PIPE,check=True)
 else:return subprocess.check_output(['gh',*args],stderr=subprocess.PIPE)
def api(path,method=None,fields=None):
 need(path.startswith(API+'/'),'Repo scope')
 args=['api',path]
 if method:args+=['--method',method]
 for k,v in (fields or {}).items():args+=['-F',k+'='+str(v).lower()] if isinstance(v,bool) else ['-f',k+'='+str(v)]
 return read_json(gh(args))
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
def gate(marker,path):
 e=read_json(Path(os.environ['GITHUB_EVENT_PATH']).read_bytes());h=os.environ['GITHUB_SHA']
 need(os.environ.get('GITHUB_ACTIONS')=='true' and os.environ.get('GITHUB_REPOSITORY')==REPO and os.environ.get('GITHUB_REPOSITORY_ID')==str(RID) and os.environ.get('GITHUB_REF')=='refs/heads/main' and os.environ.get('GITHUB_ACTOR_ID')=='44697180' and os.environ.get('GITHUB_EVENT_NAME')=='push' and e['repository']['id']==RID and e['repository']['private'] is False and e['sender']['id']==44697180 and e['after']==h and not e['forced'] and not e['deleted'],'Owner marker event')
 need(path.as_posix()==MARKER_PATH,'Wrong approved marker path')
 need(set(marker)=={'format','reviewed_source','input_release_id','input_tag','manifest_sha256','scope_sha256'} and marker['format']=='warder-night-generation-owner-v1' and marker['reviewed_source']==e['before'],'Exact owner source marker')
 need(COMMIT.fullmatch(marker['reviewed_source']) and type(marker['input_release_id']) is int and marker['input_release_id']>0 and re.fullmatch(r'[A-Za-z0-9_.-]+',marker['input_tag']) and all(HEX.fullmatch(marker[k]) for k in ('manifest_sha256','scope_sha256')),'Invalid marker value')
 need(subprocess.check_output(['git','diff','--name-status',e['before'],e['after']],text=True).strip() in ('A\t'+MARKER_PATH,'M\t'+MARKER_PATH),'Only approval marker')
 need(subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip()==h,'Wrong worktree')
def validate_scope(scope):
 need(set(scope)==SCOPE_FIELDS and scope['format']=='warder-night-generation-scope-v1','Exact scope fields')
 need(scope['count']=={'refs':51114,'selectors':64} and scope['no_ipk'] is True and tuple(scope['styles'])==STYLES,'Unapproved generation coverage')
 need(COMMIT.fullmatch(scope['data_base']) and all(HEX.fullmatch(scope[k]) for k in SCOPE_FIELDS if k.endswith('_sha256')),'Invalid scope digest')
 need(scope['base_group_map_sha256']!=scope['group_map_sha256'] and scope['base_membership_sha256']!=scope['membership_sha256'],'Missing Harmonic repair');need(scope['active_transport_bytes']==52391699 and scope['active_transport_sha256']=='77df37a1a3c3774b7a5519d1ce38de870434f71226b5b3de774cb41b1c80f674','Exact corrected active transport');need(scope['amc_alias']=={'selector':'FREESAT','ref':'1_0_1_7AAB_2CC_600_E080000_0_0_0.png','donor_selector':'08W','donor_ref':'1_0_1_7AAB_2CC_600_E080000_0_0_0.png'},'Exact AMC alias')
 a=scope['al24_alias'];need(a=={'donor_ref':'1_0_1_5E1_A21C_77E_DCA0000_0_0_0.png','donor_selector':'70W','ref':'1_0_1_6AE_3138_13E_820000_0_0_0.png','selector':'130E'},'Wrong AL24 scope')
 d=scope['dab_duplicate_refs'];need(len(d)==81 and all(set(x)=={'selector','ref'} and x['ref'].startswith('4115_') for x in d) and len({(x['selector'],x['ref']) for x in d})==81 and sha(J(d))==scope['removed_dab_sha256'],'Wrong DAB scope pin')
 rows=scope['pending_sat_refs'];need(len(rows)==110 and len({(x['selector'],x['ref']) for x in rows})==110 and all(set(x)=={'selector','ref','operation','source'} and HEX.fullmatch(x['source']) and x['operation'] in ('add','replace') for x in rows),'Wrong original source addition/correction scope')
 need(sum(x['operation']=='add' for x in rows)==98 and sum(x['operation']=='replace' for x in rows)==12,'Wrong original source change count')
 need(len(scope['new_raw'])==3 and all(n==h+'.png' and HEX.fullmatch(h) for n,h in scope['new_raw'].items()),'Invalid new source artwork map')
 need(len(scope['official_art'])==6 and all(re.fullmatch(r'[a-z0-9.-]+\.png',n) and HEX.fullmatch(h) for n,h in scope['official_art'].items()),'Invalid official artwork map')
 need(set(scope['ancillary'])=={'aux-source/'+c+'-sablona.png' for c in ('black','white','mirror')} and all(HEX.fullmatch(h) for h in scope['ancillary'].values()),'Invalid ancillary source pin map')
def extract_capsule(capsule,manifest,marker,work):
 """Strict signed member inventory, byte bounds and safe fixed extraction routes."""
 need(set(manifest)=={'format','scope_sha256','public_source','baseline_v3_sha256','capsule_sha256','capsule_bytes','files'} and manifest['format']=='warder-night-signed-input-v1' and manifest['public_source']==marker['reviewed_source'] and manifest['scope_sha256']==marker['scope_sha256'],'Signed scope format/identity')
 need(type(manifest['capsule_bytes']) is int and 0<manifest['capsule_bytes']<=128*1024*1024 and all(HEX.fullmatch(manifest[k]) for k in ('scope_sha256','baseline_v3_sha256','capsule_sha256')),'Invalid signed capsule bounds')
 need(capsule.stat().st_size==manifest['capsule_bytes'] and fh(capsule)==manifest['capsule_sha256'],'Signed capsule digest differs')
 files=manifest['files'];need(isinstance(files,dict) and len(files)<=64 and all(set(x)=={'sha256','bytes'} and HEX.fullmatch(x['sha256']) and type(x['bytes']) is int and 0<x['bytes']<=128*1024*1024 for x in files.values()) and sum(x['bytes'] for x in files.values())<=140*1024*1024,'Invalid signed member bounds')
 with zipfile.ZipFile(capsule) as z:
  names=z.namelist();need(len(names)==len(set(names))==len(files) and set(names)==set(files),'Exact signed member set')
  def member(n):
   x=files[n];info=z.getinfo(n);need(not info.is_dir() and not stat.S_ISLNK(info.external_attr>>16) and info.file_size==x['bytes'],'Invalid signed ZIP member extent')
   b=z.read(n);need(len(b)==x['bytes'] and sha(b)==x['sha256'],'Signed member digest');return b
  raw=member('scope.json');scope=read_json(raw);need(sha(raw)==marker['scope_sha256'] and scope['baseline_v3_sha256']==manifest['baseline_v3_sha256'],'Signed scope binding');validate_scope(scope)
  raw=member('templates/manifest.json');master=read_json(raw);need(sha(raw)==scope['master_manifest_sha256'] and set(master['templates'])==MASTERS,'Exact Warder master manifest')
  expected={'scope.json':marker['scope_sha256'],'corrected-refs.json':scope['corrected_refs_sha256'],'recipe/manifest.json':scope['recipe_manifest_sha256'],'recipe/active/'+scope['active_transport_sha256']:scope['active_transport_sha256'],'recipe/active/correction.json':scope['correction_sha256'],'templates/manifest.json':scope['master_manifest_sha256']}
  expected.update({'templates/'+n:h for n,h in master['templates'].items()});expected.update({'raw/'+n:h for n,h in scope['new_raw'].items()});expected.update({'official/'+n:h for n,h in scope['official_art'].items()})
  expected.update(scope['ancillary'])
  need(set(files)==set(expected) and all(files[n]['sha256']==h for n,h in expected.items()),'Capsule member pin differs from scope')
  root=work/'picon-new-style-bulk';root.mkdir();(root/'release').mkdir();(root/'recipe'/'approved').mkdir(parents=True)
  for n in sorted(files):
   b=member(n)
   if n in ('scope.json','corrected-refs.json'):p=root/'release'/n
   elif n.startswith('recipe/active/'):p=root/n
   elif n.startswith('recipe/'):p=root/'recipe'/'approved'/Path(n).name
   elif n.startswith('official/'):p=work/'sat-manager-fix'/'source-logos'/Path(n).name
   elif n=='templates/manifest.json':p=root/'warder-master-geometry'/'manifest.json'
   elif n.startswith('templates/'):
    p=root/'warder-master-geometry'/'templates'/Path(n).name
    with Image.open(io.BytesIO(b)) as img:need(img.format=='PNG' and img.size==(220,132) and img.mode=='RGBA','Invalid master image');img.load()
   else:p=root/n
   p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b)
 return scope,root
def input_files(marker,work):
 r=api(f'{API}/releases/{marker["input_release_id"]}');need(r['draft'] and not r['prerelease'] and r['tag_name']==marker['input_tag'] and r['target_commitish']==marker['reviewed_source'],'Input draft identity')
 a=inv(r['id']);need(set(a)=={'manifest.json','manifest.sig','capsule.zip'},'Input asset set')
 get(a['manifest.json'],work/'manifest.json',None,marker['manifest_sha256']);get(a['manifest.sig'],work/'manifest.sig',64)
 raw=(work/'manifest.json').read_bytes();Ed25519PublicKey.from_public_bytes(PUB).verify((work/'manifest.sig').read_bytes(),raw);m=read_json(raw)
 need(type(m.get('capsule_bytes')) is int and 0<m['capsule_bytes']<=128*1024*1024 and HEX.fullmatch(m.get('capsule_sha256','')),'Signed input bound')
 get(a['capsule.zip'],work/'capsule.zip',m['capsule_bytes'],m['capsule_sha256'])
 return extract_capsule(work/'capsule.zip',m,marker,work)
def target(style,marker):
 tag='piconframes-'+style.replace('_','-')+'-'+marker['scope_sha256'][:16];matches=[]
 for page in range(1,151):
  a=api(f'{API}/releases?per_page=3&page={page}');matches.extend(x for x in a if x['tag_name']==tag)
  if matches or len(a)<3:break
 else:raise ValueError('Draft lookup bound')
 need(len(matches)<=1,'Ambiguous candidate draft')
 r=matches[0] if matches else api(API+'/releases','POST',{'tag_name':tag,'target_commitish':marker['reviewed_source'],'name':'Warder full night '+style,'body':'WARDER FULL MASTER REBUILD '+marker['scope_sha256']+'; draft only, no signed pointer activation.','draft':True,'prerelease':True,'make_latest':'false'})
 need(r['draft'] and r['prerelease'] and r['tag_name']==tag and r['target_commitish']==marker['reviewed_source'],'Wrong candidate draft; no modification allowed');return r
def upload(r,style,out,receipt,marker):
 a=inv(r['id']);files={p.name:p for p in out.iterdir() if p.is_file()}
 # Receipt is an independently validated actual output inventory. Content-address it.
 oldname=style+'.json';rp=files.pop(oldname);h=fh(rp);p=out/(h+'.receipt.json');rp.rename(p);files[p.name]=p
 need(set(a)<=set(files) and len(files)<=198,'Unexpected candidate draft assets')
 for n,p in sorted(files.items()):
  x=a.get(n)
  if x:
   need(x['state']=='uploaded' and x['size']==p.stat().st_size and x['digest']=='sha256:'+fh(p),'Retained draft asset differs')
   continue
  gh(['release','upload',r['tag_name'],str(p),'--repo',REPO]);time.sleep(7.6)
 a=inv(r['id']);need(set(a)==set(files),'Incomplete remote draft inventory')
 for n,p in files.items():
  x=a[n];need(x['state']=='uploaded' and x['size']==p.stat().st_size and x['digest']=='sha256:'+fh(p),'Remote distribution bytes differ')
 q=api(f'{API}/releases/{r["id"]}');need(q['draft'] and q['prerelease'] and q['tag_name']==r['tag_name'],'Draft status changed')
 print('NIGHT_OUTPUT',style,r['id'],r['tag_name'],h,len(files),sum(x['png_count'] for x in receipt['packages']),sum(x['bytes'] for x in receipt['packages']),flush=True)
def main():
 p=argparse.ArgumentParser();p.add_argument('--style',choices=STYLES,required=True);p.add_argument('--marker',type=Path,required=True);args=p.parse_args()
 marker=read_json(args.marker.read_bytes());gate(marker,args.marker)
 with tempfile.TemporaryDirectory() as td:
  w=Path(td);scope,root=input_files(marker,w)
  # The reviewed generator commit must retain exactly the same signed baseline data.
  for n,k in [('v3.json','baseline_v3_sha256'),('v3.json.sig','baseline_v3_sig_sha256')]:
   b=subprocess.check_output(['git','show',marker['reviewed_source']+':catalogue/'+n]);need(sha(b)==scope[k],'Generator source moved catalogue baseline')
  for name in ('render.py','prepare_source.py','produce_style.py','active_source_alias_rebind.py','mbc-masr-comedy-20270101.json','active_source_additions.py','sabhah-20270101.json','active_german_rebind.py','german-source-ledger.json'):
   shutil.copyfile(HERE/name,root/name if name=='render.py' else root/'release'/name)
  shutil.copyfile(HERE/'delta_layer.py',root/'recipe'/'delta_layer.py')
  # Renderer receives no GitHub token. Only this stage process uploads exact verified artifacts.
  env=os.environ.copy();env.pop('GH_TOKEN',None);env.pop('GITHUB_TOKEN',None)
  subprocess.run([sys.executable,'-EsB',str(root/'release'/'prepare_source.py'),'--scope',str(root/'release'/'scope.json')],cwd=w,env=env,check=True)
  out=w/'output';subprocess.run([sys.executable,'-EsB',str(root/'release'/'produce_style.py'),'--style',args.style,'--out',str(out)],cwd=w,env=env,check=True)
  receipt=read_json((out/(args.style+'.json')).read_bytes());need(receipt['source_ref_count']==51114 and sum(x['png_count'] for x in receipt['packages'])==51114,'Missing generated coverage')
  r=target(args.style,marker);upload(r,args.style,out,receipt,marker)
if __name__=='__main__':main()
