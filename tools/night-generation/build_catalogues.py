#!/usr/bin/env python3
"""Build exact unsigned current receiver catalogues from a verified assembly.
Read-only source retrieval. Legacy alias copies are prepared, not published.
"""
import argparse,base64,collections,copy,io,json,struct,tempfile,zipfile
from pathlib import Path
import public_stage as ps
from public_stage import J,need,sha,read_json
from PIL import Image
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from prepare_source import RAW,read
SCOPE='608e541d5b608dc5544c7feb7006d0a4cfb5e6d10975305b1de85df35698fa33'
MASTER='3cf2a6c29e491acae96a57bd96c2f6e454fbf20deb46f8a5434438c314f2aa23'
BASE='33948c9c21713a3e383cc4142eab9429fd9fb701'
OLD='4601010933249cd0f0edeb4ea097a2a9543c048c1587809f2c176e92b87921dd'
ARTIFACT=18387429925;ARTIFACT_HASH='1ae6398250adc86f668179a1ec766c063f479839a9225c4891b4416b7e854f51'
ASSEMBLY_HASH='a2b4595f2e0ba80cb41f2a184cb8f746ab3850f0fe3057fe102d7815db3aea3e'
GEN=20270101082000
BASIC={'black','white','mirror_glass','transparent'}
STYLES=set(ps.STYLES)-BASIC
SUFFIX={'black':'b','white':'w','mirror_glass':'mirror_glass','transparent':'220'}
def style(s):
 s=s.replace('-','_').removeprefix('original_')
 if s=='mirror':return 'mirror_glass'
 if s.startswith('glass_mirror_') and not s.startswith('glass_mirror_glass_'):s=s.replace('glass_mirror_','glass_mirror_glass_',1)
 return s
def source_artifact(w):
 f=w/'assembly.zip';ps.gh(['api',ps.API+'/actions/artifacts/'+str(ARTIFACT)+'/zip'],f)
 need(f.stat().st_size==4582451 and ps.fh(f)==ARTIFACT_HASH,'Exact assembled artifact')
 with zipfile.ZipFile(f) as z:
  need(z.namelist()==['assembly.json'] and z.testzip() is None,'Wrong assembly inventory');b=z.read('assembly.json')
 need(len(b)==13186415 and sha(b)==ASSEMBLY_HASH,'Exact assembled bytes')
 d=read_json(b);need(J(d)==b and d['format']=='warder-night-assembled-candidate-v1' and d['scope_sha256']==SCOPE and d['master_manifest_sha256']==MASTER and d['baseline_v3_sha256']==OLD and len(d['records'])==82,'Assembly identity');return d
def archive(spec,p,target):
 a=ps.inv(spec['id'])[p['sha256']+'.zip'];need(a['state']=='uploaded' and a['size']==p['bytes'] and a['digest']=='sha256:'+p['sha256'],'Exact legacy archive')
 ps.get(a,target,a['size'],p['sha256'])
