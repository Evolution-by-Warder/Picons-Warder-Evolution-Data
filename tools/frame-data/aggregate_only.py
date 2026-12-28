#!/usr/bin/env python3
"""Owner-bound read-only verification of the already-rendered 18 frame drafts.
Contents:write token is required by GitHub for draft release visibility; this
entry point permits only GET calls and never invokes prepare, render or upload.
"""
import json,os,re,subprocess,tempfile
from pathlib import Path
import produce,stage
MARKER='.warder-frame-generation/aggregate.json';GENERATOR='.warder-frame-generation/approve.json'
HEX=re.compile(r'[a-f0-9]{64}\Z');GIT=re.compile(r'[a-f0-9]{40}\Z')
INPUT_KEYS=('input_release_id','input_tag','input_manifest_sha256','catalogue_sha256','approval_receipt_sha256')

def check(ok,msg):
 if not ok:raise ValueError(msg)

def marker_guard(m):
 check(set(m)=={'format','reviewed_source','producer_commit','producer_source','producer_run_id','draft_target_commit','draft_target_source',*INPUT_KEYS} and m['format']=='warder-frame-aggregate-owner-marker-v1','Exact aggregate marker schema')
 for k in ('reviewed_source','producer_commit','producer_source','draft_target_commit','draft_target_source'):check(isinstance(m[k],str) and GIT.fullmatch(m[k]),'Commit pin')
 for k in ('input_manifest_sha256','catalogue_sha256','approval_receipt_sha256'):check(isinstance(m[k],str) and HEX.fullmatch(m[k]),'Digest pin')
 check(type(m['producer_run_id']) is int and m['producer_run_id']>0 and type(m['input_release_id']) is int and m['input_release_id']>0 and m['input_tag']=='piconframes-input-'+m['input_manifest_sha256'][:16],'Exact input/run ID')
 e=json.loads(Path(os.environ['GITHUB_EVENT_PATH']).read_bytes());h=os.environ['GITHUB_SHA'];check(os.environ['GITHUB_REPOSITORY']==stage.REPO and os.environ['GITHUB_REPOSITORY_ID']==stage.REPO_ID and os.environ['GITHUB_REF']=='refs/heads/main' and os.environ['GITHUB_ACTOR_ID']==stage.OWNER_ID and os.environ['GITHUB_EVENT_NAME']=='push' and e['repository']['id']==int(stage.REPO_ID) and e['repository']['private'] is False and e['sender']['id']==int(stage.OWNER_ID) and e['after']==h and e['before']==m['reviewed_source'] and not e['forced'] and not e['deleted'],'Exact owner aggregate-only event')
 changed=subprocess.check_output(['git','diff','--name-status',e['before'],e['after']],text=True).strip();check(changed in ('A\t'+MARKER,'M\t'+MARKER),'Only aggregate marker may change')
 expected={k:m[k] for k in INPUT_KEYS};expected.update(format='warder-frame-generation-owner-marker-v1',reviewed_source=m['producer_source']);check(json.loads(Path(GENERATOR).read_bytes(),object_pairs_hook=produce.pairs)==expected,'Exact original producer marker differs')
 raw=Path('catalogue/v3.json').read_bytes();sig=Path('catalogue/v3.json.sig').read_bytes();check(produce.sha(raw)==m['catalogue_sha256'] and stage.verify(raw,sig),'Active signed V3 differs')

# Deliberate transport capability guard: any future accidental POST/PATCH or
# non-GET command through stage helpers is rejected before use.
def readonly_stage():
 original_api=stage.api;original_gh=stage.gh
 def read_api(path,method=None,fields=None):
  check(method in (None,'GET') and not fields,'Aggregate may only read API');return original_api(path,method,fields)
 def read_gh(args,output=None):
  check(args and args[0]=='api' and not any(x in args for x in ('--method','-X','--field','-f','-F','--input')),'Aggregate may only read API assets');return original_gh(args,output)
 stage.api=read_api;stage.gh=read_gh

