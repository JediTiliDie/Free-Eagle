import os, re, json, sqlite3, hashlib, logging, time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import quote_plus, urlparse, urlunparse
import requests
import feedparser
from bs4 import BeautifulSoup

DB = "data/giveaways.sqlite3"
WEBHOOK = os.environ.get("DISCORD_WEBHOOK_URL", "").strip()
UA = "FreePrizeHunter/1.0 (personal giveaway discovery bot)"
TIMEOUT = 18
CATEGORIES = {
    "Cash": ["cash", "money", "sweepstakes cash", "win $"],
    "Vehicles": ["car", "truck", "vehicle", "motorcycle", "rv"],
    "Electronics": ["electronics", "laptop", "computer", "phone", "tablet", "gaming"],
    "Travel": ["travel", "vacation", "trip", "cruise", "hotel", "airfare"],
    "Outdoor / Sporting Goods": ["mountain bike", "bicycle", "camping", "kayak", "fishing", "outdoor", "sporting"],
    "Gift Cards": ["gift card", "giftcard", "store credit"],
}
GENERIC = ["prize", "giveaway", "sweepstakes", "contest", "win"]
NO_PURCHASE = [
    "no purchase necessary", "no purchase or payment necessary",
    "no purchase is necessary", "without making a purchase",
    "purchase is not necessary", "free to enter"
]
US_TERMS = ["50 united states", "united states", "u.s. residents", "us residents",
            "legal residents of the united states", "residents of the 50 states"]
PURCHASE_FLAGS = [
    "purchase required", "must purchase", "buy to enter", "order to enter",
    "purchase to enter", "paid entry", "payment required"
]
CLAIM_FEE_FLAGS = ["pay to claim", "claim fee", "processing fee", "shipping fee to claim"]
SOURCES = [
    ("Google News — giveaways", "https://news.google.com/rss/search?q=" +
     quote_plus('("giveaway" OR "sweepstakes") ("no purchase necessary" OR "free to enter") United States') +
     "&hl=en-US&gl=US&ceid=US:en"),
]
REDDIT_QUERIES = [
    'giveaway "no purchase necessary"',
    'sweepstakes "no purchase necessary"',
    'free giveaway USA',
    'win prize sweepstakes US',
]
SUBREDDITS = ["giveaways", "sweepstakes", "contests", "freebies"]

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

def now():
    return datetime.now(timezone.utc)

def db_init():
    os.makedirs("data", exist_ok=True)
    con = sqlite3.connect(DB)
    con.execute("""CREATE TABLE IF NOT EXISTS seen (
        url TEXT PRIMARY KEY, title TEXT, first_seen TEXT, category TEXT)""")
    con.commit()
    return con

def clean_url(url):
    try:
        p = urlparse(url)
        # Drop tracking parameters while preserving meaningful query strings only when needed.
        return urlunparse((p.scheme, p.netloc.lower(), p.path.rstrip("/"), "", "", ""))
    except Exception:
        return url

def get_page(url):
    try:
        r = requests.get(url, headers={"User-Agent": UA}, timeout=TIMEOUT,
                         allow_redirects=True)
        if r.status_code >= 400:
            return "", r.url
        soup = BeautifulSoup(r.text[:1_500_000], "html.parser")
        for tag in soup(["script", "style", "noscript", "svg"]):
            tag.decompose()
        return re.sub(r"\s+", " ", soup.get_text(" ", strip=True)).lower(), r.url
    except Exception as e:
        logging.info("Could not inspect %s: %s", url, e)
        return "", url

def parse_date(entry):
    for key in ("published_parsed", "updated_parsed"):
        value = entry.get(key)
        if value:
            try:
                return datetime.fromtimestamp(time.mktime(value), timezone.utc)
            except Exception:
                pass
    return None

def category_for(text):
    t = text.lower()
    for category, terms in CATEGORIES.items():
        if any(x in t for x in terms):
            return category
    return "Other"

def extract_deadline(text):
    patterns = [
        r"(?:ends?|ending|expires?|deadline|must enter by|entries close)\s*(?:on|by|:)?\s*"
        r"([a-z]{3,9}\s+\d{1,2},?\s+20\d{2})",
        r"(?:ends?|ending|expires?|deadline|must enter by|entries close)\s*(?:on|by|:)?\s*"
        r"(\d{1,2}/\d{1,2}/20\d{2})",
    ]
    for pat in patterns:
        m = re.search(pat, text, re.I)
        if m:
            raw = m.group(1)
            for fmt in ("%B %d, %Y", "%B %d %Y", "%b %d, %Y", "%b %d %Y", "%m/%d/%Y"):
                try:
                    return datetime.strptime(raw.replace(",", ""), fmt.replace(",", "")).replace(tzinfo=timezone.utc)
                except ValueError:
                    continue
    return None

