#!/usr/bin/env python3
"""Stage compatibility-preserving split and forward recovery; actual released
reader schema tests. Unsigned fixtures are explicitly test-only; no publication."""
import io,json,sys,tempfile,zipfile,tarfile,subprocess,types,importlib,urllib.request
from pathlib import Path
import public_stage as ps
from public_stage import J,need,sha,read_json
from prepare_source import read,RAW
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
SCOPE='608e541d5b608dc5544c7feb7006d0a4cfb5e6d10975305b1de85df35698fa33'
BASE='33948c9c21713a3e383cc4142eab9429fd9fb701'
GEN=20270101082000
ARTIFACT=18388666263;ARTIFACT_SHA='787699fcde4d02778358f3df99f4dd5c586053ae44e5c1fb0868eb43d90c7851'
PLAN_SHA='4efafdc24ad148fb54e5daac091e6ba908c98a65d70f767ced2d720d1d25c949'
HUB='2342c6e5faef4c50383a12e4fb102ea3e1edb424'
GLASS='6917d630a4258a3f3a03481a54e7e9efaf625161'
SIG=b'\0'*64
def schema_only(raw,sig):return sig==SIG
def rawget(repo,ref,path,lim=4*1024**2):
 url='https://raw.githubusercontent.com/Evolution-by-Warder/'+repo+'/'+ref+'/'+path
 with urllib.request.urlopen(url,timeout=60) as r:b=r.read(lim+1)
 need(0<len(b)<=lim,'Pinned public source bounds');return b
def runtime(repo,ref,prefix,files,folder):
 manifest=read_json(rawget(repo,ref,prefix+'/manifest.json'));need(manifest['generation']==17,'Unexpected deployed runtime')
 folder.mkdir(parents=True,exist_ok=True);(folder/'__init__.py').write_text('')
 for n in files:
  x=manifest['files'][n];b=rawget(repo,ref,prefix+'/blobs/'+x['sha256']);need(len(b)==x['size'] and sha(b)==x['sha256'],'Exact deployed code digest');(folder/n).write_bytes(b)
def glass_base(folder,w):
 name='packages/enigma2-plugin-skins-fullhdglass_1.0.154_all.ipk';b=rawget('FullHDGlass-Warder-Evolution',GLASS,name,32*1024**2);need(sha(b)=='5db7cdf67a98c9fadd73087160ccb19540fcf1e60c6c88fdc9401d2059d64e3b','Exact public skin base IPK')
 f=w/'glass.ipk';f.write_bytes(b);package=w/'package';package.mkdir()
 if b[:8]==b'!<arch>\n':
  names=subprocess.check_output(['ar','t',str(f)],text=True).splitlines();data=[n for n in names if n.startswith('data.tar')];need(len(data)==1,'IPK data archive');raw=subprocess.check_output(['ar','p',str(f),data[0]])
 else:
  with tarfile.open(fileobj=io.BytesIO(b),mode='r:*') as z:
   data=[x for x in z.getmembers() if Path(x.name).name.startswith('data.tar')];need(len(data)==1,'IPK data archive');raw=z.extractfile(data[0]).read()
 with tarfile.open(fileobj=io.BytesIO(raw),mode='r:*') as z:
  print('BASE_READER_PATHS',[(x.name,x.size,x.type.decode('ascii','replace')) for x in z.getmembers() if 'warder_standalone' in x.name.lower() or 'warder_podpis' in x.name.lower()],flush=True)
  for n in ('warder_standalone.py','warder_podpis.py'):
   members=[x for x in z.getmembers() if Path(x.name).name==n and x.isfile()];need(len(members)==1,'Missing or ambiguous deployed skin base '+n);(folder/n).write_bytes(z.extractfile(members[0]).read())
def load_readers(w):
 hub=w/'hub';glass=w/'glass';glass.mkdir();(glass/'__init__.py').write_text('')
 runtime('PiconHub-Warder-Evolution',HUB,'plugin/update/runtime',('warder_standalone.py','warder_frame_archives.py','warder_frame_archives_v2.py','warder_dab_frames_v2.py','warder_dab_positions.py','warder_gallery_recent.py','warder_gallery_v2.py'),hub)
 runtime('FullHDGlass-Warder-Evolution',GLASS,'update/runtime',('warder_frame_archives.py','warderGlassAuxFrames.py','warderWeatherCardsV2.py','warderDabFramesV2.py','warder_dab_positions.py'),glass/'runtime')
 # The deployed runtime reader imports the common V3 contract API. The
 # canonical Glass validate() body was compared byte-for-byte to this
 # deployed Hub implementation in the private source; the public IPK is a
 # bootstrap without these reader sources. Dependency adapter is test-only.
 (glass/'warder_standalone.py').write_bytes((hub/'warder_standalone.py').read_bytes())
 # Test-only import adapter. No actual product source altered.
 (hub/'warder_podpis.py').write_text('def over_ed25519(key,raw,sig):\n if sig!=bytes(64):raise ValueError("unsigned schema-only fixture")\n')
 (glass/'runtime'/'runtime_frame_worker.py').write_text('def install_group(*args,**kwargs):raise RuntimeError("installation not allowed in schema test")\n')
 sys.path.insert(0,str(w))
