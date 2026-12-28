"""Public data-only exact source/patch transport, no logo classification."""
from pathlib import Path
import urllib.request,re,zipfile,hashlib,json,tempfile,os,zlib
from collections import defaultdict
import produce,delta_layer
REPO='Evolution-by-Warder/Picons-Warder-Evolution-Data'
HEX=produce.HEX
MAX_TRANSPORT=128*1024*1024
MAX_RECORDS=32*1024*1024
MAX_ENTRY=8*1024*1024
MAX_SOURCE_ARCHIVE=128*1024*1024
MAX_SOURCE_MEMBER=512*1024
MAX_ENTRIES=75000
def check(ok,msg):
 if not ok:raise ValueError(msg)
def source_url(tag,h):
 check(re.fullmatch(r'picons-data-[a-f0-9]{16,64}',tag) and HEX.fullmatch(h),'source asset identity')
 return f'https://github.com/{REPO}/releases/download/{tag}/{h}.zip'
def fetch_exact(url,path,size,h):
 # The only origin is the pinned signed public data repository. Normal GitHub
 # HTTPS redirects to release CDN are permitted; verify exact byte count/hash.
 req=urllib.request.Request(url,headers={'User-Agent':'Warder-frame-data-generation/1'})
 digest=hashlib.sha256();n=0
 with urllib.request.urlopen(req,timeout=120) as r,path.open('xb') as f:
  check(r.geturl().startswith('https://'),'HTTPS asset transport')
  while True:
   b=r.read(1024*1024)
   if not b:break
   n+=len(b);check(n<=size,'source archive size exceeds signed bound');digest.update(b);f.write(b)
 check(n==size and digest.hexdigest()==h,'source archive signed SHA/size')
