#!/usr/bin/env python3
"""Public-repository draft-only orchestration. Uses repository GITHUB_TOKEN via gh."""
import argparse,hashlib,json,os,re,subprocess,tempfile,shutil,time,zipfile
from pathlib import Path
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
import produce,transport
REPO='Evolution-by-Warder/Picons-Warder-Evolution-Data'
REPO_ID='1488233238'
OWNER_ID='44697180'
ROOT='repos/'+REPO
# Existing pinned data authority; public key only (not a credential).
PUBLIC_KEY=bytes.fromhex('6d122b2dc72c25e266804afca50274d43ca6f15d7dfe51c95f7cfe0aeb090bc7')
KEY_SHA='6074b05dee289e949d9716f3562938d818e693d53959fddeba20dd33034a0b63'
assert hashlib.sha256(PUBLIC_KEY).hexdigest()==KEY_SHA
HEX=re.compile(r'[a-f0-9]{64}\Z')
TAG=re.compile(r'piconframes-(?:input|black|white|mirror_glass)(?:-[a-z]+)?-[a-f0-9]{16}\Z')
MAX_RELEASE_ASSETS=198
MAX_INDEX_BUNDLE=8*1024*1024
CREATION_INTERVAL=7.6
next_creation_at=0.0

def reserve_creations(count):
 global next_creation_at
 now=time.monotonic()
 if next_creation_at>now:time.sleep(next_creation_at-now)
 next_creation_at=time.monotonic()+CREATION_INTERVAL*count

def finish_pacing():
 delay=next_creation_at-time.monotonic()
 if delay>0:time.sleep(delay)

def check(ok,msg):
 if not ok:raise ValueError(msg)
def verify(raw,sig):
 try:Ed25519PublicKey.from_public_bytes(PUBLIC_KEY).verify(sig,raw);return True
 except Exception:return False

def gh(args,output=None):
 # Never print token or raw API stderr; gh authenticates using GITHUB_TOKEN
 # supplied only as environment. No arbitrary shell evaluation.
 try:
  if output is None:
   return subprocess.check_output(['gh',*args],stderr=subprocess.PIPE)
  with open(output,'wb') as out:
   subprocess.run(['gh',*args],stdout=out,stderr=subprocess.PIPE,check=True)
 except subprocess.CalledProcessError as e:
  detail=(e.stderr or b'').decode('utf-8','replace').lower()
  if any(k in detail for k in ('rate limit','retry-after','http 429','secondary rate')):
   raise RuntimeError('GitHub rate bound reached; stop safely and resume exact existing drafts after allowed interval') from None
  raise RuntimeError('GitHub API/asset operation failed (no credential output)') from None

def api(path,method=None,fields=None):
 check(path.startswith(ROOT+'/'),'API repository scope')
 args=['api',path]
 if method:args+=['--method',method]
 for k,v in (fields or {}).items():
  args += ['-F',k+'='+str(v).lower()] if isinstance(v,bool) else ['-f',k+'='+str(v)]
 return json.loads(gh(args))
def exact_release(rid):
 check(type(rid) is int and rid>0,'release identity')
 return api(f'{ROOT}/releases/{rid}')
def assets(rid):
 out={}
 for page in range(1,4):
  rows=api(f'{ROOT}/releases/{rid}/assets?per_page=100&page={page}')
  check(isinstance(rows,list),'asset list')
  for a in rows:
   n=a['name'];check(n not in out,'duplicate asset name');out[n]=a
  if len(rows)<100:break
 check(len(out)<=MAX_RELEASE_ASSETS,'asset inventory bound')
 return out
def read_asset(asset,path,max_bytes,sha=None):
 check(0<asset['size']<=max_bytes,'asset size')
 if sha:check(asset.get('digest')=='sha256:'+sha,'server asset digest')
 gh(['api',f'{ROOT}/releases/assets/{asset["id"]}','-H','Accept: application/octet-stream'],path)
 check(path.stat().st_size==asset['size'],'replayed asset size')
 if sha:
  with path.open('rb') as src:check(hashlib.file_digest(src,'sha256').hexdigest()==sha,'replayed asset digest')
 return path

