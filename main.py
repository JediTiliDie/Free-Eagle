import os, re, time, sqlite3, logging, json
from datetime import datetime, timezone
from urllib.parse import quote_plus, urlparse, urlunparse, urljoin, parse_qsl, urlencode
import requests, feedparser
from bs4 import BeautifulSoup

DB_PATH=os.getenv('FREE_EAGLE_DB','data/free_eagle.sqlite3')
WEBHOOK=os.getenv('DISCORD_WEBHOOK_URL','').strip()
UA=os.getenv('FREE_EAGLE_USER_AGENT','FreeEagle/3.0 personal giveaway discovery')
TIMEOUT=int(os.getenv('REQUEST_TIMEOUT','18'))
DELAY=float(os.getenv('REQUEST_DELAY','0.8'))
MAX_FEED=40
MAX_RULES=4
MAX_ALERTS=30
MAX_REVIEW_ALERTS=int(os.getenv('MAX_REVIEW_ALERTS','25'))
try:
 EXTRA_FEEDS=json.loads(os.getenv('EXTRA_FEEDS_JSON','[]'))
 if not isinstance(EXTRA_FEEDS,list): EXTRA_FEEDS=[]
except (TypeError,json.JSONDecodeError): EXTRA_FEEDS=[]
logging.basicConfig(level=logging.INFO,format='%(asctime)s %(levelname)s %(message)s')
log=logging.getLogger('free-eagle')
S=requests.Session(); S.headers.update({'User-Agent':UA,'Accept-Language':'en-US,en;q=0.9'})

QUERIES=[
 '"no purchase necessary" sweepstakes','"no purchase necessary" giveaway','"no purchase necessary" contest',
 '"alternate method of entry" sweepstakes','"free method of entry" sweepstakes',
 'US giveaway win prize contest','United States sweepstakes cash prize','win car truck vehicle sweepstakes USA',
 'electronics laptop gaming giveaway USA','vacation travel trip sweepstakes USA',
 'mountain bike bicycle outdoor gear giveaway USA','gift card giveaway sweepstakes USA',
 'cash prize giveaway sweepstakes USA','brand official sweepstakes giveaway USA',
 'site:reddit.com/r/giveaways giveaway','site:reddit.com/r/sweepstakes sweepstakes',
 'site:reddit.com/r/contests giveaway']
SUBS=['giveaways','sweepstakes','contests','freebies']
NO_PURCHASE=['no purchase necessary','no purchase or payment necessary','no purchase is necessary',
 'no purchase required','without making a purchase','purchase is not necessary','free method of entry',
 'alternate method of entry','alternative method of entry']
US_TERMS=['united states','u.s. residents','us residents','legal residents of the united states',
 'legal residents of the 50 united states','residents of the 50 states','50 united states',
 'fifty united states','district of columbia']
PURCHASE_FLAGS=['purchase required','must purchase','purchase to enter','buy to enter','order to enter',
 'paid entry','payment required to enter','must buy']
FEE_FLAGS=['pay a fee to claim','pay to claim your prize','processing fee to receive your prize',
 'wire a fee to claim','send money to claim your prize']
RULE_WORDS=['official rules','sweepstakes rules','contest rules','giveaway rules','rules and regulations',
 'rules & regulations','terms and conditions','terms & conditions']
DATE_PATTERNS=[
 r'(?:ends?|ending|expires?|expiration|deadline|entries close|enter by|through)\D{0,50}([A-Za-z]{3,9}\s+\d{1,2},?\s+20\d{2})',
 r'(?:ends?|ending|expires?|expiration|deadline|entries close|enter by|through)\D{0,50}(\d{1,2}/\d{1,2}/20\d{2})',
 r'(?:ends?|ending|expires?|expiration|deadline|entries close|enter by|through)\D{0,50}(20\d{2}-\d{2}-\d{2})',
 r'(?:ends?|ending|expires?|expiration|deadline|entries close|enter by|through)\D{0,50}([A-Za-z]{3,9}\s+\d{1,2}(?:st|nd|rd|th),?\s+20\d{2})']