def mod(n):return importlib.import_module(n)
def schema(docs,seed=None):
 base=docs['v3'];v=read_json(base);hs=mod('hub.warder_standalone');gs=mod('glass.warder_standalone')
 for p in (hs,gs):p.validate(p.untrusted_json(base),mirror=True,multipart=True)
 positions={p['selector_id']:p.get('orbital_position') for p in v['channels'] if p['family']=='channel-transparent' and p['resolution']=='220x132'}
 h1=mod('hub.warder_frame_archives').FrameCatalogue(docs['frames-v1'],SIG,schema_only,base,positions)
 h2=mod('hub.warder_frame_archives_v2').FrameCatalogue(docs['frames-v2'],SIG,schema_only,base,positions)
 gf=mod('glass.runtime.warder_frame_archives')
 g1=gf.FrameCatalogue(docs['frames-v1'],SIG,schema_only,base,positions,version=1);g2=gf.FrameCatalogue(docs['frames-v2'],SIG,schema_only,base,positions,version=2)
 need(len(h1.releases)==len(g1.releases)==18 and len(h2.releases)==len(g2.releases)==14 and not set(h1.releases)&set(h2.releases),'Split station matrix')
 for g in ('130E','160E','192E','235E'):
  need(g in positions and all((s,g) in h1.rows for s in h1.releases) and all((s,g) in h2.rows for s in h2.releases),'Key position missing')
 counts={g:next(p['png_count'] for p in v['auxiliary'] if p['asset_id']==root+'-mirror_glass') for g,root in [('aux-prov','piconProv'),('aux-sat','piconSat')]}
 counts.update({'aux-cam':v['skin_assets']['piconCam-mirror_glass']['png_count'],'aux-weather':v['skin_assets']['piconWeather-mirror_glass']['png_count']})
 aux=mod('glass.runtime.warderGlassAuxFrames').AuxCatalogue(docs['aux-frames-v2'],SIG,schema_only,base,counts,version=2)
 weather=mod('glass.runtime.warderWeatherCardsV2').decode(docs['weather-cards-v2'],SIG,base,schema_only)
 dab=mod('hub.warder_dab_frames_v2').DabFrames(docs['dab-frames-v2'],SIG,schema_only,base,v)
 gd=mod('glass.runtime.warderDabFramesV2').DabCatalogue(docs['dab-frames-v2'],SIG,schema_only,base,set(v['dab']['transparent']['files']))
 need(len(dab.rows)==len(gd.rows)==32,'DAB style count')
 gv1=mod('hub.warder_gallery_recent');gv2=mod('hub.warder_gallery_v2');gv1.validate(read_json(docs['recent-gallery-v1']),v,base)
 gv2.validate_remote(docs['recent-gallery-v2'],SIG,docs['recent-gallery-v1'],SIG,base,SIG)
 if seed:gv2.validate_seed(seed,docs['recent-gallery-v1'],SIG)
 print('ACTUAL_RELEASED_RUNTIME_SCHEMA_PASS_COMMON_V3_ADAPTER',len(positions),len(h1.releases)+len(h2.releases),len(aux.rows),len(dab.rows),flush=True)
def recovery():
 names=('v3','frames-v1','frames-v2','aux-frames-v1','aux-frames-v2','weather-cards-v2','dab-frames-v2','recent-gallery-v1','recent-gallery-v2');raw={};key=Ed25519PublicKey.from_public_bytes(ps.PUB)
 for n in names:
  b=rawget('Picons-Warder-Evolution-Data',BASE,'catalogue/'+n+'.json');sig=rawget('Picons-Warder-Evolution-Data',BASE,'catalogue/'+n+'.json.sig',64);key.verify(sig,b);raw[n]=b
 need(read_json(raw['frames-v2'])['coverage']=='additive-new-14','Prior V2 coverage')
 for n in ('frames-v1','frames-v2','aux-frames-v1','aux-frames-v2','weather-cards-v2','dab-frames-v2'):
  d=read_json(raw[n]);d['generation']=GEN+1;raw[n]=J(d)
 d=read_json(raw['recent-gallery-v2']);d['frame_catalogue_sha256']=sha(raw['frames-v2']);raw['recent-gallery-v2']=J(d)
 return raw