def guard(marker):
 check(os.environ.get('GITHUB_REPOSITORY')==REPO and os.environ.get('GITHUB_REPOSITORY_ID')==REPO_ID,'repository identity')
 check(os.environ.get('GITHUB_REF')=='refs/heads/main' and os.environ.get('GITHUB_ACTOR_ID')==OWNER_ID,'owner/ref identity')
 e=json.loads(Path(os.environ['GITHUB_EVENT_PATH']).read_bytes())
 check(os.environ.get('GITHUB_EVENT_NAME')=='push' and e['repository']['id']==int(REPO_ID) and e['repository']['private'] is False and e['sender']['id']==int(OWNER_ID) and e['after']==os.environ['GITHUB_SHA'] and not e['forced'] and not e['deleted'],'owner marker event identity')
 changed=subprocess.check_output(['git','diff','--name-status',e['before'],e['after']],text=True).strip()
 check(changed in ('A\t.warder-frame-generation/approve.json','M\t.warder-frame-generation/approve.json'),'owner marker must be only changed path')
 check(set(marker)=={'format','reviewed_source','input_release_id','input_tag','input_manifest_sha256','catalogue_sha256','approval_receipt_sha256'},'marker schema')
 check(re.fullmatch(r'[a-f0-9]{40}',marker['reviewed_source']) and marker['reviewed_source']==e['before'],'exact reviewed public generator source')
 check(marker['format']=='warder-frame-generation-owner-marker-v1','marker format')
 for k in ('input_manifest_sha256','catalogue_sha256','approval_receipt_sha256'):check(HEX.fullmatch(marker[k]),'marker digest')
 check(marker['input_tag']=='piconframes-input-'+marker['input_manifest_sha256'][:16],'input tag identity')
 # Input catalogue must be the same active signed V3 at this checkout.
 data=Path('catalogue/v3.json').read_bytes();sig=Path('catalogue/v3.json.sig').read_bytes()
 check(produce.sha(data)==marker['catalogue_sha256'] and verify(data,sig),'active base catalogue unchanged')
def input_manifest(marker,tmp):
 rel=exact_release(marker['input_release_id'])
 check(rel.get('draft') is True and rel['tag_name']==marker['input_tag'],'input must remain exact draft')
 inv=assets(rel['id'])
 path=read_asset(inv['manifest.json'],tmp/'manifest.json',produce.MAX_MANIFEST,marker['input_manifest_sha256'])
 sig=read_asset(inv['manifest.sig'],tmp/'manifest.sig',64)
 raw=path.read_bytes();signature_bytes=sig.read_bytes();check(len(signature_bytes)==64 and verify(raw,signature_bytes),'input data authority signature')
 doc=json.loads(raw,object_pairs_hook=produce.pairs)
 check(doc['state']=='APPROVED_COMPLETE' and doc['format']=='warder-approved-frame-input-v1' and doc['held_count']==0,'input incomplete')
 check(doc['catalogue_sha256']==marker['catalogue_sha256'] and doc['approval_receipt_sha256']==marker['approval_receipt_sha256'],'input owner binding')
 check(len(doc['selectors'])==57 and set(doc['frames'])=={'glass_'+f+'_'+c for f in produce.FAMS for c in produce.COLORS},'input scope')
 for selector,g in doc['selectors'].items():check(set(g)==set(produce.FAMS),'selector family coverage')
 return raw,signature_bytes,doc,inv

def output_tag(marker,f,c):return f'piconframes-{f}-{c}-{marker["input_manifest_sha256"][:16]}'
def release_body(marker,style):return 'WARDER FRAME CANDIDATE\n'+marker['input_manifest_sha256']+'\n'+marker['catalogue_sha256']+'\n'+style+'\nDRAFT UNTIL PRIVATE SIGNER ACTIVATION'
def find_output(tag):
 # Authenticated list releases sees draft; do not infer absent from tag 404.
 for page in range(1,21):
  rows=api(f'{ROOT}/releases?per_page=100&page={page}')
  matches=[x for x in rows if x['tag_name']==tag]
  if matches:
   check(len(matches)==1,'ambiguous release');return matches[0]
  if len(rows)<100:return None
 raise ValueError('release inventory pagination bound')