CATS={'Cash':['cash','money','cash prize'],'Vehicles':['car','truck','vehicle','motorcycle','rv'],
 'Electronics':['electronics','laptop','computer','phone','tablet','gaming','console'],
 'Travel':['travel','vacation','trip','cruise','hotel','airfare'],
 'Outdoor / Sporting Goods':['mountain bike','bicycle','camping','kayak','fishing','outdoor','sporting'],
 'Gift Cards':['gift card','giftcard','store credit']}
STATS={k:0 for k in ['feeds_ok','feeds_failed','feed_entries','pages_ok','pages_failed','rules_pages',
 'screened','review','purchase_rejected','fee_rejected','expired_rejected','duplicates']}

def now(): return datetime.now(timezone.utc)
def norm_url(url):
 try:
  p=urlparse(url.strip())
  if p.scheme not in ('http','https') or not p.netloc:return ''
  q=[(k,v) for k,v in parse_qsl(p.query,keep_blank_values=True) if not k.lower().startswith('utm_') and k.lower() not in {'fbclid','gclid','mc_cid','mc_eid'}]
  return urlunparse((p.scheme,p.netloc.lower(),p.path.rstrip('/'),'',urlencode(q),''))
 except Exception:return ''
def page_text(html):
 soup=BeautifulSoup(html,'html.parser')
 for x in soup(['script','style','noscript','svg','iframe']):x.decompose()
 return re.sub(r'\s+',' ',soup.get_text(' ',strip=True)).lower()
def fetch(url):
 try:
  time.sleep(DELAY); r=S.get(url,timeout=TIMEOUT,allow_redirects=True)
  if r.status_code in (401,403,429):
   STATS['pages_failed']+=1; log.info('Source access limited (%s): %s',r.status_code,url); return '',r.url,[]
  r.raise_for_status(); STATS['pages_ok']+=1
  soup=BeautifulSoup(r.text[:2500000],'html.parser'); links=[]
  for a in soup.find_all('a',href=True):
   label=(a.get_text(' ',strip=True)+' '+a['href']).lower()
   target=urljoin(r.url,a['href'])
   if any(w in label for w in RULE_WORDS) and urlparse(target).netloc==urlparse(r.url).netloc:links.append(target)
  return page_text(r.text[:2500000]),r.url,list(dict.fromkeys(links))[:MAX_RULES]
 except Exception as e:
  STATS['pages_failed']+=1; log.info('Fetch failed %s: %s',type(e).__name__,url); return '',url,[]
def parse_date(t):
 for pat in DATE_PATTERNS:
  m=re.search(pat,t,re.I)
  if m:
   raw=re.sub(r'(st|nd|rd|th)', '', m.group(1), flags=re.I).replace(',','')
   for fmt in ('%B %d %Y','%b %d %Y','%m/%d/%Y','%Y-%m-%d'):
    try:return datetime.strptime(raw,fmt).replace(tzinfo=timezone.utc)
    except ValueError:pass
 return None
def category(t):return next((k for k,v in CATS.items() if any(x in t for x in v)),'Other')
def evidence(t,phrases):
 for p in phrases:
  i=t.find(p)
  if i>=0:return t[max(0,i-80):i+len(p)+100]
 return ''
def feed_candidates(url,label):
 out=[]
 try:
  f=feedparser.parse(url,request_headers={'User-Agent':UA}); STATS['feeds_ok']+=1
  entries=f.entries[:MAX_FEED]; STATS['feed_entries']+=len(entries)
  for e in entries:
   title=BeautifulSoup(e.get('title','Giveaway'),'html.parser').get_text(' ',strip=True)
   summary=BeautifulSoup(e.get('summary',''),'html.parser').get_text(' ',strip=True).lower()
   if e.get('link'):out.append({'title':title or 'Giveaway listing','url':e['link'],'summary':summary,'via':label})
 except Exception as e:STATS['feeds_failed']+=1;log.warning('Feed failed %s: %s',label,type(e).__name__)
 return out
