"""抓 GitHub 本週熱門專案＋AI 新聞 RSS，累積到 data.json，產生 index.html。只用標準函式庫。"""
import json, math, os, re, shutil, sys, urllib.error, urllib.request, urllib.parse, xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from html import escape
from collections import Counter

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
    d = d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    # 亂填的日期（9999 年、未來、太舊）一律當作現在，避免時區換算爆掉讓整天建置停擺
    return d if NOW - timedelta(days=3650) < d < NOW + timedelta(days=2) else NOW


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
    items = json.loads(get("https://api.github.com/search/repositories?" + q, gh_headers("application/vnd.github+json")))["items"]
    return [{"name": r["full_name"], "url": r["html_url"], "desc": r["description"] or "",
             "stars": r["stargazers_count"], "lang": r["language"] or "", "created": r["created_at"],
             "forks": r["forks_count"], "topics": r.get("topics") or [], "homepage": r.get("homepage") or "",
             "license": (r.get("license") or {}).get("spdx_id") or ""} for r in items]


def gh_headers(accept):
    h = {"Accept": accept}
    if os.environ.get("GITHUB_TOKEN"):
        h["Authorization"] = "Bearer " + os.environ["GITHUB_TOKEN"]
    return h


def fetch_readme(name):
    """GitHub 轉好的 README HTML（GitHub 已做過消毒；頁面另有 CSP 擋腳本）。"""
    try:
        html = get(f"https://api.github.com/repos/{name}/readme", gh_headers("application/vnd.github.html")).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return ""
        raise
    return html[:300_000]


def merge(data):
    today = NOW.date().isoformat()
    try:
        for r in fetch_repos():
            old = data["repos"].get(r["name"], {})
            r["first_seen"] = old.get("first_seen", today)
            if "readme" in old:
                r["readme"] = old["readme"]
            data["repos"][r["name"]] = r
    except Exception as e:  # 單一來源掛掉不擋整個建置
        print("GitHub 失敗:", e, file=sys.stderr)
    for src, url in FEEDS.items():
        try:
            for n in parse_feed(get(url), src):
                data["news"].setdefault(n["url"], n)
        except Exception as e:
            print(f"{src} 失敗:", e, file=sys.stderr)
    for r in data["repos"].values():
        if "readme" not in r and r["created"] >= (NOW - timedelta(days=7)).isoformat():
            try:
                r["readme"] = fetch_readme(r["name"])
            except Exception as e:
                print(r["name"], "README 失敗:", e, file=sys.stderr)
    cutoff = (NOW - timedelta(days=KEEP_DAYS)).isoformat()
    data["repos"] = {k: v for k, v in data["repos"].items() if v["created"] >= cutoff}
    data["news"] = {k: v for k, v in data["news"].items() if v["date"] >= cutoff}
    return data


SITE = "https://eddietclee.github.io/ai-radar/"
TPE = timezone(timedelta(hours=8))
BLIPS = 12


def a(url, text, cls=""):
    c = f' class="{cls}"' if cls else ""
    return f'<a{c} href="{escape(safe_url(url))}" target="_blank" rel="noopener">{escape(text)}</a>'


def day_label(d, today):
    diff = (today - d).days
    return "今天" if diff == 0 else "昨天" if diff == 1 else f"{d.month} 月 {d.day} 日"


def chips(name, values):
    out = f'<button type="button" class="chip" data-{name}="" aria-pressed="true">全部</button>'
    return out + "".join(f'<button type="button" class="chip" data-{name}="{escape(v)}" aria-pressed="false">{escape(v)}</button>' for v in values)


def radar(repos):
    out = []
    for i, r in enumerate(repos[:BLIPS]):
        ang = (i * 137.5) % 360           # 黃金角散開，不會疊成一排
        rad = 0.22 + 0.68 * i / BLIPS      # 星數越多越靠近中心
        x = 50 + 46 * rad * math.sin(math.radians(ang))
        y = 50 - 46 * rad * math.cos(math.radians(ang))
        out.append(f'<a href="repo/{slug(r["name"])}.html" '
                   f'aria-label="{escape(r["name"])}，{r["stars"]:,} 顆星" data-name="{escape(r["name"])}" data-stars="{r["stars"]:,}">'
                   f'<circle class="blip" cx="{x:.2f}" cy="{y:.2f}" r="{1.9 - i * 0.08:.2f}" style="animation-delay:{ang / 360 * 6 - 6:.2f}s"/></a>')
    return "".join(out)


def slug(name):
    return re.sub(r"[^A-Za-z0-9._-]", "-", name.replace("/", "--"))


def fix_links(html, name):
    """README 裡的相對路徑圖片／連結改成指回 GitHub，不然在本站會破圖。"""
    def sub(m):
        attr, path = m.group(1), m.group(2)
        if path.startswith("/"):  # 站內絕對路徑，例如 /owner/repo/blob/...
            return f'{attr}="https://github.com{path}"'
        base = f"https://raw.githubusercontent.com/{name}/HEAD/" if attr == "src" else f"https://github.com/{name}/blob/HEAD/"
        return f'{attr}="{base}{path.lstrip("./")}"'
    return re.sub(r'\b(src|href)="(?!https?:|data:|#|mailto:)([^"]+)"', sub, html)


