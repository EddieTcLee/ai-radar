"""抓 GitHub 本週熱門專案＋AI 新聞 RSS，累積到 data.json，產生 index.html。只用標準函式庫。"""
import json, os, sys, urllib.request, urllib.parse, xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from html import escape

FEEDS = {
    "OpenAI": "https://openai.com/news/rss.xml",
    "Google AI": "https://blog.google/technology/ai/rss/",
    "Hugging Face": "https://huggingface.co/blog/feed.xml",
    "The Verge": "https://www.theverge.com/rss/ai-artificial-intelligence/index.xml",
    "TechCrunch": "https://techcrunch.com/category/artificial-intelligence/feed/",
    "MIT Tech Review": "https://www.technologyreview.com/topic/artificial-intelligence/feed",
}
KEEP_DAYS = 30
NOW = datetime.now(timezone.utc)


def get(url, headers=None):
    req = urllib.request.Request(url, headers={"User-Agent": "ai-radar", **(headers or {})})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read()


def safe_url(u):
    return u if u.startswith(("https://", "http://")) else "#"


def parse_date(s):
    if not s:
        return NOW
    try:
        d = parsedate_to_datetime(s)
    except (TypeError, ValueError):
        try:
            d = datetime.fromisoformat(s.strip().replace("Z", "+00:00"))
        except ValueError:
            return NOW
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def parse_feed(xml_bytes, source):
    root = ET.fromstring(xml_bytes)
    out = []
    for el in root.iter():
        tag = el.tag.rsplit("}", 1)[-1]
        if tag not in ("item", "entry"):
            continue
        f = {c.tag.rsplit("}", 1)[-1]: c for c in el}
        link = f.get("link")
        href = (link.get("href") or link.text or "").strip() if link is not None else ""
        date = next((f[k].text for k in ("pubDate", "published", "updated") if k in f), None)
        title = (f["title"].text or "").strip() if "title" in f else ""
        if href and title:
            out.append({"url": href, "title": title, "source": source, "date": parse_date(date).isoformat()})
    return out


def fetch_repos():
    since = (NOW - timedelta(days=7)).date().isoformat()
    q = urllib.parse.urlencode({"q": f"created:>{since}", "sort": "stars", "order": "desc", "per_page": 30})
    h = {"Accept": "application/vnd.github+json"}
    if os.environ.get("GITHUB_TOKEN"):
        h["Authorization"] = "Bearer " + os.environ["GITHUB_TOKEN"]
    items = json.loads(get("https://api.github.com/search/repositories?" + q, h))["items"]
    return [{"name": r["full_name"], "url": r["html_url"], "desc": r["description"] or "",
             "stars": r["stargazers_count"], "lang": r["language"] or "", "created": r["created_at"]} for r in items]


def merge(data):
    today = NOW.date().isoformat()
    try:
        for r in fetch_repos():
            r["first_seen"] = data["repos"].get(r["name"], {}).get("first_seen", today)
            data["repos"][r["name"]] = r
    except Exception as e:  # 單一來源掛掉不擋整個建置
        print("GitHub 失敗:", e, file=sys.stderr)
    for src, url in FEEDS.items():
        try:
            for n in parse_feed(get(url), src):
                data["news"].setdefault(n["url"], n)
        except Exception as e:
            print(f"{src} 失敗:", e, file=sys.stderr)
    cutoff = (NOW - timedelta(days=KEEP_DAYS)).isoformat()
    data["repos"] = {k: v for k, v in data["repos"].items() if v["created"] >= cutoff}
    data["news"] = {k: v for k, v in data["news"].items() if v["date"] >= cutoff}
    return data


def render(data):
    week = (NOW - timedelta(days=7)).isoformat()
    repos = sorted((r for r in data["repos"].values() if r["created"] >= week), key=lambda r: -r["stars"])[:30]
    news = sorted(data["news"].values(), key=lambda n: n["date"], reverse=True)[:80]
    repo_html = "".join(
        f'<a class="card" href="{escape(safe_url(r["url"]))}" target="_blank" rel="noopener">'
        f'<div class="meta">★ {r["stars"]:,}　{escape(r["lang"])}</div>'
        f'<h3>{escape(r["name"])}</h3><p>{escape(r["desc"][:160])}</p></a>' for r in repos)
    news_html = "".join(
        f'<li><a href="{escape(safe_url(n["url"]))}" target="_blank" rel="noopener">{escape(n["title"])}</a>'
        f'<span class="meta">{escape(n["source"])} · {n["date"][:10]}</span></li>' for n in news)
    tpl = open(os.path.join(os.path.dirname(__file__), "template.html"), encoding="utf-8").read()
    return (tpl.replace("{{REPOS}}", repo_html).replace("{{NEWS}}", news_html)
               .replace("{{UPDATED}}", NOW.astimezone(timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M")))


if __name__ == "__main__":
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    try:
        data = json.load(open("data.json", encoding="utf-8"))
    except FileNotFoundError:
        data = {"repos": {}, "news": {}}
    data = merge(data)
    json.dump(data, open("data.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    open("index.html", "w", encoding="utf-8").write(render(data))
    print(f"repos={len(data['repos'])} news={len(data['news'])}")