def verify_candidate(title, url, summary, published):
    if not url.startswith(("http://", "https://")):
        return None
    host = urlparse(url).netloc.lower()
    if not host or any(x in host for x in ["bit.ly", "tinyurl.com", "t.co"]):
        return None

    page, final_url = get_page(url)
    if not page:
        return None
    text = f"{title} {summary} {page}".lower()

    # Require explicit evidence of a no-purchase entry route.
    if not any(term in text for term in NO_PURCHASE):
        return None
    if any(flag in text for flag in PURCHASE_FLAGS):
        return None

    # Require US eligibility language. Ambiguous geographic eligibility is rejected.
    if not any(term in text for term in US_TERMS):
        return None

    # Exclude suspicious prize-claim fees and obvious paid-entry schemes.
    if any(flag in text for flag in CLAIM_FEE_FLAGS):
        return None

    deadline = extract_deadline(text)
    # A dated, future closing date is required to classify a listing as current.
    if not deadline or deadline.date() < now().date():
        return None

    # Avoid obvious fake "you won" claims or requests for sensitive information.
    if any(x in text for x in ["you have already won", "claim your guaranteed prize",
                               "enter your social security number"]):
        return None

    return {
        "title": title[:180],
        "url": final_url,
        "category": category_for(text),
        "deadline": deadline.strftime("%Y-%m-%d"),
        "source": host,
        "published": published.isoformat() if published else "Unknown",
    }

def collect_feed(feed_url, label):
    found = []
    try:
        feed = feedparser.parse(feed_url, request_headers={"User-Agent": UA})
        for entry in feed.entries[:35]:
            link = entry.get("link", "")
            title = entry.get("title", "Giveaway")
            summary = BeautifulSoup(entry.get("summary", ""), "html.parser").get_text(" ", strip=True)
            published = parse_date(entry)
            item = verify_candidate(title, link, summary, published)
            if item:
                item["discovered_via"] = label
                found.append(item)
    except Exception as e:
        logging.warning("Feed error %s: %s", label, e)
    return found

def collect_all():
    results = []
    for label, url in SOURCES:
        results.extend(collect_feed(url, label))

    # Reddit public RSS search feeds and selected community feeds.
    for query in REDDIT_QUERIES:
        url = "https://www.reddit.com/search.rss?q=" + quote_plus(query) + "&sort=new&limit=25"
        results.extend(collect_feed(url, "Reddit search"))
    for sub in SUBREDDITS:
        url = f"https://www.reddit.com/r/{sub}/new/.rss"
        results.extend(collect_feed(url, f"Reddit r/{sub}"))

    # Deduplicate within this run by canonical URL.
    unique = {}
    for item in results:
        unique[clean_url(item["url"])] = item
    return list(unique.values())

def send_discord(items):
    if not WEBHOOK:
        raise RuntimeError("DISCORD_WEBHOOK_URL is not configured.")
    if not items:
        payload = {"content": "🔎 **Free Eagle** — scan complete. No new listings passed all verification checks."}
        requests.post(WEBHOOK, json=payload, timeout=15).raise_for_status()
        return

    # Discord message limit is 2000 characters; send compact batches.
    for i in range(0, len(items), 8):
        batch = items[i:i+8]
        lines = ["🎁 **Free Eagle — New screened giveaways**"]
        for x in batch:
            lines.append(
                f"\n**{x['title']}**\n"
                f"Category: {x['category']} | Deadline: {x['deadline']}\n"
                f"Source: {x['source']} | Found via: {x['discovered_via']}\n"
                f"Entry / official rules: {x['url']}"
            )
        content = "\n".join(lines)
        if len(content) > 1950:
            content = content[:1900] + "\n…"
        requests.post(WEBHOOK, json={"content": content}, timeout=15).raise_for_status()

def main():
    con = db_init()
    try:
        candidates = collect_all()
        fresh = []
        for item in candidates:
            url = clean_url(item["url"])
            try:
                con.execute("INSERT INTO seen(url,title,first_seen,category) VALUES(?,?,?,?)",
                            (url, item["title"], now().isoformat(), item["category"]))
                fresh.append(item)
            except sqlite3.IntegrityError:
                continue
        con.commit()
        send_discord(fresh)
        logging.info("Scan complete. Candidates=%d New=%d", len(candidates), len(fresh))
    finally:
        con.close()

if __name__ == "__main__":
    main()