def prepare(marker):
 with tempfile.TemporaryDirectory() as t0:
  raw,s,doc,inv=input_manifest(marker,Path(t0))
  check(isinstance(s,bytes) and len(s)==64 and verify(raw,s),'verified input signature returned intact')
  print('SIGNED INPUT VERIFIED',produce.sha(raw),produce.sha(s),flush=True)
  for f in produce.FAMS:
   for c in produce.COLORS:
    tag=output_tag(marker,f,c);style='glass_'+f+'_'+c;body=release_body(marker,style)
    prior=find_output(tag)
    if prior is None:
     reserve_creations(1)
     prior=api(f'{ROOT}/releases','POST',{'tag_name':tag,'name':style,'body':body,'draft':True,'prerelease':True,'target_commitish':os.environ['GITHUB_SHA']})
    check(prior.get('draft') is True and prior['tag_name']==tag and prior['body']==body,'output candidate collision/not draft')
 finish_pacing()
 print('PREPARED 18 exact output drafts; no pointers changed')
def fetch_obj(inv,objects,rec,limit):
 h=rec['sha256'];check(HEX.fullmatch(h),'object digest identity')
 path=objects/h
 if path.exists():produce.obj(path,rec,limit);return path
 asset=inv.get(h);check(asset is not None and asset['size']==rec['bytes'],'object missing or wrong size')
 return read_asset(asset,path,limit,h)

def upload_verified(rel,paths):
 # Never upload to a published release. Recheck draft + marker identity
 # before mutation; no --clobber or delete. Existing exact asset reused.
 rid=rel['id'];current=exact_release(rid)
 check(current.get('draft') is True and current['tag_name']==rel['tag_name'] and current['body']==rel['body'],'draft changed')
 inv=assets(rid)
 check(len(set(inv)|{p.name for p in paths})<=MAX_RELEASE_ASSETS,'draft asset hard cap')
 pending=[]
 for p in paths:
  with p.open('rb') as f:h=hashlib.file_digest(f,'sha256').hexdigest()
  if p.name in inv:
   a=inv[p.name];check(a['digest']=='sha256:'+h and a['size']==p.stat().st_size,'existing asset differs')
   continue
  pending.append((p,h))
 # Bounded batches minimize repeated release inventory API requests. Each
 # batch is verified by exact server metadata. On interrupted upload the
 # next run accepts only exact existing bytes; no clobber or deletion.
 for i in range(0,len(pending),10):
  batch=pending[i:i+10]
  current=exact_release(rid)
  check(current.get('draft') is True and current['tag_name']==rel['tag_name'] and current['body']==rel['body'],'draft changed')
  reserve_creations(len(batch))
  gh(['release','upload',rel['tag_name'],*[str(p) for p,h in batch],'--repo',REPO])
  rows=assets(rid)
  for p,h in batch:
   a=rows.get(p.name);check(a and a['digest']=='sha256:'+h and a['size']==p.stat().st_size,'uploaded asset digest differs')
  inv=rows
  # One job at a time; reservation persists across colors and receipts.

 return inv
def bundle_indexes(out,receipt):
 # Index bytes stay content-addressed exactly as produced; bundle only reduces
 # GitHub asset creations. Deterministic stored ZIP with sorted unique names.
 expected={}
 for p in receipt['packages']:
  r=p['index'];n=r['sha256']+'.json';old=expected.setdefault(n,r)
  check(old==r,'conflicting exact index metadata')
 path=out/'index-bundle.tmp'
 with zipfile.ZipFile(path,'x',compression=zipfile.ZIP_STORED) as z:
  for n,r in sorted(expected.items()):
   b=(out/n).read_bytes();check(len(b)==r['bytes'] and produce.sha(b)==r['sha256'],'exact generated index bytes')
   info=zipfile.ZipInfo(n,(1980,1,1,0,0,0));info.external_attr=0o100644<<16;z.writestr(info,b)
 h=hashlib.file_digest(path.open('rb'),'sha256').hexdigest();size=path.stat().st_size;check(0<size<=MAX_INDEX_BUNDLE,'index bundle size bound')
 final=out/(h+'.picon-index.zip');path.rename(final)
 receipt['index_bundle']={'sha256':h,'bytes':size}
 # No individual index assets are uploaded; local index bytes were verified.
 return final
