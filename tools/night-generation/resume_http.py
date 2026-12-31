"""Bounded GitHub staging transport. Respect retry headers and exact immutable assets."""
import json,os,time,urllib.request,urllib.error,urllib.parse,hashlib,re,ssl
from pathlib import Path
REPO='Evolution-by-Warder/Picons-Warder-Evolution-Data';API='repos/'+REPO;HOST='https://api.github.com/';UPLOAD='https://uploads.github.com/'
class NoRedirect(urllib.request.HTTPRedirectHandler):
 def redirect_request(self,req,fp,code,msg,headers,newurl):return None
open_direct=urllib.request.build_opener(NoRedirect())
MAX_BODY=64*1024**2
class Retryable(Exception):
 def __init__(self,status,delay,why):super().__init__(why);self.status=status;self.delay=delay
class Rejected(Exception):
 def __init__(self,status,why):super().__init__(why);self.status=status

def need(ok,msg):
 if not ok:raise ValueError(msg)
def token():
 t=os.environ.get('GH_TOKEN','');need(bool(t),'GITHUB_TOKEN unavailable');return t

def safe_headers(h):return {k:h.get(k) for k in ('X-RateLimit-Limit','X-RateLimit-Remaining','X-RateLimit-Reset','Retry-After','X-RateLimit-Resource') if h.get(k) is not None}
def msg(b):
 try:return str(json.loads(b).get('message',''))[:240]
 except Exception:return b.decode('utf-8','replace')[:120]
def pause_for(h,status,body):
 remain=h.get('X-RateLimit-Remaining');reset=h.get('X-RateLimit-Reset');retry=h.get('Retry-After');m=msg(body).lower()
 if status==429 or (status==403 and (remain=='0' or retry or 'rate limit' in m or 'abuse' in m)):
  delay=60
  if retry:
   try:delay=max(delay,int(retry)+2)
   except ValueError:pass
  if remain=='0' and reset:
   try:delay=max(delay,int(reset)-int(time.time())+5)
   except ValueError:pass
  return min(3700,max(1,delay))
 if status in (500,502,503,504):return 30
 return None

def req(url,method='GET',data=None,headers=None,limit=MAX_BODY,authorization=True):
 u=urllib.parse.urlsplit(url);need(u.scheme=='https' and u.hostname in ('api.github.com','uploads.github.com','release-assets.githubusercontent.com','objects.githubusercontent.com'),'Unexpected GitHub endpoint')
 h={'Accept':'application/vnd.github+json','X-GitHub-Api-Version':'2022-11-28','User-Agent':'Warder verified data stage','Accept-Encoding':'identity'}
 if authorization:
  need(u.hostname in ('api.github.com','uploads.github.com'),'No credentials on download redirect');h['Authorization']='Bearer '+token()
 h.update(headers or {});r=urllib.request.Request(url,data=data,headers=h,method=method)
 try:
  with open_direct.open(r,timeout=180) as f:
   body=f.read(limit+1);need(len(body)<=limit,'GitHub response byte bound');return f.status,f.headers,body
 except urllib.error.HTTPError as e:
  body=e.read(min(limit,64*1024));return e.code,e.headers,body
 except (OSError,TimeoutError) as e:raise Retryable(0,30,'GitHub transport '+type(e).__name__)
def checked(status,h,b,label,accepted=(200,201)):
 if status in accepted:return b
 safe=safe_headers(h);summary=msg(b);print('GITHUB_HTTP',label,status,json.dumps(safe,sort_keys=True),summary,flush=True)
 d=pause_for(h,status,b)
 if d is not None:raise Retryable(status,d,'GitHub service throttled/transient')
 raise Rejected(status,'GitHub rejected '+label+' HTTP '+str(status)+' '+summary)
def wait_retry(exc,attempt):
 # Respect Retry-After/rate-reset, with increasing backoff for ordinary upstream failures.
 delay=max(exc.delay,min(300,10*2**attempt));print('GITHUB_BACKOFF_SECONDS',delay,'status',exc.status,flush=True);time.sleep(delay)
def get_json(path,allow404=False):
 need(path.startswith(API+'/') or path=='rate_limit','Repository scope');url=HOST+path
 for i in range(5):
  try:
   st,h,b=req(url)
   if allow404 and st==404:return None
   v=checked(st,h,b,'GET '+path.split('?')[0]);return json.loads(v)
  except Retryable as e:
   if i==4:raise
   wait_retry(e,i)