def repo_pages(repos):
    """每個上榜專案一頁介紹，讓點進來的人先看懂再去 GitHub。"""
    shutil.rmtree("repo", ignore_errors=True)
    os.makedirs("repo")
    tpl = open("repo_template.html", encoding="utf-8").read()
    for i, r in enumerate(repos, 1):
        url = f"{SITE}repo/{slug(r['name'])}.html"
        lede = r["desc"] or "作者沒有留下簡介，可以看下面的 README 了解這個專案。"
        desc = f"{r['name']}：{r['desc'][:110]}（本週 GitHub 熱門新專案第 {i} 名，{r['stars']:,} 顆星）"
        acts = f'<a class="btn primary" href="{escape(safe_url(r["url"]))}" target="_blank" rel="noopener">到 GitHub 看原始碼</a>'
        if r.get("homepage"):
            acts += f'<a class="btn" href="{escape(safe_url(r["homepage"]))}" target="_blank" rel="noopener">專案官網</a>'
        topics = "".join(f"<span>{escape(t)}</span>" for t in r.get("topics", []))
        readme = fix_links(r.get("readme") or "", r["name"]) or '<p class="note">這個專案還沒有 README。</p>'
        ld = {"@context": "https://schema.org", "@graph": [
            {"@type": "SoftwareSourceCode", "name": r["name"], "description": r["desc"], "url": url, "codeRepository": r["url"],
             "programmingLanguage": r["lang"], "license": r.get("license") or None, "dateCreated": r["created"][:10],
             "keywords": ", ".join(r.get("topics", []))},
            {"@type": "BreadcrumbList", "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": "AI Radar", "item": SITE},
                {"@type": "ListItem", "position": 2, "name": r["name"], "item": url}]}]}
        page = tpl
        for k, v in {"NAME": escape(r["name"]), "SHORT": escape((r["desc"] or "GitHub 專案介紹")[:40]), "DESC": escape(desc),
                     "URL": url, "LEDE": escape(lede), "RANK": str(i), "STARS": f"{r['stars']:,}", "FORKS": f"{r.get('forks', 0):,}",
                     "LANG": escape(r["lang"] or "未標"), "LICENSE": escape(r.get("license") or "未標"), "CREATED": r["created"][:10],
                     "TOPICS": f'<div class="topics">{topics}</div>' if topics else "", "ACTIONS": acts,
                     "JSONLD": json.dumps(ld, ensure_ascii=False).replace("</", "<\\/"), "README": readme}.items():
            page = page.replace("{{" + k + "}}", v)
        open(f"repo/{slug(r['name'])}.html", "w", encoding="utf-8").write(page)