def verify_index_bundle(path,receipt):
 r=receipt['index_bundle'];check(path.stat().st_size==r['bytes'] and hashlib.file_digest(path.open('rb'),'sha256').hexdigest()==r['sha256'],'exact index bundle digest/size')
 expected={p['index']['sha256']+'.json':p['index'] for p in receipt['packages']}
 with zipfile.ZipFile(path) as z:
  names=z.namelist();check(len(names)==len(set(names)) and set(names)==set(expected) and z.testzip() is None,'index bundle exact inventory/CRC')
  for i in z.infolist():
   r=expected[i.filename];check(i.file_size==r['bytes'] and 0<i.file_size<=produce.MAX_INDEX and i.compress_type==zipfile.ZIP_STORED,'index member bounds')
   b=z.read(i);check(produce.sha(b)==r['sha256'],'exact bundled index digest')
 return True
def receipt_inventory(rel,receipt,doc,style,local_bundle=None,receipt_uploaded=True):
 check(receipt['style']==style and receipt['state']=='UNSIGNED_OUTPUT_AWAITING_OWNER_SIGNER','receipt type')
 check(receipt['catalogue_sha256']==doc['catalogue_sha256'],'receipt base')
 inv=assets(rel['id']);counts={};expected=set()
 for p in receipt['packages']:
  check(p['style']==style and p['resolution']=='220x132','package scope')
  counts[p['selector_id']]=counts.get(p['selector_id'],0)+p['png_count']
  n=p['sha256']+'.zip';a=inv.get(n);check(a and a['size']==p['bytes'] and a['digest']=='sha256:'+p['sha256'],'receipt archive missing/differs');expected.add(n)
 r=receipt['index_bundle'];check(HEX.fullmatch(r['sha256']) and type(r['bytes']) is int and 0<r['bytes']<=MAX_INDEX_BUNDLE,'index bundle receipt')
 n=r['sha256']+'.picon-index.zip';a=inv.get(n);check(a and a['size']==r['bytes'] and a['digest']=='sha256:'+r['sha256'],'receipt index bundle missing/differs');expected.add(n)
 if local_bundle is None:
  with tempfile.TemporaryDirectory(prefix='frame-index-readback-') as td:
   path=read_asset(a,Path(td)/n,MAX_INDEX_BUNDLE,r['sha256']);verify_index_bundle(path,receipt)
 else:verify_index_bundle(local_bundle,receipt)
 if receipt_uploaded:
  n=style+'-receipt.json';raw=produce.jsonbytes(receipt);a=inv.get(n);check(a and a['size']==len(raw) and a['digest']=='sha256:'+produce.sha(raw),'exact receipt metadata');expected.add(n)
 check(set(inv)==expected,'unexpected output draft assets')
 family=style.removeprefix('glass_').rsplit('_',1)[0]
 check(counts=={s:g[family]['png_count'] for s,g in doc['selectors'].items()},'receipt complete reference count')
 return inv

