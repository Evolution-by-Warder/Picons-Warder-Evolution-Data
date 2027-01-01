#!/usr/bin/env python3
"""Read-only runtime manifest candidate from signed seed and reviewed code hashes.
No private source, runtime signing, or publishing here."""
import argparse,json,tempfile
from pathlib import Path
import public_stage as ps
from public_stage import need,sha,read_json
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from prepare_source import read
HERE=Path(__file__).resolve().parent
def run(out):
 q=read_json((HERE/'hub-runtime-input.json').read_bytes());need(q['format']=='warder-piconhub-night-runtime-plan-v1' and q['version']=='0.1.97' and q['generation']==18,'Wrong scoped plan')
 out.mkdir(parents=True,exist_ok=True)
 prior=read('https://raw.githubusercontent.com/Evolution-by-Warder/PiconHub-Warder-Evolution/'+q['prior_head']+'/plugin/update/runtime/manifest.json',43704,q['prior_manifest_sha256']);d=read_json(prior);need(d['components']=={'core':'0.1.96'} and d['generation']==17 and len(d['files'])==324,'Wrong exact prior manifest')
 with tempfile.TemporaryDirectory() as td:
  w=Path(td);a=ps.inv(q['sealed_release_id']);r=ps.api(ps.API+'/releases/'+str(q['sealed_release_id']))
  need(r['draft'] and r['tag_name']=='warder-night-final-sealed-6b8611148c2c7ef3' and set(a)=={'manifest.json','manifest.sig','signed.zip'},'Exact protected seal')
  ps.get(a['manifest.json'],w/'manifest.json',10002,q['sealed_manifest_sha256']);ps.get(a['manifest.sig'],w/'manifest.sig',64,q['sealed_manifest_sig_sha256'])
  b=(w/'manifest.json').read_bytes();sig=(w/'manifest.sig').read_bytes();Ed25519PublicKey.from_public_bytes(ps.PUB).verify(sig,b);v=read_json(b)
  need(v['capsule_sha256']==q['sealed_capsule_sha256'],'Wrong signed catalogue capsule')
  seed={n.removeprefix('gallery-seed/'):x for n,x in v['files'].items() if n.startswith('gallery-seed/')}
  need(len(seed)==39,'Incomplete new signed seed');prefix='images/recent-gallery-v2/';recovery='images/recent-gallery-v2-recovery/'
  old={n.removeprefix(prefix):x for n,x in d['files'].items() if n.startswith(prefix)};need(set(old)==set(seed),'Seed inventory changed unexpectedly')
  need(set(q['records'])=={'warder_gui.py','warder_gallery_v2.py','build.json','version.txt','data/release-notes.json'},'Unexpected code delta')
  for n,x in old.items():need(recovery+n not in d['files'],'Recovery seed collision');d['files'][recovery+n]=x
  for n,x in seed.items():d['files'][prefix+n]={'sha256':x['sha256'],'size':x['bytes']}
  d['files'].update(q['records']);d['components']={'core':q['version']};d['generation']=q['generation'];need(len(d['files'])==363,'Unexpected runtime extent')
  raw=(json.dumps(d,sort_keys=True,separators=(',',':'),ensure_ascii=False)+'\n').encode();(out/'manifest.json').write_bytes(raw)
  print('HUB_RUNTIME_CANDIDATE',q['version'],q['generation'],sha(raw),len(raw),len(d['files']),len(seed),flush=True)
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True);run(p.parse_args().output)