def render(data):
    today = NOW.astimezone(TPE).date()
    week = (NOW - timedelta(days=7)).isoformat()
    repos = sorted((r for r in data["repos"].values() if r["created"] >= week), key=lambda r: -r["stars"])[:30]
    news = sorted(data["news"].values(), key=lambda n: n["date"], reverse=True)[:60]
    top = repos[0]["stars"] if repos else 1

    repo_rows = []
    old_exists = any(r["first_seen"] != today.isoformat() for r in repos)  # 第一天全部都是新的，不標
    for i, r in enumerate(repos, 1):
        fresh = '<span class="fresh">今天新進榜</span>' if old_exists and r["first_seen"] == today.isoformat() else ""
        repo_rows.append(
            f'<li class="repo" data-lang="{escape(r["lang"])}"><span class="rank">{i}</span><div class="body">'
            f'<h3><a href="repo/{slug(r["name"])}.html">{escape(r["name"])}</a>{fresh}'
            f'<a class="gh" href="{escape(safe_url(r["url"]))}" target="_blank" rel="noopener" aria-label="{escape(r["name"])} 的 GitHub 頁面">GitHub</a></h3><p>{escape(r["desc"][:180])}</p>'
            f'<div class="facts"><span class="bar" style="--w:{r["stars"] / top * 100:.1f}%"></span>'
            f'<span class="stars">{r["stars"]:,} 顆星</span><span>{escape(r["lang"] or "未標語言")}</span></div></div></li>')

    groups, cur = [], None
    for n in news:
        d = datetime.fromisoformat(n["date"]).astimezone(TPE)
        if d.date() != cur:
            cur = d.date()
            groups.append(f'</ul></section><section class="day"><h3>{day_label(cur, today)}</h3><ul>')
        groups.append(f'<li data-source="{escape(n["source"])}">{a(n["url"], n["title"])}'
                      f'<span class="src">{escape(n["source"])}</span><time datetime="{n["date"]}">{d:%H:%M}</time></li>')
    news_html = "".join(groups)[len("</ul></section>"):] + "</ul></section>" if groups else ""

    langs = [l for l, _ in Counter(r["lang"] for r in repos if r["lang"]).most_common(6)]
    sources = sorted({n["source"] for n in news})
    today_news = sum(1 for n in news if datetime.fromisoformat(n["date"]).astimezone(TPE).date() == today)
    updated = NOW.astimezone(TPE)
    desc = f"每天台北時間早上六點更新：本週 GitHub 熱門新專案 {len(repos)} 個、今天 AI 新聞 {today_news} 則，來源包含 OpenAI、Google AI、Hugging Face、TechCrunch 等。"
    ld = {"@context": "https://schema.org", "@graph": [
        {"@type": "WebSite", "@id": SITE + "#site", "url": SITE, "name": "AI Radar", "inLanguage": "zh-Hant"},
        {"@type": "CollectionPage", "url": SITE, "name": "AI Radar｜本週 GitHub 熱門專案與 AI 新聞", "description": desc,
         "dateModified": updated.isoformat(), "isPartOf": {"@id": SITE + "#site"},
         "mainEntity": [
             {"@type": "ItemList", "name": "本週 GitHub 熱門新專案", "itemListElement": [
                 {"@type": "ListItem", "position": i, "item": {"@type": "SoftwareSourceCode", "name": r["name"], "url": r["url"],
                  "codeRepository": r["url"], "description": r["desc"], "programmingLanguage": r["lang"]}} for i, r in enumerate(repos, 1)]},
             {"@type": "ItemList", "name": "AI 新聞", "itemListElement": [
                 {"@type": "ListItem", "position": i, "url": n["url"], "name": n["title"]} for i, n in enumerate(news[:40], 1)]}]}]}
    tpl = open("template.html", encoding="utf-8").read()
    for k, v in {"REPOS": "".join(repo_rows), "NEWS": news_html, "RADAR": radar(repos), "LANGS": chips("lang", langs),
                 "SOURCES": chips("source", sources), "UPDATED": f"{updated:%Y-%m-%d %H:%M}", "UPDATED_ISO": updated.isoformat(),
                 "REPO_N": str(len(repos)), "BASE": "", "NEWS_N": str(today_news), "DESC": escape(desc), "SITE": SITE,
                 "JSONLD": json.dumps(ld, ensure_ascii=False).replace("</", "<\\/")}.items():
        tpl = tpl.replace("{{" + k + "}}", v)
    return tpl, repos, news, desc, updated


def extras(repos, news, desc, updated):
    """給搜尋引擎與 AI 引擎讀的：RSS、sitemap、llms.txt。"""
    items = "".join(f"<item><title>{escape(n['title'])}</title><link>{escape(n['url'])}</link><guid>{escape(n['url'])}</guid>"
                    f"<source url=\"{SITE}\">{escape(n['source'])}</source>"
                    f"<pubDate>{datetime.fromisoformat(n['date']).strftime('%a, %d %b %Y %H:%M:%S %z')}</pubDate></item>" for n in news[:50])
    open("feed.xml", "w", encoding="utf-8").write(
        f'<?xml version="1.0" encoding="utf-8"?><rss version="2.0"><channel><title>AI Radar</title><link>{SITE}</link>'
        f"<description>{escape(desc)}</description><language>zh-TW</language>{items}</channel></rss>")
    open("sitemap.xml", "w", encoding="utf-8").write(
        f'<?xml version="1.0" encoding="utf-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        f"<url><loc>{SITE}</loc><lastmod>{updated.date().isoformat()}</lastmod><changefreq>daily</changefreq></url>"
        + "".join(f"<url><loc>{SITE}repo/{slug(r['name'])}.html</loc></url>" for r in repos) + "</urlset>")
    lines = [f"# AI Radar", "", f"> {desc}", "", f"更新時間：{updated:%Y-%m-%d %H:%M}（台北）", "",
             "## 本週 GitHub 熱門新專案（依星數）", ""]
    lines += [f"{i}. [{r['name']}]({SITE}repo/{slug(r['name'])}.html)：{r['stars']:,} 顆星，{r['lang'] or '未標語言'}。{r['desc']}" for i, r in enumerate(repos, 1)]
    lines += ["", "## 最新 AI 新聞", ""]
    lines += [f"- [{n['title']}]({n['url']})（{n['source']}，{n['date'][:10]}）" for n in news[:50]]
    lines += ["", "## 機器可讀資料", "", f"- 完整 JSON：{SITE}data.json", f"- RSS：{SITE}feed.xml"]
    open("llms.txt", "w", encoding="utf-8").write("\n".join(lines) + "\n")


if __name__ == "__main__":
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    try:
        data = json.load(open("data.json", encoding="utf-8"))
    except FileNotFoundError:
        data = {"repos": {}, "news": {}}
    if "--offline" not in sys.argv:  # --offline：只用現有 data.json 重新產頁，改版面時用
        data = merge(data)
        json.dump(data, open("data.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    html_out, repos, news, desc, updated = render(data)
    open("index.html", "w", encoding="utf-8").write(html_out)
    extras(repos, news, desc, updated)
    repo_pages(repos)
    print(f"repos={len(data['repos'])} news={len(data['news'])}")