def verify_run(marker):
 # Require original 18-color producer really finished all family outputs;
 # only aggregate failed, before it could access the draft-only input.
 run=stage.api(stage.ROOT+f'/actions/runs/{marker["producer_run_id"]}');check(run['id']==marker['producer_run_id'] and run['head_sha']==marker['producer_commit'] and run['head_branch']=='main' and run['event']=='push' and run['status']=='completed' and run['conclusion']=='failure' and run['actor']['id']==int(stage.OWNER_ID),'Original producer run identity differs')
 jobs=stage.api(stage.ROOT+f'/actions/runs/{marker["producer_run_id"]}/jobs?per_page=100');expected={'prepare':'success','family (black)':'success','family (white)':'success','family (mirror_glass)':'success','aggregate':'failure'}
 check(jobs['total_count']==len(expected) and len(jobs['jobs'])==len(expected) and {j['name']:j['conclusion'] for j in jobs['jobs']}==expected and all(j['status']=='completed' for j in jobs['jobs']),'Original producer family jobs not all successful')
 # Source-only repair must be the one exact commit between generation marker
 # and new owner aggregate marker. Signed data and generation marker untouched.
 d=stage.api(stage.ROOT+'/compare/'+marker['producer_commit']+'...'+marker['reviewed_source']);check(d['status']=='ahead' and d['ahead_by']==1 and d['behind_by']==0 and d['total_commits']==1 and d['merge_base_commit']['sha']==marker['producer_commit'],'Unexpected aggregate source lineage')
 check({i['filename'] for i in d['files']}=={'tools/frame-data/aggregate_only.py','.github/workflows/warder-frame-aggregate-only.yml'} and len(d['files'])==2 and all(i['status']=='added' for i in d['files']),'Only aggregate source repair allowed')

def aggregate(marker):
 result=[]
 with tempfile.TemporaryDirectory(prefix='frame-aggregate-only-') as td:
  tmp=Path(td);raw,s,doc,inv=stage.input_manifest(marker,tmp)
  for family in produce.FAMS:
   for color in produce.COLORS:
    style='glass_'+family+'_'+color;tag=stage.output_tag(marker,family,color);rel=stage.find_output(tag)
    check(rel and rel['draft'] is True and rel['prerelease'] is True and rel['target_commitish']==marker['draft_target_commit'] and rel['body']==stage.release_body(marker,style),'Exact existing output draft differs')
    a=stage.assets(rel['id'])[style+'-receipt.json'];h=a['digest'].removeprefix('sha256:');check(HEX.fullmatch(h) and a['digest']=='sha256:'+h,'Receipt server digest')
    path=stage.read_asset(a,tmp/(style+'-receipt.json'),4*1024*1024,h);b=path.read_bytes();rec=json.loads(b,object_pairs_hook=produce.pairs)
    check(rec['source_manifest_sha256']==marker['input_manifest_sha256'],'Output signed input binding');stage.receipt_inventory(rel,rec,doc,style)
    check(sum(r['png_count'] for r in rec['packages'])==47478,'Exact current variant reference count')
    result.append(dict(style=style,id=rel['id'],tag=tag,receipt_sha256=h,receipt_bytes=len(b)))
  check(len(result)==18 and len({x['id'] for x in result})==18,'Exact 18 receipt inventory')
 # The safe, digest-only owner receipt list is emitted only after all readbacks
 # pass. No secrets, source art, asset URL tokens, duplicate or public release.
 for r in sorted(result,key=lambda x:x['style']):print('WARDER_AGGREGATE_RECEIPT_V1 '+json.dumps(r,sort_keys=True,separators=(',',':')),flush=True)
 print('COMPLETE: 18 existing drafts, 854604 exact indexed output refs, independent read-only aggregate succeeded; no render/upload/exposure/activation.',flush=True)
 return result

def main():
 m=json.loads(Path(MARKER).read_bytes(),object_pairs_hook=produce.pairs);marker_guard(m);readonly_stage();verify_run(m);aggregate(m)
if __name__=='__main__':main()