def base_assets(records,old,folder):
 v=copy.deepcopy(old);v['channels']=[];v['assets']={};v['asset_release_tags']={};alias_tag='picons-data-'+SCOPE[:16];v['release_tag']=alias_tag
 retags={};legacy={}
 def bind(h,n,tag):
  need(h not in v['assets'] or v['assets'][h]==n,'Duplicate digest size differs')
  if h not in v['assets']:
   v['assets'][h]=n
   if tag!=alias_tag:v['asset_release_tags'][h]=tag
 def retag(spec,tag):
  need(spec['id'] not in retags or retags[spec['id']]==tag,'Conflicting release binding')
  retags[spec['id']]=tag
 positions={}
 for p in old['channels']:
  k=(p['selector_id'],p['family'],p['resolution']);x=p.get('orbital_position')
  need(k not in positions or positions[k]==x,'Old position differs');positions[k]=x
 for key,x in records.items():
  spec=x['source'];k,s=spec['kind'],spec['style']
  if k=='station' and s in BASIC or k=='native':
   tag='picons-data-'+spec['sha'][:24];retag(spec,tag)
   for p in x['record']['packages']:
    family='channel-'+(s if k=='station' else s.split('-')[-1]);selector=p['selector_id'];res=p['resolution'];q={'family':family,'selector_id':selector,'resolution':res,'part_index':p['part_index'],'part_count':p['part_count'],'sha256':p['sha256']}
    logical=(selector,family,res);need(logical in positions,'Unexpected new base selector/family')
    if positions[logical] is not None:q['orbital_position']=positions[logical]
    v['channels'].append(q);bind(p['sha256'],p['bytes'],tag)
 need({(p['selector_id'],p['family'],p['resolution']) for p in v['channels']}==set(positions),'Missing existing base selector/family')
 v['channels'].sort(key=lambda p:(p['selector_id'],p['resolution'],p['family'],p['part_index']))
 # All base aux and DAB use a small separate legacy tag, while shared effect
 # drafts retain their strict V2 tag patterns. Copy exact verified ZIPs.
 v['auxiliary']=[];v['skin_assets']={'CHSPiconbig':copy.deepcopy(old['skin_assets']['CHSPiconbig'])};v['white_provider_order']=['piconProv-w']
 q=v['skin_assets']['CHSPiconbig'];h=q['sha256'];bind(h,q['size'],old.get('asset_release_tags',{}).get(h,old['release_tag']))
 def copy_asset(spec,p):
  h=p['sha256'];f=folder/(h+'.zip')
  if not f.exists():archive(spec,p,f)
  need(ps.fh(f)==h and f.stat().st_size==p['bytes'],'Alias archive digest')
  legacy[h]={'bytes':p['bytes'],'source_release_id':spec['id'],'source_tag':spec['tag'],'sha256':h};bind(h,p['bytes'],alias_tag)
 def skinrow(p,h=None,sz=None,root=None,unpacked=None):
  h=h or p['sha256']
  return {'filename':h+'.zip','size':sz or p['bytes'],'sha256':h,'root':root or p['root'],'png_count':p['png_count'],'unpacked_bytes':unpacked or p['unpacked_bytes']}
 aux=records['aux:aux'];groups=set()
 for p in aux['record']['packages']:
  s=style(p['style']);g=p['group']
  if s not in BASIC:continue
  copy_asset(aux['source'],p);groups.add((g,s))
  name=g+'-'+SUFFIX[s]
  if g=='piconCam':v['skin_assets'][name]=skinrow(p)
  else:v['auxiliary'].append({'asset_id':name,'archive_sha256':p['sha256'],'bytes':p['bytes'],'png_count':p['png_count'],'resolution':[220,132],'root':g,'unpacked_bytes':p['unpacked_bytes']})
 need(groups=={(g,s) for g in ('piconCam','piconProv','piconSat') for s in BASIC},'Legacy auxiliary base matrix')
 # Static weather's legacy archive root is picWeaInf. Repack identical PNGs
 # from actual verified rootless V2 archives, not an invented path.
 weather=records['weather:weather']
 for p in weather['record']['packages']:
  s=style(p['style'])
  if p['group']!='weather-static' or s not in ('black','white','mirror_glass'):continue
  f=folder/'weather-original.tmp';archive(weather['source'],p,f);b=io.BytesIO()
  with zipfile.ZipFile(f) as z,zipfile.ZipFile(b,'w',zipfile.ZIP_STORED) as target:
   need(set(z.namelist())==set(p['files']) and len(z.namelist())==48,'Weather alias membership')
   for n in sorted(p['files']):
    raw=z.read(n);need(sha(raw)==p['files'][n] and Image.open(io.BytesIO(raw)).size==(150,90),'Weather alias PNG differs')
    zi=zipfile.ZipInfo('picWeaInf/'+n,(1980,1,1,0,0,0));zi.external_attr=0o100644<<16;target.writestr(zi,raw)
  f.unlink();data=b.getvalue();h=sha(data);(folder/(h+'.zip')).write_bytes(data)
  with zipfile.ZipFile(io.BytesIO(data)) as z:need(z.testzip() is None and all(sha(z.read('picWeaInf/'+n))==x for n,x in p['files'].items()),'Legacy weather archive readback')
  legacy[h]={'bytes':len(data),'source_release_id':weather['source']['id'],'source_tag':weather['source']['tag'],'source_sha256':p['sha256'],'sha256':h,'repack':'legacy weather root'}
  bind(h,len(data),alias_tag);v['skin_assets']['piconWeather-'+SUFFIX[s]]=skinrow(p,h,len(data),'picWeaInf',p['unpacked_bytes'])
 dab=records['dab:dab'];v['dab']={}
 for p in dab['record']['packages']:
  s=style(p['style'])
  if s in BASIC:
   need(p['bytes']<=32*1024**2,'Legacy DAB archive bound');copy_asset(dab['source'],p);v['dab'][s]={'sha256':p['sha256'],'files':p['files']}
 need(set(v['dab'])==BASIC,'Legacy DAB base coverage')
 v['auxiliary'].sort(key=lambda x:x['asset_id'])
 return v,retags,legacy
