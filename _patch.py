# -*- coding: utf-8 -*-
"""一次性补丁：修 CSS 圆点、内网来源友好提示、来源状态、合并本机推送数据"""
import io, sys, json

P = r"D:\bipt.moniter.html\cloud\scraper.py"
s = io.open(P, encoding="utf-8").read()
orig = s

def rep(old, new, cnt=1):
    global s
    n = s.count(old)
    if n != cnt:
        raise SystemExit("anchor miss (%d!=%d): %r" % (n, cnt, old[:60]))
    s = s.replace(old, new)

# 1) CSS 圆点 + note 样式
rep('.ago::before{content:"\\00b7";margin-right:5px}',
    '.ago::before{content:"\\u00b7 ";margin-right:2px}\n'
    '.note{background:#f4f7fb;border:1px solid #e2eaf4;color:#5b7089;border-radius:10px;'
    'padding:9px 12px;font-size:11.5px;margin-bottom:10px;line-height:1.65}')

# 2) fetch 支持自定义超时
rep("def fetch(url, retry=2):", "def fetch(url, retry=2, timeout=30):")
rep("with urllib.request.urlopen(req, timeout=30, context=CTX) as r:",
    "with urllib.request.urlopen(req, timeout=timeout, context=CTX) as r:")

# 3) 状态文件 + 本机推送数据装载
rep("def match_topics(title, topics):",
    'STATUS = os.path.join(DATA_DIR, "source_status.json")\n'
    'LOCAL_HIST = os.path.join(DATA_DIR, "local_history.jsonl")\n\n\n'
    'def load_status():\n'
    '    if os.path.exists(STATUS):\n'
    '        try:\n'
    '            with open(STATUS, "r", encoding="utf-8") as f:\n'
    '                return json.load(f)\n'
    '        except Exception:\n'
    '            return {}\n'
    '    return {}\n\n\n'
    'def save_status(st):\n'
    '    os.makedirs(DATA_DIR, exist_ok=True)\n'
    '    with open(STATUS, "w", encoding="utf-8", newline="") as f:\n'
    '        json.dump(st, f, ensure_ascii=False, indent=2)\n\n\n'
    'def load_local_history():\n'
    '    """由校园网内的电脑推送过来的补充数据（云端只读合并，不回写）"""\n'
    '    if not os.path.exists(LOCAL_HIST):\n'
    '        return []\n'
    '    out = []\n'
    '    with open(LOCAL_HIST, "r", encoding="utf-8") as f:\n'
    '        for line in f:\n'
    '            line = line.strip()\n'
    '            if not line:\n'
    '                continue\n'
    '            try:\n'
    '                o = json.loads(line)\n'
    '                if o.get("u"):\n'
    '                    out.append(o)\n'
    '            except Exception:\n'
    '                pass\n'
    '    return out\n\n\n'
    'def match_topics(title, topics):')

# 4) render 参数改名：errors -> notes
rep('def render(rows, sources, topics, errors, update_time, new_urls, label=""):',
    'def render(rows, sources, topics, notes, update_time, new_urls, label=""):')
rep('''    if errors:
        a('<div class="err">本次部分来源抓取失败（历史记录不受影响）：%s</div>' % esc("；".join(errors)))''',
    '''    for _n in notes:
        a('<div class="note">%s</div>' % esc(_n))''')

# 5) main：先读状态，再合并本机数据
rep('''    rows = load_history()
    known = {r["u"] for r in rows}
    is_first = len(rows) == 0
    new_items, errors = [], []''',
    '''    rows = load_history()
    status = load_status()
    merged = 0
    extra = load_local_history()
    if extra:
        have = {r["u"] for r in rows}
        for e in extra:
            if e["u"] not in have:
                rows.append(e)
                have.add(e["u"])
                merged += 1
    known = {r["u"] for r in rows}
    is_first = len(rows) == 0
    new_items, errors, notes = [], [], []''')

# 6) 内网来源：短超时、不抛技术错误
rep('''                try:
                    html = fetch(pu)''',
    '''                try:
                    if s.get("intranet"):
                        html = fetch(pu, retry=0, timeout=8)
                    else:
                        html = fetch(pu)''')
rep('''                    if k == 0:
                        failed = True
                        errors.append("%s：%s" % (s["name"], e))
                    break''',
    '''                    if k == 0:
                        failed = True
                        if not s.get("intranet"):
                            errors.append("%s：%s" % (s["name"], e))
                    break''')
rep('''                print("  [OK] %s  %d 条（%d 页）" % (s["name"], got, k + 1))''',
    '''                print("  [OK] %s  %d 条（%d 页）" % (s["name"], got, k + 1))
                status[s["key"]] = now_cst().strftime("%Y-%m-%d %H:%M")''')

# 7) 存状态
rep("        fresh_cut = now_cst().date() - datetime.timedelta(days=7)",
    "        save_status(status)\n"
    "        fresh_cut = now_cst().date() - datetime.timedelta(days=7)")

# 8) 生成友好提示 + 传入 notes
rep('''    rows.sort(key=lambda r: (r.get("d", ""), r.get("f", "")), reverse=True)
    render(rows, sources, topics, errors,''',
    '''    today = now_cst().date().isoformat()
    for _s in sources:
        _last = status.get(_s["key"], "")
        if _last[:10] == today:
            continue
        if _s.get("intranet"):
            if _last:
                notes.append("%s 是校园网内网，GitHub 的服务器在境外访问不到。"
                             "这个板块在云端停在 %s 的数据，新通知请看电脑上的本地页面。"
                             % (_s["name"], _last[:10]))
            else:
                notes.append("%s 是校园网内网，GitHub 的服务器在境外访问不到，"
                             "这个板块在云端不会更新，新通知请看电脑上的本地页面。" % _s["name"])
        elif _last:
            notes.append("%s 今天没抓到内容（上次成功 %s），历史记录不受影响，明天会自动重试。"
                         % (_s["name"], _last[:10]))

    rows.sort(key=lambda r: (r.get("d", ""), r.get("f", "")), reverse=True)
    render(rows, sources, topics, notes,''')

rep('''    print("已生成 %s（累计 %d 条，本次新增 %d 条）" % (OUT, len(rows), len(new_urls)))''',
    '''    if merged:
        print("已并入本机推送数据 %d 条" % merged)
    print("已生成 %s（累计 %d 条，本次新增 %d 条）" % (OUT, len(rows), len(new_urls)))''')

io.open(P, "w", encoding="utf-8", newline="").write(s)
print("ok, changed", len(s) - len(orig), "chars")

# 9) config.json 标记信息门户为内网来源
CP = r"D:\bipt.moniter.html\cloud\config.json"
c = io.open(CP, encoding="utf-8").read()
if '"intranet": true' not in c:
    c = c.replace('"key": "info"', '"key": "info", "intranet": true', 1)
    io.open(CP, "w", encoding="utf-8", newline="").write(c)
print("config intranet flag:", '"intranet": true' in io.open(CP, encoding="utf-8").read())