class Transport:
 def __init__(self,path,rec,base,objects,source_dir,family,fetch=fetch_exact):
  check(path.stat().st_size==rec['bytes'] and 0<rec['bytes']<=MAX_TRANSPORT and hashlib.file_digest(path.open('rb'),'sha256').hexdigest()==rec['sha256'],'transport exact digest')
  self.z=zipfile.ZipFile(path);self.objects=objects;self.source_dir=source_dir;self.family=family;self.fetch=fetch;self.base=base
  names=self.z.namelist();check(len(names)==len(set(names)) and len(names)<=MAX_ENTRIES,'transport inventory')
  for i in self.z.infolist():
   check(i.filename=='records.json' or HEX.fullmatch(i.filename),'transport member identity')
   check(0<i.file_size<=(MAX_RECORDS if i.filename=='records.json' else MAX_ENTRY),'transport member bound')
  header=json.loads(self.z.read('records.json'),object_pairs_hook=produce.pairs)
  self.logical={}
  if header.get('format')=='warder-approved-layer-delta-v2':
   check(set(header)=={'format','base_catalogue_sha256','record_count','record_batches','logical_objects','original_records_sha256'} and type(header['record_count']) is int and 0<header['record_count']<=60000,'transport v2 schema')
   check(len(header['record_batches'])<=100 and len(header['logical_objects'])<=200,'bounded metadata batches')
   rows={}
   for r in header['record_batches']:
    v=json.loads(self.read_compressed(r,MAX_RECORDS),object_pairs_hook=produce.pairs)
    check(len(v)==r['count'] and not (set(rows)&set(v)),'duplicate/missing record rows');rows.update(v)
   self.records={'format':'warder-approved-layer-delta-v1','base_catalogue_sha256':header['base_catalogue_sha256'],'records':rows}
   check(len(rows)==header['record_count'] and produce.sha(produce.jsonbytes(self.records))==header['original_records_sha256'],'original record object digest')
   self.logical=header['logical_objects']
  else:
   self.records=header
  check(set(self.records)=={'format','base_catalogue_sha256','records'} and self.records['format']=='warder-approved-layer-delta-v1','record schema')
  self.sources={};self.archive_rows={q['sha256']:q for q in base['channels'] if q['family']=='channel-transparent' and q['resolution']=='220x132'}
 def read_compressed(self,rec,cap):
  h=rec['sha256'];check(HEX.fullmatch(h) and HEX.fullmatch(rec['raw_sha256']) and type(rec['raw_bytes']) is int and 0<rec['raw_bytes']<=cap,'compressed object identity and bound')
  b=self.z.read(h);check(0<len(b)<=MAX_ENTRY and len(b)==rec['bytes'] and produce.sha(b)==h,'compressed object digest')
  d=zlib.decompressobj();raw=d.decompress(b,rec['raw_bytes']+1);check(len(raw)==rec['raw_bytes'] and d.eof and not d.unused_data and not d.unconsumed_tail and produce.sha(raw)==rec['raw_sha256'],'decompressed exact object digest')
  return raw
 def exact_object(self,rec,cap):
  h=rec['sha256'];check(HEX.fullmatch(h),'object identity')
  b=self.read_compressed(self.logical[h],cap) if h in self.logical else self.z.read(h)
  check(0<len(b)<=cap and len(b)==rec['bytes'] and produce.sha(b)==h,'transport object hash/size')
  produce.write_once(self.objects/h,b)
 def preload(self,layer_hashes):
  needed=defaultdict(dict)
  for h in sorted(layer_hashes):
   row=self.records['records'][self.family+'/'+h];check(row['family']==self.family and row['layer_sha256']==h,'record identity')
   if row['mode']=='FALLBACK_LAYER':
    check(row['fallback_sha256']==h,'fallback exact layer identity');continue
   check(row['mode'] in ('EXACT_BASE','RGB_DELTA'),'record mode')
   a=row['source_archive_sha256'];n=row['source_member'];sh=row['source_sha256']
   check(a in self.archive_rows and produce.REF.fullmatch(n) and HEX.fullmatch(sh),'authoritative source locator')
   prior=needed[a].setdefault(n,sh);check(prior==sh,'conflicting source hash')
  self.source_dir.mkdir(exist_ok=True)
  for a,members in needed.items():
   if all((self.source_dir/h).exists() for h in members.values()):continue
   size=self.base['assets'][a];check(type(size)is int and 0<size<=MAX_SOURCE_ARCHIVE,'signed source compressed bound')
   tag=self.base['asset_release_tags'].get(a,self.base['release_tag'])
   with tempfile.TemporaryDirectory(prefix='frame-source-') as tmp:
    path=Path(tmp)/'source.zip';self.fetch(source_url(tag,a),path,size,a)
    with zipfile.ZipFile(path) as z:
     names=z.namelist();check(len(names)==len(set(names)) and len(names)<=10000,'source archive inventory')
     # Existing authoritative channel archives may include a fixed directory
     # prefix; use unique basename without extracting any filesystem paths.
     members_by_name={}
     for info in z.infolist():
      if info.is_dir():continue
      ref=info.filename.rsplit('/',1)[-1]
      check(produce.REF.fullmatch(ref) and ref not in members_by_name,'ambiguous or invalid signed source member')
      members_by_name[ref]=info
     for n,h in members.items():
      info=members_by_name.get(n);check(info is not None and 0<info.file_size<=MAX_SOURCE_MEMBER,'source member bound')
      b=z.read(info);check(produce.sha(b)==h,'signed source member hash');produce.image(b);produce.write_once(self.source_dir/h,b)
 def layer(self,h):
  row=self.records['records'][self.family+'/'+h]
  check(row['layer_sha256']==h and row['family']==self.family,'layer row identity')
  if row['mode']=='FALLBACK_LAYER':
   check(row['fallback_sha256']==h,'fallback identity');b=self.z.read(h);check(produce.sha(b)==h,'fallback digest');produce.image(b);return b
  source=(self.source_dir/row['source_sha256']).read_bytes()
  patch=self.z.read(row['patch_sha256']) if row['mode']=='RGB_DELTA' else None
  return delta_layer.materialize(source,row,patch)
 def close(self):self.z.close()