def run(out):
 out.mkdir(parents=True,exist_ok=True)
 with tempfile.TemporaryDirectory() as td:
  w=Path(td);f=w/'candidate.zip';ps.gh(['api',ps.API+'/actions/artifacts/'+str(ARTIFACT)+'/zip'],f);need(f.stat().st_size==303403769 and ps.fh(f)==ARTIFACT_SHA,'Exact candidate artifact')
  with zipfile.ZipFile(f) as z:
   raw=z.read('publication-plan.json');need(sha(raw)==PLAN_SHA,'Exact candidate publication plan');plan=read_json(raw)
   docs={n:z.read(n+'.json') for n in plan['catalogues']}
   need(all(sha(b)==plan['catalogues'][n]['sha256'] and len(b)==plan['catalogues'][n]['bytes'] for n,b in docs.items()),'Exact candidate docs')
   seed=read_json(z.read('gallery-seed.json'))
   for s in ps.STYLES:
    n='seed-pages/page-'+s+'.json';(out/'seed-pages').mkdir(exist_ok=True);(out/n).write_bytes(z.read(n))
  full=read_json(docs['frames-v2']);v1styles={s for s in full['releases'] if s.startswith(('glass_black_','glass_white_','glass_mirror_glass_'))};need(len(v1styles)==18,'Legacy 18 selection')
  old=copy_doc=read_json(J(full));new=read_json(J(full));old.pop('coverage');old['format']='warder-picon-frame-archives-v1';new['coverage']='additive-new-14'
  for d,styles in ((old,v1styles),(new,set(full['releases'])-v1styles)):
   d['releases']={s:r for s,r in d['releases'].items() if s in styles};d['packages']=[p for p in d['packages'] if p['style'] in styles];d['variant_png_count']=51114*len(styles);d['approval_receipt_sha256']=sha(J({s:r['receipt_sha256'] for s,r in d['releases'].items()}))
  for s,r in old['releases'].items():
   family=s.removeprefix('glass_').rsplit('_',1)[0];tag='piconframes-'+family+'-'+s.rsplit('_',1)[1]+'-'+SCOPE[:16];r['tag']=tag;plan['retags'][str(r['id'])]=tag
  for p in old['packages']:p['release_tag']=old['releases'][p['style']]['tag']
  docs['frames-v1']=J(old);docs['frames-v2']=J(new);g=read_json(docs['recent-gallery-v2']);g['frame_catalogue_sha256']=sha(docs['frames-v2'])
  source=read_json(docs['recent-gallery-v1'])
  need(seed['items']==g['items'],'Seed receipt differs')
  for x,y in zip(g['items'],source['items']):
   need(set(x)=={'selector','name','variants','full_png','source_gallery_sha256'} and (x['selector'],x['name'])==(y['selector'],y['name']),'Wrong exact staging gallery record')
   need(all(x['full_png'][s]=={'sha256':r['png_sha256'],'bytes':r['png_bytes']} for s,r in y['variants'].items()),'Full preview source differs from exact V1 ranges')
  g['items']=[{k:x[k] for k in ('selector','name','variants')} for x in g['items']];seed['items']=g['items'];docs['recent-gallery-v2']=J(g)
  plan['catalogues']={n:{'sha256':sha(b),'bytes':len(b)} for n,b in docs.items()}
  plan['format']='warder-night-split-publication-plan-v1';plan['legacy_alias_artifact']={'id':ARTIFACT,'sha256':ARTIFACT_SHA,'plan_sha256':PLAN_SHA}
  load_readers(w);schema(docs,seed);rec=recovery();schema(rec)
  (out/'recovery').mkdir()
  for n,b in rec.items():(out/'recovery'/(n+'.json')).write_bytes(b)
  for n,b in docs.items():(out/(n+'.json')).write_bytes(b)
  (out/'gallery-seed.json').write_bytes(J(seed));(out/'publication-plan.json').write_bytes(J(plan))
  print('SPLIT_READY',sha(J(plan)),len(docs),len(plan['retags']),len(rec),flush=True)
  for n,b in docs.items():print('FINAL_CANDIDATE',n,sha(b),len(b),flush=True)
  for n,b in rec.items():print('RECOVERY_CANDIDATE',n,sha(b),len(b),flush=True)
if __name__=='__main__':run(Path(sys.argv[1]).resolve())
