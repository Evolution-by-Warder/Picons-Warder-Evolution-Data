#!/usr/bin/env python3
"""Replay source identity from verified signed catalogue and approved recipe transport."""
import argparse,collections,concurrent.futures,hashlib,io,json,re,zipfile,urllib.request,urllib.parse,time
from pathlib import Path
from PIL import Image
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
ROOT=Path('picon-new-style-bulk'); J=lambda x:json.dumps(x,ensure_ascii=True,sort_keys=True,separators=(',',':')).encode(); sha=lambda b:hashlib.sha256(b).hexdigest()
PUB=bytes.fromhex('6d122b2dc72c25e266804afca50274d43ca6f15d7dfe51c95f7cfe0aeb090bc7')
REPO='Evolution-by-Warder/Picons-Warder-Evolution-Data'; RAW='https://raw.githubusercontent.com/'+REPO+'/'; RELEASES='https://github.com/'+REPO+'/releases/download/'
REF=re.compile(r'[A-F0-9]+(?:_[A-F0-9]+){9}\.png\Z')
def need(x,msg):
 if not x:raise ValueError(msg)
class Redirect(urllib.request.HTTPRedirectHandler):
 def redirect_request(self,req,fp,code,msg,headers,new):
  u=urllib.parse.urlparse(new);need(u.scheme=='https' and u.hostname in ('github.com','release-assets.githubusercontent.com','objects.githubusercontent.com','raw.githubusercontent.com'),'Untrusted redirect')
  return super().redirect_request(req,fp,code,msg,headers,new)
def read(url,maxbytes,expected):
 for i in range(3):
  try:
   with urllib.request.build_opener(Redirect()).open(urllib.request.Request(url,headers={'User-Agent':'Warder exact source','Accept-Encoding':'identity'}),timeout=120) as r:b=r.read(maxbytes+1)
   need(len(b)<=maxbytes and sha(b)==expected,'Exact source integrity '+url);return b
  except OSError:
   if i==2:raise
   time.sleep(2**i)
def from_signed_base(scope,raw,sig):
 Ed25519PublicKey.from_public_bytes(PUB).verify(sig,raw)
 need(sha(raw)==scope['baseline_v3_sha256'],'current V3 differs')
 v=json.loads(raw);rows=[r for r in v['channels'] if r['family']=='channel-transparent' and r['resolution']=='220x132'];out=ROOT/'raw';out.mkdir(exist_ok=True,parents=True)
 def worker(row):
  h=row['sha256'];size=v['assets'][h];tag=v['asset_release_tags'].get(h,v['release_tag']);need(re.fullmatch(r'[A-Za-z0-9_.-]+',tag) and 0<size<=240*1024*1024,'Source archive bound')
  source=ROOT/'source'/(h+'.zip');source.parent.mkdir(exist_ok=True)
  if source.exists():b=source.read_bytes();need(len(b)==size and sha(b)==h,'Cached source archive')
  else:b=read(RELEASES+tag+'/'+h+'.zip',size,h);need(len(b)==size,'Source size')
  values={}
  with zipfile.ZipFile(io.BytesIO(b)) as z:
   names=z.namelist();need(len(names)==len(set(names)) and z.testzip() is None,'Source zip')
   for n in names:
    need(REF.fullmatch(n),'Invalid original picon reference')
    data=z.read(n);h=sha(data);im=Image.open(io.BytesIO(data));need(im.format=='PNG' and im.size==(220,132) and im.convert('RGBA').getchannel('A').getbbox(),'Invalid original')
    target=out/(h+'.png')
    # Atomic write; identical originals can be shared by multiple source archives.
    if not target.exists():
     import tempfile,os
     with tempfile.NamedTemporaryFile(dir=out,delete=False) as t:t.write(data);tmp=t.name
     os.replace(tmp,target)
    values[n]=h
  return row['selector_id'],values
 source=collections.defaultdict(dict)
 with concurrent.futures.ThreadPoolExecutor(8) as pool:
  for s,values in pool.map(worker,rows):
   need(not set(source[s])&set(values),'Duplicate original reference');source[s].update(values)
 need(len(source)==64 and sum(map(len,source.values()))==51095 and sha(J(source))==scope['source_membership_sha256'],'Original membership differs')
 return source