def discover():
 out=[]
 for q in QUERIES:
  u='https://news.google.com/rss/search?q='+quote_plus(q)+'&hl=en-US&gl=US&ceid=US:en'
  out+=feed_candidates(u,'Google News')
 for q in ['giveaway','sweepstakes','contest','"no purchase necessary"']:
  u='https://www.reddit.com/search.rss?q='+quote_plus(q)+'&sort=new&limit=25'
  out+=feed_candidates(u,'Reddit search')
 for sub in SUBS:out+=feed_candidates(f'https://www.reddit.com/r/{sub}/new/.rss',f'Reddit r/{sub}')
 for feed_url in EXTRA_FEEDS:
  if isinstance(feed_url,str) and feed_url.startswith(('http://','https://')):
   out+=feed_candidates(feed_url,'Configured promotion feed')
 unique={}
 for x in out:
  key=norm_url(x['url'])
  if key:unique.setdefault(key,x)
 return list(unique.values())
def inspect(c):
 url=norm_url(c['url']); text,final,rules=fetch(url); parts=[c.get('summary',''),text]
 for ru in rules:
  rt,_,_=fetch(ru)
  if rt:parts.append(rt);STATS['rules_pages']+=1
 t=' '.join(parts)
 if any(x in t for x in PURCHASE_FLAGS):STATS['purchase_rejected']+=1;return None
 if any(x in t for x in FEE_FLAGS):STATS['fee_rejected']+=1;return None
 np=any(x in t for x in NO_PURCHASE); us=any(x in t for x in US_TERMS); d=parse_date(t)
 if d is not None and d.date()<now().date():
  STATS['expired_rejected']+=1
  return None

 # Keep uncertain candidates as clickable manual-review listings.
 # They are NOT represented as confirmed free or eligible promotions.
 missing=[]
 if not np: missing.append('No-purchase wording not verified')
 if not us: missing.append('U.S. eligibility not verified')
 if d is None: missing.append('Active closing date not verified')
 if missing:
  STATS['review']+=1
  return {'title':c['title'][:170],'url':final or url,'category':category(t+' '+c.get('title','')),
   'deadline':d.strftime('%Y-%m-%d') if d else 'Not verified',
   'source':urlparse(final or url).netloc,'via':c['via'],
   'status':'NEEDS MANUAL REVIEW','missing':missing,'rules':rules,
   'np_evidence':evidence(t,NO_PURCHASE),'us_evidence':evidence(t,US_TERMS)}
 STATS['screened']+=1
 return {'title':c['title'][:170],'url':final or url,'category':category(t),'deadline':d.strftime('%Y-%m-%d'),
 'source':urlparse(final or url).netloc,'via':c['via'],'status':'CONFIRMED ACTIVE','missing':[],
 'rules':rules,'np_evidence':evidence(t,NO_PURCHASE),'us_evidence':evidence(t,US_TERMS)}

def db_open():
 os.makedirs(os.path.dirname(DB_PATH) or '.',exist_ok=True);c=sqlite3.connect(DB_PATH)
 c.execute('CREATE TABLE IF NOT EXISTS listings(url_key TEXT PRIMARY KEY,title TEXT,first_seen TEXT,last_seen TEXT,status TEXT,deadline TEXT)');c.commit();return c
def is_new(c,x):
 key=norm_url(x['url']);row=c.execute('SELECT 1 FROM listings WHERE url_key=?',(key,)).fetchone()
 if row:
  c.execute('UPDATE listings SET last_seen=?,status=?,deadline=? WHERE url_key=?',(now().isoformat(),x['status'],x['deadline'],key));STATS['duplicates']+=1;return False
 c.execute('INSERT INTO listings VALUES(?,?,?,?,?,?)',(key,x['title'],now().isoformat(),now().isoformat(),x['status'],x['deadline']));return True