def run_family(marker,family):
 check(family in produce.FAMS,'family')
 with tempfile.TemporaryDirectory(prefix='frame-input-') as t0:
  root=Path(t0);objects=root/'objects';objects.mkdir();raw,s,doc,inv=input_manifest(marker,root)
  bundles=set();layer_hashes=set();trans=None
  if 'delta_transport' in doc:
   tr=doc['delta_transport'];tpath=fetch_obj(inv,objects,tr,transport.MAX_TRANSPORT)
   base=json.loads(Path('catalogue/v3.json').read_bytes(),object_pairs_hook=produce.pairs)
   trans=transport.Transport(tpath,tr,base,objects,root/'source-cache',family)
   check(trans.records['base_catalogue_sha256']==marker['catalogue_sha256'],'delta base catalogue')
  for selector,group in doc['selectors'].items():
   rec=group[family]
   if trans:trans.exact_object(rec,produce.MAX_INDEX);path=objects/rec['sha256']
   else:path=fetch_obj(inv,objects,rec,produce.MAX_INDEX)
   ix=json.loads(path.read_bytes(),object_pairs_hook=produce.pairs)
   check(len(ix)==rec['png_count'],'exact source index count')
   if not trans:bundles.update(x['bundle_sha256'] for x in ix.values())
   layer_hashes.update(x['sha256'] for x in ix.values())
  if trans:trans.preload(layer_hashes)
  else:
   for h in sorted(bundles):fetch_obj(inv,objects,doc['bundles'][h],produce.MAX_BUNDLE)
  for color in produce.COLORS:
   tag=output_tag(marker,family,color);style='glass_'+family+'_'+color
   rel=find_output(tag);check(rel and rel['draft'] and rel['body']==release_body(marker,style),'exact output draft required')
   inv2=assets(rel['id']);receipt_name=style+'-receipt.json'
   if receipt_name in inv2:
    path=read_asset(inv2[receipt_name],root/receipt_name,4*1024*1024)
    receipt=json.loads(path.read_bytes());check(receipt['source_manifest_sha256']==marker['input_manifest_sha256'],'receipt source')
    receipt_inventory(rel,receipt,doc,style);print(style,'already complete exact draft receipt verified');continue
   if trans:trans.exact_object(doc['frames'][style],produce.MAX_INPUT)
   else:fetch_obj(inv,objects,doc['frames'][style],produce.MAX_INPUT)
   with tempfile.TemporaryDirectory(prefix='frame-output-') as out0:
    out=Path(out0)
    if trans:
     frame=produce.image(produce.obj(objects/doc['frames'][style]['sha256'],doc['frames'][style],produce.MAX_INPUT))
     def from_delta(h):
      return produce.render(frame,produce.image(trans.layer(h)),family)
    else:from_delta=None
    receipt=produce.run(raw,verify,s,objects,out,family,color,reuse_layer=from_delta)
    bundle=bundle_indexes(out,receipt);verify_index_bundle(bundle,receipt)
    check(len(receipt['packages'])+2<=MAX_RELEASE_ASSETS,'scope would exceed protected 198 asset cap')
    (out/receipt_name).write_bytes(produce.jsonbytes(receipt))
    paths=sorted({out/(p['sha256']+'.zip') for p in receipt['packages']}|{bundle})
    upload_verified(rel,paths)
    receipt_inventory(rel,receipt,doc,style,local_bundle=bundle,receipt_uploaded=False)
    # Receipt is last object; resume gate denotes fully uploaded verified assets.
    upload_verified(rel,[out/receipt_name])
   print(style,'complete exact draft',sum(x['png_count'] for x in receipt['packages']))
  if trans:trans.close()
  finish_pacing()

def aggregate(marker):
 with tempfile.TemporaryDirectory() as t0:
  tmp=Path(t0);raw,s,doc,inv=input_manifest(marker,tmp);result=[]
  for f in produce.FAMS:
   for c in produce.COLORS:
    tag=output_tag(marker,f,c);style='glass_'+f+'_'+c;rel=find_output(tag)
    check(rel and rel.get('draft') is True and rel['body']==release_body(marker,style),'output must remain draft')
    a=assets(rel['id'])[style+'-receipt.json'];p=read_asset(a,tmp/(style+'-receipt.json'),4*1024*1024)
    rec=json.loads(p.read_bytes());check(rec['source_manifest_sha256']==marker['input_manifest_sha256'],'receipt source')
    receipt_inventory(rel,rec,doc,style)
    result.append((style,rel['id'],produce.sha(p.read_bytes())))
  check(len(result)==18,'full combination coverage')
 print('COMPLETE: 18 draft releases, all exact refs/assets; private signer may independently verify. No active pointer written.')

def main():
 p=argparse.ArgumentParser();p.add_argument('action',choices=('prepare','family','aggregate'));p.add_argument('--marker',type=Path,required=True);p.add_argument('--family',choices=produce.FAMS);a=p.parse_args()
 marker=json.loads(a.marker.read_bytes(),object_pairs_hook=produce.pairs);guard(marker)
 if a.action=='prepare':prepare(marker)
 elif a.action=='family':run_family(marker,a.family)
 else:aggregate(marker)
if __name__=='__main__':main()