def prepare(scope,original,oldmanifest,transport):
 need(sha(transport.read_bytes())==scope['active_transport_sha256'],'verified prior layers')
 with zipfile.ZipFile(transport) as z:
  records=json.loads(z.read('records.json'))['records'];old={}
  for s,fs in oldmanifest['selectors'].items():
   old[s]={}
   for f,ix in fs.items():
    b=z.read(ix['sha256']);need(sha(b)==ix['sha256'] and len(b)==ix['bytes'],'Old exact layer index')
    old[s][f]={n:{'source':v['source_sha256'],'layer':v['sha256']} for n,v in json.loads(b).items()}
 (ROOT/'recipe'/'approved-records.json').write_bytes(J(records))
 defaults=collections.defaultdict(collections.Counter)
 for s,g in old.items():
  for f,d in g.items():
   for n,a in d.items():defaults[f,a['source']][a['layer']]+=1
 # preserve exact old traversal ordering: compact JSON keys are sorted
 special={(r['selector'],r['ref']):r['name'] for r in json.loads((ROOT/'release'/'corrected-refs.json').read_bytes())}
 for p in scope['pending_sat_refs']:
  s,n,h=p['selector'],p['ref'],p['source'];need((n in original[s])==(p['operation']=='replace'),'Pending exact SAT identity')
  need(sha((ROOT/'raw'/(h+'.png')).read_bytes())==h,'Approved SAT original')
  original[s][n]=h
 groups={};membership={}
 for s,d in sorted(original.items()):
  membership[s]={}
  for n,h in sorted(d.items()):
   chosen={}
   for f in ('black','white','mirror_glass'):
    prev=old.get(s,{}).get(f,{}).get(n)
    if (s,n) in special:chosen[f]='official:'+special[s,n]
    elif prev and prev['source']==h:chosen[f]=prev['layer']
    elif defaults[f,h]:chosen[f]=defaults[f,h].most_common(1)[0][0]
    else:chosen[f]='raw'
   g={'source':h,'layers':chosen};k=sha(J(g));groups[k]=g;membership[s][n]=k
 
 need(sha(J(groups))==scope['base_group_map_sha256'] and sha(J(membership))==scope['base_membership_sha256'],'Historical recipe replay differs')
 correction_file=ROOT/'recipe/active/correction.json';need(sha(correction_file.read_bytes())==scope['correction_sha256'],'Exact approved source correction')
 correction=json.loads(correction_file.read_bytes());need(correction['active_transport_sha256']==scope['active_transport_sha256'] and correction['removed_references']==0,'Exact corrected transport')
 for row in correction['corrected_groups']:
  old_key,new_key=row['old_group'],row['new_group'];need(old_key in groups and new_key not in groups and sha(J(row['new_group_record']))==new_key,'Exact repaired source record')
  old_group=groups.pop(old_key);need(old_group['source']==row['source_sha256'],'Repair source identity')
  need({(s,n) for s,d in membership.items() for n,k in d.items() if k==old_key}=={tuple(x) for x in row['references']},'Repair exact references')
  groups[new_key]=row['new_group_record']
  for s,n in row['references']:membership[s][n]=new_key
 for key in correction['removed_layer_sha256']:
  r=records.pop('mirror_glass/'+key);need(r['patch_sha256']==correction['removed_patch_sha256'],'Retired layer patch')
 need(not any(r.get('patch_sha256')==correction['removed_patch_sha256'] for r in records.values()),'Retired patch present')
 need(sha(J(records))==correction['new_input_sha256']['records'],'Corrected records digest')
 (ROOT/'recipe/approved-records.json').write_bytes(J(records))
 need(sha(J(groups))==scope['group_map_sha256'] and sha(J(membership))==scope['membership_sha256'],'Corrected exact membership')
 (ROOT/'render-groups.json').write_bytes(J(groups));(ROOT/'render-membership.json').write_bytes(J(membership))
 print('Exact recipe ready: ',len(groups),sum(map(len,membership.values())),flush=True)
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--scope',type=Path,required=True);a=p.parse_args()
 scope=json.loads(a.scope.read_bytes());old_manifest_path=ROOT/'recipe'/'approved'/'manifest.json';old_manifest=json.loads(old_manifest_path.read_bytes());transport=ROOT/'recipe'/'active'/scope['active_transport_sha256']
 need(sha(old_manifest_path.read_bytes())==scope['recipe_manifest_sha256'],'Approved prior recipe manifest differs')
 need(sha((ROOT/'release'/'corrected-refs.json').read_bytes())==scope['corrected_refs_sha256'],'Exact official correction inventory differs')
 base=scope['data_base'];raw=read(RAW+base+'/catalogue/v3.json',4*1024*1024,scope['baseline_v3_sha256'])
 sig=read(RAW+base+'/catalogue/v3.json.sig',64,scope['baseline_v3_sig_sha256'])
 src=from_signed_base(scope,raw,sig)
 Path('v3.json').write_bytes(raw);Path('v3.json.sig').write_bytes(sig)
 prepare(scope,src,old_manifest,transport)