def discord(content):
 if not WEBHOOK:raise RuntimeError('DISCORD_WEBHOOK_URL secret is missing')
 r=requests.post(WEBHOOK,json={'content':content[:1950]},timeout=20)
 if r.status_code==429:
  time.sleep(min(float(r.headers.get('Retry-After','2')),30));r=requests.post(WEBHOOK,json={'content':content[:1950]},timeout=20)
 r.raise_for_status()
def main():
 if not WEBHOOK:raise RuntimeError('DISCORD_WEBHOOK_URL secret is missing')
 con=db_open()
 try:
  raw=discover();items=[]
  for c in raw:
   x=inspect(c)
   if x:items.append(x)
  confirmed=[x for x in items if x['status']=='CONFIRMED ACTIVE']
  reviews=[x for x in items if x['status']=='NEEDS MANUAL REVIEW']
  fresh=[]
  for x in confirmed:
   if is_new(con,x):fresh.append(x)
  con.commit();fresh=fresh[:MAX_ALERTS]
  report=(f'🦅 **FREE EAGLE SCAN REPORT**\nDiscovery candidates: **{len(raw)}** | Feed entries: {STATS["feed_entries"]}\n'
   f'Pages fetched: {STATS["pages_ok"]} | Page failures/blocks: {STATS["pages_failed"]}\n'
   f'Feeds read: {STATS["feeds_ok"]} | Feed failures: {STATS["feeds_failed"]} | Rules pages inspected: {STATS["rules_pages"]}\n'
   f'Confirmed active: {STATS["screened"]} | Needs manual review: {len(reviews)} | New confirmed alerts: {len(fresh)} | Previously seen: {STATS["duplicates"]}\n'
   f'Rejected purchase wording: {STATS["purchase_rejected"]} | Fee wording: {STATS["fee_rejected"]} | Expired: {STATS["expired_rejected"]}\n'
   'Review official sponsor rules before entering. Manual-review listings are NOT confirmed eligible.')
  discord(report)

  # Send clickable links for uncertain discoveries, in small Discord messages.
  review_batch=reviews[:MAX_REVIEW_ALERTS]
  for i in range(0,len(review_batch),5):
   lines=['🔎 **FREE EAGLE — LISTINGS TO REVIEW**',
    'These are discovery links only. Verify the official rules, U.S. eligibility, no-purchase method, and deadline before entering.']
   for x in review_batch[i:i+5]:
    lines += [f'\n**{x["title"]}**\nCategory: {x["category"]} | Deadline: {x["deadline"]}\nFound via: {x["via"]}\nWhy review: {"; ".join(x["missing"])}\nListing: {x["url"]}']
    if x['rules']:lines.append('Possible official rules: '+x['rules'][0])
   discord('\n'.join(lines))
  if len(reviews)>len(review_batch):
   discord(f'🔎 {len(reviews)-len(review_batch)} additional listings need review and were not posted (limit: {MAX_REVIEW_ALERTS} per scan).')

  for i in range(0,len(fresh),5):
   lines=['🎁 **FREE EAGLE — CONFIRMED GIVEAWAYS**']
   for x in fresh[i:i+5]:
    lines += [f'\n**{x["title"]}**\nStatus: **{x["status"]}** | Category: {x["category"]}\nDeadline: {x["deadline"]} | Source: {x["source"]}\nFound via: {x["via"]}\nEntry / listing: {x["url"]}']
    if x['rules']:lines.append('Official rules: '+x['rules'][0])
   discord('\n'.join(lines))
  log.info('Finished. candidates=%d confirmed=%d review=%d fresh=%d stats=%s',len(raw),len(confirmed),len(reviews),len(fresh),STATS)
 finally:con.close()

if __name__=='__main__':main()