def api(path,method=None,fields=None):
 need(path.startswith(API+'/'),'Repository scope')
 if not method or method=='GET':return get_json(path)
 need(method=='POST' and path==API+'/releases','Only draft create write scope');need(fields.get('draft') is True and fields.get('prerelease') is True and fields.get('make_latest')=='false','Draft only')
 # Caller reconciles ambiguous POST instead of blindly resending.
 st,h,b=req(HOST+path,'POST',json.dumps(fields).encode(),{'Content-Type':'application/json'});return json.loads(checked(st,h,b,'create draft',(201,)))
def diagnostic():
 for i in range(5):
  try:
   st,h,b=req(HOST+'rate_limit');print('GITHUB_RATE_DIAGNOSTIC',st,json.dumps(safe_headers(h),sort_keys=True),flush=True);v=json.loads(checked(st,h,b,'rate limit'));core=v.get('resources',{}).get('core',{});print('GITHUB_CORE_LIMIT',json.dumps({k:core.get(k) for k in ('limit','remaining','used','reset')},sort_keys=True),flush=True)
   if core.get('remaining',0)<30:
    d=max(60,min(3700,core.get('reset',int(time.time())+60)-int(time.time())+5));wait_retry(Retryable(403,d,'core rate limit'),i);continue
   return
  except Retryable as e:
   if i==4:raise
   wait_retry(e,i)
 raise ValueError('Rate window not available')
def lookup(tag):
 # Draft tags are not guaranteed to resolve through the tag endpoint.
 # One paginated list using 100 per request, bounded, and exact matching only.
 direct=get_json(API+'/releases/tags/'+urllib.parse.quote(tag,safe=''),allow404=True)
 if direct:return direct
 for page in range(1,8):
  rows=get_json(f'{API}/releases?per_page=100&page={page}');matches=[x for x in rows if x['tag_name']==tag]
  need(len(matches)<=1,'Ambiguous candidate draft')
  if matches:return matches[0]
  if len(rows)<100:return None
 # Full scope snapshot is known and all prior jobs terminal, but still refuse
 # to create if actual searchable inventory exceeds safe bound.
 raise ValueError('Draft lookup bound')
def draft(tag,marker,name,body):
 existing=marker.get('existing_id');target=marker['reviewed_source'];r=None
 if existing is not None:r=get_json(f'{API}/releases/{existing}');need(r['id']==existing,'Wrong existing draft ID')
 else:r=lookup(tag)
 for i in range(5):
  if r is not None:break
  try:r=api(API+'/releases','POST',{'tag_name':tag,'target_commitish':target,'name':name,'body':body,'draft':True,'prerelease':True,'make_latest':'false'});break
  except Retryable as e:
   if i==4:raise
   wait_retry(e,i);r=lookup(tag)
  except Rejected as e:
   if e.status!=422:raise
   r=lookup(tag);need(r is not None,'Release create conflict without exact draft');break
 need(r is not None and r['draft'] and r['prerelease'] and r['tag_name']==tag and r['target_commitish']==target,'Wrong candidate draft; no modification allowed');return r

def asset_exact(a,p):return a.get('state')=='uploaded' and a.get('size')==p.stat().st_size and a.get('digest')=='sha256:'+hashlib.file_digest(p.open('rb'),'sha256').hexdigest()
def upload_file(r,p,inventory):
 name=p.name;need(re.fullmatch(r'[a-f0-9]{64}(?:\.picon-index)?\.(?:zip|json)|[a-f0-9]{64}\.receipt\.json',name) is not None,'Content address only')
 url=UPLOAD+f'{API}/releases/{r["id"]}/assets?'+urllib.parse.urlencode({'name':name});headers={'Content-Type':'application/zip' if name.endswith('.zip') else 'application/json','Content-Length':str(p.stat().st_size)}
 for i in range(5):
  try:
   with p.open('rb') as f:st,h,b=req(url,'POST',f,headers,1024*1024)
   a=json.loads(checked(st,h,b,'asset upload',(201,)));need(a['name']==name and asset_exact(a,p),'Upload response exact digest');time.sleep(10);return
  except (Retryable,Rejected) as e:
   if isinstance(e,Rejected) and e.status!=422:raise
   if isinstance(e,Retryable):wait_retry(e,i)
   # Ambiguous write: inspect exact existing asset before retry, never clobber.
   a=inventory(r['id']).get(name)
   if a is not None:need(asset_exact(a,p),'Existing candidate asset differs or is incomplete');return
   if i==4:raise
 raise ValueError('Upload did not complete')