def build(assembly,old,out):
 records=assembly['records'];legacy_folder=out/'legacy-assets';legacy_folder.mkdir()
 v,retags,legacy=base_assets(records,old,legacy_folder)
 ranges=assembly['gallery_v1_rows'];v['recent_black']=[x['variants']['black'] for x in ranges[:6]]
 bv=J(v);h=sha(bv);docs={'v3':v};common={'scope':'PRODUCTION','complete':True,'generation':GEN,'catalogue_sha256':h}
 released={};rows=[];receipts={}
 for s in sorted(STYLES):
  x=records['station:'+s];p=x['source'];r=x['record'];receipts[s]=p['sha'];released[s]={'id':p['id'],'tag':p['tag'],'receipt_sha256':p['sha'],'receipt_bytes':r['receipt_bytes'],'assets':p['count'],'png_count':51114,'index_bundle':r['index_bundle']};rows+=r['packages']
 docs['frames-v2']={'format':'warder-picon-frame-archives-v2',**common,'coverage':'complete-32','source_manifest_sha256':SCOPE,'approval_receipt_sha256':sha(J(receipts)),'resolution':'220x132','source_ref_count':51114,'variant_png_count':51114*32,'selector_count':64,'releases':released,'packages':rows}
 a=records['aux:aux'];tag='piconframes-aux-'+SCOPE[:16];retags[a['source']['id']]=tag;groups={};rows=[]
 for p in a['record']['packages']:
  s=style(p['style'])
  if s not in STYLES:continue
  g={'piconCam':'aux-cam','piconSat':'aux-sat','piconProv':'aux-prov'}[p['group']];gdoc={'png_count':p['png_count'],'inventory_sha256':sha(J(sorted(n.split('/',1)[1] for n in p['files'])))}
  need(g not in groups or groups[g]==gdoc,'Auxiliary group differs');groups[g]=gdoc;rows.append({'group':g,'style':s,**{k:p[k] for k in ('root','resolution','sha256','bytes','png_count','unpacked_bytes')}})
 docs['aux-frames-v2']={'format':'warder-aux-frame-archives-v2',**common,'coverage':'complete-32','approval_receipt_sha256':SCOPE,'release_tag':tag,'groups':groups,'packages':rows}
 w=records['weather:weather'];tag='weather-cards-v2-'+SCOPE[:20];retags[w['source']['id']]=tag;pkgs={};probes={}
 for p in w['record']['packages']:
  s=style(p['style']);k=p['group'].removeprefix('weather-');pkgs[s+'/'+k]={'style':s,'kind':k,**{k:p[k] for k in ('sha256','bytes','count','index_sha256')}}
  if k=='static':probes[s]={n:p['files'][n] for n in ('11.png','26.png','32.png')}
 docs['weather-cards-v2']={'format':'warder-weather-cards-v2',**common,'coverage':'complete-36','approval_receipt_sha256':SCOPE,'release_tag':tag,'packages':pkgs,'probes':probes}
 d=records['dab:dab'];tag='dabframes-v2-'+h[:16];retags[d['source']['id']]=tag;rows=[{k:p[k] for k in ('style','sha256','bytes','png_count','files')} for p in d['record']['packages'] if p['style'] in STYLES]
 docs['dab-frames-v2']={'format':'warder-dab-frames-v2',**common,'source_ref_count':426,'resolution':'220x132','release_tag':tag,'packages':rows}
 docs['recent-gallery-v1']={'format':'warder-picon-gallery-v1','catalogue_sha256':h,'catalogue_release_tag':v['release_tag'],'latest_source':'same-published-batch','items':ranges}
 g=records['gallery:gallery'];r=g['record'];v1hash=sha(J(docs['recent-gallery-v1']));tag='picongallery-v2-'+v1hash[:16]+'-'+MASTER[:12];retags[g['source']['id']]=tag
 need([(p['selector'],p['name']) for p in ranges]==[(p['selector'],p['name']) for p in r['items']],'Gallery identity order')
 docs['recent-gallery-v2']={'format':'warder-picon-gallery-v2','width':140,'height':84,'source_gallery_sha256':v1hash,'source_catalogue_sha256':h,'frame_catalogue_sha256':sha(J(docs['frames-v2'])),'master_sha256':MASTER,'release_tag':tag,'items':r['items'],'pages':r['pages']}
 # gallery seed is unsigned here, source-gallery-v1 signature is added only by protected authority.
 seed={'format':'warder-gallery-v2-local-seed','width':140,'height':84,'source_gallery_sha256':v1hash,'source_catalogue_sha256':h,'master_sha256':MASTER,'items':r['items']}
 (out/'gallery-seed.json').write_bytes(J(seed))
 seed_folder=out/'seed-pages';seed_folder.mkdir()
 for selected,pg in r['pages'].items():
  f=seed_folder/'page.tmp'
  archive(g['source'],pg,f)
  with zipfile.ZipFile(f) as z:
   need(z.namelist()==[str(i)+'.png' for i in range(8)] and z.testzip() is None,'Wrong seed page members')
   encoded=[]
   for i,item in enumerate(r['items']):
    raw=z.read(str(i)+'.png');p=item['variants'][selected];need(sha(raw)==p['sha256'] and len(raw)==p['bytes'],'Seed page digest');encoded.append(base64.b64encode(raw).decode('ascii'))
  f.unlink();(seed_folder/('page-'+selected+'.json')).write_bytes(J(encoded))
 # Verify shape and exact counts before producing any candidate output.
 need(len(rows)==32 and len(groups)==3 and len(pkgs)==72 and len(probes)==36 and len(released)==32 and len(docs['aux-frames-v2']['packages'])==96,'Incomplete manifests')
 manifest={k:{'sha256':sha(J(x)),'bytes':len(J(x))} for k,x in docs.items()}
 for k,x in docs.items():(out/(k+'.json')).write_bytes(J(x))
 plan={'format':'warder-night-unsigned-publication-plan-v1','assembly_sha256':ASSEMBLY_HASH,'scope_sha256':SCOPE,'catalogues':manifest,'retags':{str(k):x for k,x in sorted(retags.items())},'legacy_tag':v['release_tag'],'legacy_assets':legacy,'oled':'separate current-source 96x64; legacy reader unchanged'}
 (out/'publication-plan.json').write_bytes(J(plan));print('CATALOGUES_READY',sha(J(plan)),h,len(manifest),len(retags),len(legacy),flush=True)
 for k,x in manifest.items():print('CANDIDATE',k,x['sha256'],x['bytes'],flush=True)
def main():
 a=argparse.ArgumentParser();a.add_argument('--output',type=Path,required=True);args=a.parse_args();out=args.output.resolve();out.mkdir(parents=True,exist_ok=True)
 with tempfile.TemporaryDirectory() as td:
  w=Path(td);assembly=source_artifact(w);b=read(RAW+BASE+'/catalogue/v3.json',4*1024**2,OLD);sig=read(RAW+BASE+'/catalogue/v3.json.sig',64,'e54b36efdadf32410db9d842f27dc65cb07dbcf868176d6b4d85c575d68b7da7');Ed25519PublicKey.from_public_bytes(ps.PUB).verify(sig,b);build(assembly,read_json(b),out)
if __name__=='__main__':main()
