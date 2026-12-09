#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
北石化通知监控 · 云端版（GitHub Actions 用）
抓取 4 个通知列表 -> 去重入库 -> 生成 index.html（自包含，可被 GitHub Pages 直接托管）

用法:
    python scraper.py            # 联网抓取并生成 index.html
    python scraper.py --rebuild  # 不联网，仅用 data/history.jsonl 重新生成页面
"""
import sys, os, re, json, time, ssl, datetime, urllib.request, urllib.parse

CST = datetime.timezone(datetime.timedelta(hours=8))


def now_cst():
    """统一用北京时间，避免 GitHub 机器走 UTC 导致页面时间差 8 小时"""
    return datetime.datetime.now(CST)

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(ROOT, "data")
HIST = os.path.join(DATA_DIR, "history.jsonl")
CSV = os.path.join(DATA_DIR, "history.csv")
CFG = os.path.join(ROOT, "config.json")
OUT = os.path.join(ROOT, "index.html")

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")

DEFAULTS = {
    "sinceDate": "2024-09-01",
    "maxPages": 80,
    "sources": [
        {"key": "school", "name": "学校通知", "tag": "学校", "url": "https://www.bipt.edu.cn/tzgg/index.htm", "enabled": True},
        {"key": "jwc", "name": "教务处", "tag": "教务", "url": "https://www.bipt.edu.cn/pub/jwc/tzgg/index.htm", "enabled": True},
        {"key": "info", "name": "信息门户", "tag": "门户", "url": "https://info.bipt.edu.cn/xxxx/xxtzgg/index.htm", "enabled": True},
        {"key": "syy", "name": "生药学院", "tag": "生药", "url": "https://www.bipt.edu.cn/pub/shengyaoxueyuan/tzgg/index.htm", "enabled": True},
    ],
    "topics": [{
        "key": "race", "name": "竞赛",
        "keywords": ["竞赛", "大赛", "挑战杯", "互联网+", "创新创业", "学科竞赛", "选拔赛", "校赛", "省赛", "国赛",
                     "总决赛", "赛区", "获奖", "喜报", "获奖名单", "一等奖", "二等奖", "三等奖", "特等奖",
                     "金奖", "银奖", "铜奖", "优秀奖", "蓝桥杯", "数学建模", "生命科学竞赛", "节能减排",
                     "电子设计", "程序设计", "机器人", "创新创业训练", "URT", "致远杯", "作品征集", "征文"],
        "block": ["奖学金", "奖助学金", "助学金", "奖教金", "助学贷款",
                  "中标公告", "采购", "招标", "询价", "磋商", "废标", "租赁", "维保", "中标结果", "项目采购",
                  "会务", "成交公告", "比选公告",
                  "教师", "教职工", "教学奖", "评选办法", "数据信息采集"],
        "allow": ["大学生", "学生", "研究生", "参赛", "团队"],
    }],
}

CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE


def load_cfg():
    if os.path.exists(CFG):
        try:
            with open(CFG, "r", encoding="utf-8") as f:
                c = json.load(f)
            for k, v in DEFAULTS.items():
                c.setdefault(k, v)
            return c
        except Exception as e:
            print("config.json 解析失败，用内置配置:", e)
    return dict(DEFAULTS)


def fetch(url, retry=2, timeout=30):
    last = None
    for i in range(retry + 1):
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": UA,
                "Accept-Language": "zh-CN,zh;q=0.9",
            })
            with urllib.request.urlopen(req, timeout=timeout, context=CTX) as r:
                raw = r.read()
            txt = raw.decode("utf-8", "replace")
            if txt.count("\ufffd") > 20:
                txt = raw.decode("gb18030", "ignore")
            return txt
        except Exception as e:
            last = e
            time.sleep(1.5 * (i + 1))
    raise last


def clean(text):
    text = re.sub(r"(?s)<[^>]+>", " ", text)
    for a, b in [("&nbsp;", " "), ("&amp;", "&"), ("&lt;", "<"), ("&gt;", ">"), ("&quot;", '"')]:
        text = text.replace(a, b)
    return re.sub(r"\s+", " ", text).strip()


DATE_RE = re.compile(r"(20\d{2})\s*[-./年]\s*(\d{1,2})\s*[-./月]\s*(\d{1,2})")


def parse_items(html, base_url):
    items, seen = [], set()
    for m in re.finditer(r"(?is)<li\b[^>]*>(.*?)</li>", html):
        chunk = m.group(1)
        if len(chunk) > 3000:
            continue
        dm = DATE_RE.search(chunk)
        if not dm:
            continue
        am = re.search(r'(?is)<a\b[^>]*?href\s*=\s*"([^"]+)"[^>]*>(.*?)</a>', chunk)
        if not am:
            continue
        href = am.group(1).strip()
        if re.match(r"^(javascript:|#|mailto:)", href):
            continue
        title = clean(am.group(2))
        title = re.sub(r"^\d{4}\s*[-./年]\s*\d{1,2}\s*[-./月]\s*\d{1,2}\s*日?\s*", "", title).strip()
        title = re.sub(r"\s*\d{4}\s*[-./年]\s*\d{1,2}\s*[-./月]\s*\d{1,2}\s*日?\s*$", "", title).strip()
        ta = re.search(r'(?is)\btitle\s*=\s*"([^"]+)"', am.group(0))
        if ta and len(ta.group(1).strip()) > len(title):
            title = ta.group(1).strip()
        if len(title) < 4:
            continue
        if re.match(r"^(更多|查看更多|首页|上一页|下一页|尾页|返回)", title):
            continue
        url = href if href.startswith("http") else urllib.parse.urljoin(base_url, href)
        if url in seen:
            continue
        seen.add(url)
        try:
            d = datetime.date(int(dm.group(1)), int(dm.group(2)), int(dm.group(3)))
        except ValueError:
            continue
        items.append({"t": title, "d": d.isoformat(), "u": url})
    return items


def get_excerpt(url):
    try:
        html = fetch(url, retry=0)
        html = re.sub(r"(?is)<(script|style|head|nav|footer)[^>]*>.*?</\1>", " ", html)
        best = ""
        for c in re.finditer(r'(?is)<div[^>]+class="[^"]*(?:article|content|detail|TRS_Editor|conTxt|zoom)[^"]*"[^>]*>', html):
            seg = html[c.start(): c.start() + 12000]
            txt = clean(seg)
            txt = re.sub(r"(?s)版权所有.*$", "", txt)
            txt = re.sub(r"^\s*(保存信息|关闭窗口)\s*", "", txt)
            if len(txt) > len(best):
                best = txt
        if len(best) < 60:
            return ""
        return best[:600]
    except Exception:
        return ""


def load_history():
    rows = []
    if os.path.exists(HIST):
        with open(HIST, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    o = json.loads(line)
                    if o.get("u"):
                        rows.append(o)
                except Exception:
                    pass
    return rows


def save_history(rows):
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(HIST, "w", encoding="utf-8", newline="") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def save_csv(rows):
    import csv
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(CSV, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["发布日期", "来源", "标题", "链接", "首次抓取", "摘要"])
        for h in sorted(rows, key=lambda x: x.get("d", ""), reverse=True):
            w.writerow([h.get("d", ""), h.get("sn", ""), h.get("t", ""), h.get("u", ""), h.get("f", ""), h.get("x", "")])


STATUS = os.path.join(DATA_DIR, "source_status.json")
NEWFILE = os.path.join(DATA_DIR, "new_items.json")
LOCAL_HIST = os.path.join(DATA_DIR, "local_history.jsonl")


def load_status():
    if os.path.exists(STATUS):
        try:
            with open(STATUS, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}
    return {}


def save_status(st):
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(STATUS, "w", encoding="utf-8", newline="") as f:
        json.dump(st, f, ensure_ascii=False, indent=2)


def load_newmap():
    m = {}
    if not os.path.exists(NEWFILE):
        return m
    try:
        with open(NEWFILE, "r", encoding="utf-8") as f:
            m = json.load(f) or {}
    except Exception:
        return {}
    cut = now_cst().replace(tzinfo=None) - datetime.timedelta(days=7)
    out = {}
    for k, v in m.items():
        try:
            if datetime.datetime.strptime(str(v)[:19], "%Y-%m-%d %H:%M:%S") >= cut:
                out[k] = v
        except Exception:
            pass
    return out


def save_newmap(m):
    try:
        with open(NEWFILE, "w", encoding="utf-8", newline="") as f:
            json.dump(m, f, ensure_ascii=False)
    except Exception as e:
        print("保存 new_items.json 失败:", e)


def load_local_history():
    """由校园网内的电脑推送过来的补充数据（云端只读合并，不回写）"""
    if not os.path.exists(LOCAL_HIST):
        return []
    out = []
    with open(LOCAL_HIST, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                o = json.loads(line)
                if o.get("u"):
                    out.append(o)
            except Exception:
                pass
    return out


def match_topics(title, topics):
    out = []
    hay = (title or "").lower()
    for t in topics:
        if not any(k and k.lower() in hay for k in t.get("keywords", [])):
            continue
        if any(b and b.lower() in hay for b in t.get("block", [])):
            if not any(a and a.lower() in hay for a in t.get("allow", [])):
                continue
        out.append(t["key"])
    return out


def esc(s):
    return (s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def ago(d):
    try:
        dd = datetime.date.fromisoformat(d)
    except Exception:
        return ""
    n = (now_cst().date() - dd).days
    if n <= 0:
        return "今天"
    if n == 1:
        return "昨天"
    if n < 30:
        return "%d 天前" % n
    return ""


CSS = """*{margin:0;padding:0;box-sizing:border-box;-webkit-tap-highlight-color:transparent}
body{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",Roboto,sans-serif;background:#eef2f7;color:#26303d;padding:16px 12px 44px;line-height:1.5}
.wrap{max-width:860px;margin:0 auto}
.hero{background:linear-gradient(135deg,#14508f,#2b7fd4);color:#fff;border-radius:16px;padding:20px 20px 18px;box-shadow:0 8px 22px rgba(20,80,143,.22)}
.hero h1{font-size:19px;font-weight:650;letter-spacing:.4px}
.hero .sub{font-size:12.5px;opacity:.88;margin-top:6px}
.hero .stats{display:flex;gap:8px;margin-top:13px;flex-wrap:wrap}
.stat{background:rgba(255,255,255,.16);border:1px solid rgba(255,255,255,.2);border-radius:10px;padding:6px 10px;font-size:11.5px}
.stat b{font-size:14.5px;font-weight:650;margin-right:3px}
.searchbar{margin:14px 0 10px;position:relative}
.searchbar input{width:100%;border:1px solid #d5dfeb;background:#fff;border-radius:12px;padding:12px 14px 12px 38px;font-size:14px;color:#243244;outline:none;box-shadow:0 1px 6px rgba(31,58,95,.05)}
.searchbar input:focus{border-color:#7fb0e3;box-shadow:0 0 0 3px rgba(43,127,212,.12)}
.searchbar .ic{position:absolute;left:13px;top:11px;color:#9fb0c4;font-size:15px}
.chips{display:flex;gap:7px;flex-wrap:wrap;margin-bottom:12px}
.chip{border:1px solid #d6e0ec;background:#fff;color:#48607a;font-size:12.5px;padding:6px 12px;border-radius:18px;cursor:pointer;user-select:none;transition:.15s}
.chip:hover{border-color:#9dbadd}
.chip.on{background:#1e6fc4;border-color:#1e6fc4;color:#fff;box-shadow:0 3px 10px rgba(30,111,196,.26)}
.chip span{opacity:.62;font-size:11px;margin-left:4px}
.card{background:#fff;border-radius:16px;box-shadow:0 2px 14px rgba(31,58,95,.07);overflow:hidden}
.item{padding:13px 16px;border-bottom:1px solid #f2f5f9}
.item:last-child{border-bottom:none}
.item:hover{background:#f8fbfe}
.item.hide{display:none}
.hide{display:none}
.t{display:block;font-size:14.5px;color:#1d2a38;text-decoration:none;line-height:1.55;font-weight:500}
.t:hover{color:#1e6fc4}
.new{display:inline-block;font-size:10px;font-weight:700;color:#fff;background:#e5484d;border-radius:4px;padding:1px 4px;margin-left:6px;vertical-align:2px}
.meta{display:flex;align-items:center;gap:8px;margin-top:7px;font-size:11.5px;color:#93a1b3;flex-wrap:wrap}
.badge{font-size:10.5px;padding:1px 6px;border-radius:4px;font-weight:600}
.b-school{background:#e8f1fc;color:#1a6cc0}
.b-jwc{background:#eaf6ee;color:#2f8752}
.b-info{background:#fdf1e6;color:#b06a1e}
.b-syy{background:#f2eefc;color:#6b52b8}
.b-topic{background:#fdeaea;color:#c23a3a}
.chip-topic{border-color:#f0c8c8;color:#b13434}
.chip-topic:hover{border-color:#e59a9a}
.chip-topic.on{background:#d94b4b;border-color:#d94b4b;color:#fff;box-shadow:0 3px 10px rgba(217,75,75,.26)}
.date{font-variant-numeric:tabular-nums}
.ago::before{content:"\u00b7 ";margin-right:2px}
.note{background:#f4f7fb;border:1px solid #e2eaf4;color:#5b7089;border-radius:10px;padding:9px 12px;font-size:11.5px;margin-bottom:10px;line-height:1.65}
.ex{margin-top:6px;font-size:12.5px;color:#7c8b9d;line-height:1.6;display:none}
.item.open .ex{display:block}
.morebtn{width:100%;border:none;background:#fff;color:#1e6fc4;font-size:13.5px;padding:14px;cursor:pointer;border-top:1px solid #f0f4f9}
.morebtn:hover{background:#f8fbfe}
.err{background:#fff7e6;border:1px solid #ffe0b2;color:#a2621a;border-radius:12px;padding:11px 14px;font-size:12.5px;margin-bottom:12px}
.foot{text-align:center;font-size:11.5px;color:#a9b6c5;padding:14px 0 0;line-height:1.7}
.empty{color:#93a1b3;font-size:13px;text-align:center;padding:26px}
@media(max-width:600px){
body{padding:12px 9px 30px}
.hero{padding:17px 15px;border-radius:14px}
.hero h1{font-size:17.5px}
.item{padding:12px 13px}
.t{font-size:14px}
}"""

JS = """var filter='all', kw='';
var items=[].slice.call(document.querySelectorAll('.item'));
var RKEY='bipt_read_v1', READ={};
try{ READ = JSON.parse(localStorage.getItem(RKEY)||'{}') || {}; }catch(e){ READ={}; }
function saveRead(){
  try{
    var ks=Object.keys(READ);
    if(ks.length>5000){ ks.sort(function(a,b){return READ[a]-READ[b]}); ks.slice(0,ks.length-5000).forEach(function(k){delete READ[k]}); }
    localStorage.setItem(RKEY, JSON.stringify(READ));
  }catch(e){}
}
function markRead(u){ if(!u){return} READ[u]=Date.now(); saveRead(); }
function clearNew(el){ el.classList.remove('is-new'); var s=el.querySelector('.new'); if(s){s.parentNode.removeChild(s)} }
items.forEach(function(el){
  var a=el.querySelector('a.t'); if(!a){return}
  var u=a.getAttribute('href');
  if(u && READ[u]){ clearNew(el) }
  ['click','auxclick'].forEach(function(ev){
    a.addEventListener(ev,function(){ markRead(u); clearNew(el) });
  });
});
function apply(){
  var n=0;
  items.forEach(function(el){
    var okF;
    if(filter==='all'){okF=true}
    else if(filter==='new'){okF=el.classList.contains('is-new')}
    else if(filter.indexOf('topic:')===0){okF=el.classList.contains('topic-'+filter.substring(6))}
    else{okF=el.classList.contains('s-'+filter)}
    var okK = !kw || (el.getAttribute('data-k')||'').indexOf(kw)>=0;
    el.dataset.match = (okF&&okK) ? '1' : '0';
    if(okF&&okK){ n++; el.classList.remove('hide') } else { el.classList.add('hide') }
  });
  var none=document.getElementById('none');
  if(none){none.classList.toggle('hide', n>0)}
}
document.querySelectorAll('.chip').forEach(function(c){
  c.addEventListener('click',function(){
    document.querySelectorAll('.chip').forEach(function(x){x.classList.remove('on')});
    c.classList.add('on'); filter=c.getAttribute('data-f'); apply();
  });
});
var q=document.getElementById('q');
if(q){q.addEventListener('input',function(e){kw=e.target.value.trim().toLowerCase(); apply();});}
items.forEach(function(el){
  el.addEventListener('click',function(e){
    if(e.target.tagName==='A') return;
    if(el.querySelector('.ex')) el.classList.toggle('open');
  });
});
apply();"""


def render(rows, sources, topics, notes, update_time, new_urls, run_new=0, label=""):
    total = len(rows)
    src_count = {s["key"]: 0 for s in sources}
    topic_count = {t["key"]: 0 for t in topics}
    topic_name = {t["key"]: t["name"] for t in topics}
    tag_by_key = {s["key"]: s["tag"] for s in sources}
    name_by_key = {s["key"]: s["name"] for s in sources}
    ordered = [h for h in rows if h["u"] in new_urls] + [h for h in rows if h["u"] not in new_urls]
    rec_topic = {}
    for h in rows:
        k = h.get("s")
        if k in src_count:
            src_count[k] += 1
        keys = match_topics(h.get("t", ""), topics)
        rec_topic[h["u"]] = keys
        for kk in keys:
            if kk in topic_count:
                topic_count[kk] += 1

    new_count = run_new
    today = now_cst().date().isoformat()
    out = []
    a = out.append
    a('<!DOCTYPE html>')
    a('<html lang="zh-CN"><head>')
    a('<meta charset="UTF-8">')
    a('<meta name="viewport" content="width=device-width, initial-scale=1.0">')
    a('<title>北石化通知档案馆 · %s</title>' % update_time)
    a('<style>%s</style>' % CSS)
    a('</head><body><div class="wrap">')
    a('<div class="hero">')
    a('<h1>北京石油化工学院 · 通知档案馆</h1>')
    a('<div class="sub">最后更新 %s · 累计收录 %d 条 · 云端每日自动更新</div>' % (update_time, total))
    a('<div class="stats">')
    a('<div class="stat"><b>%d</b>本次新增</div>' % new_count)
    for s in sources:
        a('<div class="stat">%s <b>%d</b></div>' % (esc(s["tag"]), src_count.get(s["key"], 0)))
    a('</div></div>')

    for _n in notes:
        a('<div class="note">%s</div>' % esc(_n))

    a('<div class="searchbar"><span class="ic">&#128269;</span><input id="q" type="search" placeholder="搜索标题 / 关键词，如：四六级、竞赛、报名"></div>')
    a('<div class="chips">')
    a('<div class="chip on" data-f="all">全部<span>%d</span></div>' % total)
    for t in topics:
        a('<div class="chip chip-topic" data-f="topic:%s">%s<span>%d</span></div>'
          % (esc(t["key"]), esc(t["name"]), topic_count.get(t["key"], 0)))
    if len(new_urls) > 0:
        a('<div class="chip" data-f="new">新<span>%d</span></div>' % len(new_urls))
    for s in sources:
        a('<div class="chip" data-f="%s">%s<span>%d</span></div>'
          % (esc(s["key"]), esc(s["name"]), src_count.get(s["key"], 0)))
    a('</div>')

    a('<div class="card"><div id="list">')
    for idx, h in enumerate(ordered, 1):
        keys = rec_topic.get(h["u"], [])
        cls = "item s-" + str(h.get("s", ""))
        if h["u"] in new_urls:
            cls += " is-new"
        for k in keys:
            cls += " topic-" + k
        badges = "".join('<span class="badge b-topic">%s</span>' % esc(topic_name[k]) for k in keys if k in topic_name)
        sn_label = name_by_key.get(h.get("s"), h.get("sn", ""))
        st_label = tag_by_key.get(h.get("s"), h.get("st", ""))
        search_key = esc((h.get("t", "") + " " + sn_label + " " + st_label + " " + h.get("x", "")).lower())
        ag = ago(h.get("d", ""))
        a('<div class="%s" data-k="%s">' % (cls, search_key))
        a('<a class="t" href="%s" target="_blank" rel="noopener">%s%s</a>'
          % (esc(h.get("u", "")), esc(h.get("t", "")), '<span class="new">新</span>' if h["u"] in new_urls else ""))
        a('<div class="meta">%s<span class="badge b-%s">%s</span><span class="date">%s</span>%s</div>'
          % (badges, esc(str(h.get("s", ""))), esc(st_label), esc(h.get("d", "")),
             ('<span class="ago">%s</span>' % ag) if ag else ""))
        if h.get("x"):
            a('<div class="ex">%s</div>' % esc(h["x"]))
        a('</div>')
    a('</div>')
    a('<div class="empty hide" id="none">没有匹配的记录</div>')
    a('</div>')
    a('<div class="foot">云端每日自动抓取 · 历史永久保存在仓库 data/history.jsonl<br>'
      '数据全部来自学校官网，点击标题查看原文 · 生成于 %s</div>' % update_time)
    a('</div><script>%s</script></body></html>' % JS)
    with open(OUT, "w", encoding="utf-8", newline="") as f:
        f.write("\n".join(out))


def main():
    rebuild = "--rebuild" in sys.argv
    cfg = load_cfg()
    sources = [s for s in cfg["sources"] if s.get("enabled", True)]
    topics = cfg.get("topics", [])
    since = datetime.date.fromisoformat(cfg.get("sinceDate", "2024-09-01"))
    max_pages = int(cfg.get("maxPages", 80))

    rows = load_history()
    status = load_status()
    merged = 0
    extra = load_local_history()
    if extra:
        have = {r["u"] for r in rows}
        seen_f = {}
        for e in extra:
            k, f = e.get("s"), (e.get("f") or "")
            if k and f > seen_f.get(k, ""):
                seen_f[k] = f
            if e["u"] not in have:
                rows.append(e)
                have.add(e["u"])
                merged += 1
        for k, f in seen_f.items():
            if f and f[:16] > (status.get(k, "") or "")[:16]:
                status[k] = f[:16]
    known = {r["u"] for r in rows}
    fresh_file = os.path.exists(NEWFILE)
    newmap = load_newmap()
    if not fresh_file:
        _c24 = now_cst().replace(tzinfo=None) - datetime.timedelta(hours=24)
        for _r in rows:
            try:
                if datetime.datetime.strptime(str(_r.get("f", ""))[:19], "%Y-%m-%d %H:%M:%S") >= _c24:
                    newmap[_r["u"]] = _r.get("f", "")
            except Exception:
                pass
    is_first = len(rows) == 0
    new_items, errors, notes = [], [], []

    if not rebuild:
        print("开始抓取 4 个来源（翻页到 %s）..." % since.isoformat())
        for s in sources:
            base = s["url"]
            got, failed, k = 0, False, 0
            while k < max_pages:
                pu = base if k == 0 else re.sub(r"index\.htm$", "index%d.htm" % k, base)
                if k > 0 and pu == base:
                    break
                try:
                    if s.get("intranet"):
                        html = fetch(pu, retry=0, timeout=8)
                    else:
                        html = fetch(pu)
                    items = parse_items(html, pu)
                    if not items:
                        if k == 0:
                            failed = True
                        break
                    for it in items:
                        if it["u"] in known:
                            continue
                        new_items.append({
                            "u": it["u"], "t": it["t"], "d": it["d"],
                            "s": s["key"], "sn": s["name"], "st": s["tag"],
                            "f": now_cst().strftime("%Y-%m-%d %H:%M:%S"), "x": "",
                        })
                    got += len(items)
                    recent = sum(1 for x in items if x["d"] >= since.isoformat())
                    if recent == 0:
                        break
                    time.sleep(0.15)
                except Exception as e:
                    if k == 0:
                        failed = True
                        if not s.get("intranet"):
                            errors.append("%s：%s" % (s["name"], e))
                    break
                k += 1
            if failed:
                print("  [失败] %s" % s["name"])
            else:
                print("  [OK] %s  %d 条（%d 页）" % (s["name"], got, k + 1))
                status[s["key"]] = now_cst().strftime("%Y-%m-%d %H:%M")

        # 只给最新 30 条新记录抓正文摘要
        for i, it in enumerate(new_items):
            if i >= 30:
                break
            it["x"] = get_excerpt(it["u"])
            time.sleep(0.25)

        save_status(status)
        run_new = 0 if is_first else len(new_items)
        if not is_first:
            stamp = now_cst().strftime("%Y-%m-%d %H:%M:%S")
            for it in new_items:
                newmap.setdefault(it["u"], stamp)
        rows.extend(new_items)
        save_history(rows)
        save_csv(rows)
    else:
        print("重建模式：不联网，只按历史库生成页面")
        run_new = 0

    today = now_cst().date().isoformat()
    for _s in sources:
        _last = status.get(_s["key"], "")
        if _last[:10] == today:
            continue
        if _s.get("intranet"):
            if _last:
                notes.append("「内网」这一栏是校园网内部地址，GitHub 的服务器在境外访问不到。"
                             "云端停在这里显示 %s 的数据，更新更快的通知请看电脑上的本地页面。"
                             % _last[:10])
            else:
                notes.append("「内网」这一栏是校园网内部地址，GitHub 的服务器在境外访问不到，"
                             "云端不会更新，更新更快的通知请看电脑上的本地页面。")
        elif _last:
            notes.append("%s 今天没抓到内容（上次成功 %s），历史记录不受影响，明天会自动重试。"
                         % (_s["name"], _last[:10]))

    all_urls = {r["u"] for r in rows}
    new_urls = {u for u in newmap.keys() if u in all_urls}
    save_newmap({u: newmap[u] for u in new_urls})
    rows.sort(key=lambda r: (r.get("d", ""), r.get("f", "")), reverse=True)
    render(rows, sources, topics, notes,
           now_cst().strftime("%Y-%m-%d %H:%M:%S"),
           new_urls, run_new)
    if merged:
        print("已并入本机推送数据 %d 条" % merged)
    print("已生成 %s（累计 %d 条，本次新增 %d 条，未读新标 %d 条）" % (OUT, len(rows), run_new, len(new_urls)))


if __name__ == "__main__":
    main()