def get_binary(a,target,n,digest=None):
 need(a['size']==n or (n is None and 0<a['size']<=4*1024*1024),'Asset size');need(type(a['size']) is int and a['size']<=128*1024**2,'Binary extent')
 for i in range(5):
  try:
   st,h,b=req(HOST+f'{API}/releases/assets/{a["id"]}',headers={'Accept':'application/octet-stream'},limit=a['size']+1)
   if st in (301,302,303,307,308):
    url=h.get('Location','');u=urllib.parse.urlsplit(url);need(u.scheme=='https' and u.hostname in ('release-assets.githubusercontent.com','objects.githubusercontent.com'),'Unsafe asset redirect');st,h,b=req(url,limit=a['size']+1,authorization=False)
   b=checked(st,h,b,'binary source read');actual=hashlib.sha256(b).hexdigest();need(len(b)==a['size'] and a['digest']=='sha256:'+actual and (digest is None or actual==digest),'Exact input asset');target.write_bytes(b);return
  except Retryable as e:
   if i==4:raise
   wait_retry(e,i)

# These are exact unfinished uploads from the first generation, not
# previous production assets. All other retained entries remain immutable.
STARTER_RECOVERY={
 505662977: (979423000,'9f63ed5aae32035c386757fadde7a99712eee864ef5b178fbe661771ed396c84.zip',10887954,'piconframes-glass-black-gold-608e541d5b608dc5','29a3d1c65084f96d91785548ca62e7ee2b4e9e02'),
 505663349: (979422883,'9bdcf0695316bace573470d42caf443629ad75c88e5746e96e1d03afe23adb4a.zip',76613596,'piconframes-glass-black-ruby-608e541d5b608dc5','29a3d1c65084f96d91785548ca62e7ee2b4e9e02'),
 505658035: (979421761,'fe56115a21936bfa865b3b5635cf02809d35797421746015447a2096b1dc5e9a.zip',105038787,'piconframes-glass-black-diamond-608e541d5b608dc5','29a3d1c65084f96d91785548ca62e7ee2b4e9e02'),
 505648720: (979422755,'ff5e0a97cba50bda58865902d51e424a43e85637145fdbe58cabb73c64c42c3b.zip',71255732,'piconframes-night-aux-608e541d5b608dc5','9a3d5d0af7b41010d526489fa25d3a4f995b51a1'),
}

def recover_exact_starter(r,a,p,inventory):
 rid=r['id'];spec=STARTER_RECOVERY.get(rid)
 need(spec is not None,'No exact starter recovery authorization')
 aid,name,size,tag,target=spec
 need(p.name==name and p.stat().st_size==size and hashlib.file_digest(p.open('rb'),'sha256').hexdigest()==name[:-4],'Locally regenerated exact starter payload differs')
 path=f'{API}/releases/assets/{aid}'
 def verify_asset(x):
  need(x['id']==aid and x['name']==name and x['state']=='starter' and x['digest'] is None and x['size']==size and x['download_count']==0,'Starter changed; no deletion')
 def verify_release():
  q=get_json(f'{API}/releases/{rid}')
  need(q['id']==rid and q['draft'] and q['prerelease'] and q['tag_name']==tag and q['target_commitish']==target,'Not exact original draft')
 verify_asset(a);verify_release();verify_asset(get_json(path))
 before=inventory(rid);verify_asset(before[name])
 # An unsuccessful upload may have a nonzero listed size. Read the actual
 # authenticated binary endpoint and only proceed on explicit absent bytes.
 st,h,b=req(HOST+path,headers={'Accept':'application/octet-stream'},limit=size+1)
 if st in (301,302,303,307,308):
  url=h.get('Location','');u=urllib.parse.urlsplit(url)
  need(u.scheme=='https' and u.hostname in ('release-assets.githubusercontent.com','objects.githubusercontent.com'),'Unsafe starter redirect')
  st,h,b=req(url,limit=size+1,authorization=False)
 print('STARTER_BINARY_PROBE',rid,aid,st,len(b),h.get('Content-Type',''),flush=True)
 if st==200 and len(b)==size and hashlib.sha256(b).hexdigest()==name[:-4]:
  raise ValueError('Starter contains verified complete binary; retained, requires reconciliation')
 need(st in (404,410) or (st==200 and len(b)==0),'Starter binary absence not proven; no deletion')
 verify_release();verify_asset(get_json(path))
 current=inventory(rid);verify_asset(current[name])
 def identity(x):
  return (x['id'],x['name'],x['state'],x['size'],x['digest'])
 need({n:identity(x) for n,x in current.items()}=={n:identity(x) for n,x in before.items()},'Draft inventory changed')
 st,h,b=req(HOST+path,'DELETE',limit=64*1024)
 checked(st,h,b,'exact unfinished starter deletion',(204,))
 after=inventory(rid)
 need(name not in after and {n:identity(x) for n,x in after.items()}=={n:identity(x) for n,x in current.items() if n!=name},'Unexpected draft inventory after recovery')
 print('STARTER_RECOVERED',rid,aid,name,'preserved',len(after),flush=True)
