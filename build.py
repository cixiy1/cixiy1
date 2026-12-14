# 生成 GitHub 个人主页卡片：左侧盲文点阵头像 + 右侧 neofetch 清单，输出明暗两张 SVG
# 用法：python3 build.py            联网拉头像与 GitHub 数据，写 light_mode.svg / dark_mode.svg
#      python3 build.py --offline   断开网络，只用本地 avatar.png 与 stats.json 缓存
# 依赖：Pillow（把头像转成字符点阵）；其余全是标准库
import argparse
import base64
import datetime
import json
import os
import sys
import urllib.error
import urllib.request

# ---------- 改这里就够了 ----------
# 原则：GitHub 上能查到的（仓库、star、关注、语言占比）全部自动算，不写死；
#      只有 GitHub 不知道的（OS、真实语言、爱好）才写在下面
CONFIG = {
    "handle": "yuki@yukiho",
    "login": "cixiy1",
    "since": "2022-04-03",  # 想显示真实生日就换成生日
    "portrait": "braille",   # braille：盲文点阵；image：直接内嵌头像图
    "os": "macOS, Linux",    # 你自己删减，写进来的都会原样显示
    # 两行 IDE：第一行通用编辑器，第二行 JetBrains 系（IntelliJ 用 IDEA 缩写省宽度）
    "ide": ("VSCode, Android Studio", "IDEA, PyCharm, WebStorm, PhpStorm, CLion"),
    # 语言三行是「自己会不会」，手写为准；prog 留空才回退到 GitHub 字节占比前 3
    "prog": "Python, TypeScript, Dart, PHP, Java",
    # 仓库里有、但自己不会的语言（模板/主题带的字节），统计时直接过滤
    "lang_exclude": ["CSS", "Svelte"],
    # 标记/模板语言这行改成手写：仓库里有没有、用没用过，跟“会不会”是两回事
    "computer": "Astro",   # 只会这一个；写 "" 整行消失
    "real": "Chinese, English",
    "hobby_sw": "blog, image classification, miniapp",
    "hobby_hw": "robot sim, self-hosted server",
    "contact": [
        ("Blog", "yiyu14.top"),
        ("GitHub", "cixiy1"),
        ("Location", "Guangzhou, Guangdong"),
    ],
}
# 卡片几何：字号 16px 的等宽字体，单字符约 9.6px（Menlo）、最宽 10.3px（部分回退字体）
# 列宽按最宽那档留余量，宁可右侧空一点，也不能让值顶到画布边缘被切掉
CANVAS_W, CANVAS_H = 985, 530
TEXT_X = 390
TOTAL_CHARS = 59
PROG_KEY = "Languages.Code"   # 21 字符的 .Programming 装不下 5 个语言
CHAR_W = 9.63
CHAR_W_WORST = 9.7
AVATAR = {"x": 30, "y": 95, "size": 340, "r": 18}
TOP_Y, LINE_H = 30, 20
# 左栏点阵：用 textLength 锁宽 360px，行距 14px 等于盲文字形高度，点与点才能对齐
# 头像按整图算，所以点阵区必须是正方形：宽 360 → 行数 = 360/14 ≈ 26，竖向居中
ART = {
    "x": 12, "y": 83, "font": 12, "line": 14.0, "width": 360,
    "cols": 51, "rows": 26,
    "crop": None,                  # None = 用整张头像；填 (左, 上, 右, 下) 才会裁
    "gamma": 0.45,
}

THEMES = {
    "light_mode.svg": {
        "bg": "#f6f8fa",
        "fg": "#24292f",
        "key": "#953800",
        "value": "#0a3069",
        "cc": "#c2cfde",
        "rule": "#d0d7de",
    },
    "dark_mode.svg": {
        "bg": "#0d1117",
        "fg": "#e6edf3",
        "key": "#ffa657",
        "value": "#a5d6ff",
        "cc": "#484f58",
        "rule": "#30363d",
    },
}

STATS_CACHE = "stats.json"
AVATAR_FILE = "avatar.png"
API = "https://api.github.com"


# 转义 XML 特殊字符，避免 “&” 让整张 SVG 解析失败
def escape(text):
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


# 带 User-Agent 的请求，GitHub 拒绝没有 UA 的匿名调用
def fetch_bytes(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": "cixiy1-profile-card"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


# 每次构建都重新下载头像，换头像后下次 Actions 自动跟上；失败就沿用仓库里那份
def fetch_avatar(login):
    try:
        data = fetch_bytes(f"https://github.com/{login}.png?size=460")
        if len(data) > 2000:
            with open(AVATAR_FILE, "wb") as f:
                f.write(data)
            return True
    except (urllib.error.URLError, TimeoutError) as err:
        print(f"头像下载失败，用仓库里的缓存：{err}", file=sys.stderr)
    return os.path.exists(AVATAR_FILE)


# 汇总仓库数、star 数、关注数；语言按 /languages 的字节占比算，不按仓库个数
def fetch_stats(login):
    user = json.loads(fetch_bytes(f"{API}/users/{login}"))
    repos, page = [], 1
    while True:
        chunk = json.loads(fetch_bytes(f"{API}/users/{login}/repos?per_page=100&page={page}"))
        if not chunk:
            break
        repos.extend(chunk)
        page += 1
    own = [r for r in repos if not r["fork"]]
    lang_bytes = {}
    for r in own:
        try:
            for name, count in json.loads(fetch_bytes(r["languages_url"])).items():
                lang_bytes[name] = lang_bytes.get(name, 0) + count
        except (urllib.error.URLError, TimeoutError, ValueError):
            # 单个仓库挂了就跳过，占位不准总比整张卡空掉好
            print(f"跳过 {r['name']} 的语言统计", file=sys.stderr)
    ranked = [name for name, _ in sorted(lang_bytes.items(), key=lambda kv: -kv[1])]
    return {
        "login": user["login"],
        "repos": user["public_repos"],
        "stars": sum(r["stargazers_count"] for r in own),
        "followers": user["followers"],
        "following": user["following"],
        "lang_bytes": lang_bytes,
        "top_langs": ranked[:2],
        "updated": datetime.date.today().isoformat(),
    }


# 缓存兜底：断网或 API 限流时卡片不至于变空白
def load_stats(login, offline):
    if not offline:
        try:
            stats = fetch_stats(login)
            with open(STATS_CACHE, "w", encoding="utf-8") as f:
                json.dump(stats, f, ensure_ascii=False, indent=2)
            return stats
        except (urllib.error.URLError, TimeoutError, KeyError, ValueError) as err:
            print(f"数据拉取失败，改用缓存：{err}", file=sys.stderr)
    if os.path.exists(STATS_CACHE):
        with open(STATS_CACHE, encoding="utf-8") as f:
            return json.load(f)
    raise SystemExit("没有网络也没有 stats.json，先联网跑一次")


# 从 since 起算的时长，格式对齐 neofetch 的 “X years, Y months, Z days”
def uptime(since):
    start = datetime.date.fromisoformat(since)
    today = datetime.date.today()
    months = (today.year - start.year) * 12 + today.month - start.month
    days = today.day - start.day
    if days < 0:
        months -= 1
        prev_month = today.month - 1 or 12
        prev_year = today.year if today.month > 1 else today.year - 1
        days += (datetime.date(prev_year, prev_month, 1) - datetime.timedelta(days=1)).day
    years, months = divmod(months, 12)
    return f"{years} years, {months} months, {days} days"


# 标记/模板语言单独归一类，免得 Astro、Vue 混进 “Programming”
MARKUP = {"HTML", "CSS", "SCSS", "Sass", "Less", "Vue", "Svelte", "Astro"}


# 编程语言：以 CONFIG["prog"] 手写为准；留空则用字节占比前 3，放不下就从尾部裁
def prog_list(stats):
    manual = CONFIG.get("prog") or ""
    langs = [x.strip() for x in manual.split(",") if x.strip()] or ranked_langs(stats)[:3]
    while langs and 4 + len(PROG_KEY) + len(", ".join(langs)) > TOTAL_CHARS:
        langs.pop()
    return langs


# 编程语言按字节占比排序；缓存里没有 lang_bytes 就返回空，行会显示 “-”
def ranked_langs(stats):
    data = stats.get("lang_bytes") or {}
    skip = set(CONFIG.get("lang_exclude") or [])
    order = [n for n, _ in sorted(data.items(), key=lambda kv: -kv[1]) if n not in skip]
    return [n for n in order if n not in MARKUP]


# 键值行：键后面用点号补齐到固定总宽，同一渲染器里所有值自然右对齐
def kv_row(key, value, width=TOTAL_CHARS):
    dots = width - 4 - len(key) - len(value)
    if dots < 2:
        raise ValueError(f"这一行太长，挪不动：{key} / {value}")
    return (
        f'<tspan class="cc">. </tspan><tspan class="key">{escape(key)}</tspan>'
        f'<tspan class="cc">:{"." * dots}</tspan>'
        f'<tspan class="value"> {escape(value)}</tspan>'
    )


# 一行塞两个指标：左右各占一半宽度，两个数分别靠各自的右边界
def kv_pair(key_a, val_a, key_b, val_b):
    # 两半必须加起来正好等于 TOTAL_CHARS，否则这一行会比别的短一截、右边缘不齐
    half = TOTAL_CHARS // 2
    return kv_row(key_a, val_a, half) + kv_row(key_b, val_b, TOTAL_CHARS - half)


# 小节标题：横线用 line 画，不吃破折号宽度；标题文本单独一段
def section_row(title):
    return f'<tspan class="key">{escape(title)}</tspan>'


# 标题右侧的分隔线，起点按标题字符数估，避免压到文字
def section_line(title, y, theme):
    start = TEXT_X + (len(title) + 2) * CHAR_W
    return (
        f'<line x1="{start:.0f}" y1="{y - 5}" x2="{CANVAS_W - 15}" y2="{y - 5}" '
        f'stroke="{theme["rule"]}" stroke-width="1.5"/>'
    )


# 头像方块：base64 内嵌，SVG 作为 <img> 加载时外部链接会被拦，内嵌才能显示
def image_block(theme):
    with open(AVATAR_FILE, "rb") as f:
        data = base64.b64encode(f.read()).decode()
    x, y, size, r = AVATAR["x"], AVATAR["y"], AVATAR["size"], AVATAR["r"]
    return f"""<defs><clipPath id="av"><rect x="{x}" y="{y}" width="{size}" height="{size}" rx="{r}"/></clipPath></defs>
<image x="{x}" y="{y}" width="{size}" height="{size}" preserveAspectRatio="xMidYMid slice" clip-path="url(#av)" href="data:image/png;base64,{data}"/>
<rect x="{x}" y="{y}" width="{size}" height="{size}" rx="{r}" fill="none" stroke="{theme["rule"]}" stroke-width="1.5"/>"""


# 分位拉伸：先把最暗 3% 和最亮 3% 压掉，再把剩下的铺满 0-255
def stretch(im, lo_pct=1, hi_pct=99):
    hist = im.histogram()
    total, acc, lo, hi = sum(hist), 0, 0, 255
    for value, count in enumerate(hist):
        acc += count
        if lo == 0 and acc >= total * lo_pct / 100:
            lo = value
        if acc >= total * hi_pct / 100:
            hi = value
            break
    span = max(hi - lo, 1)
    return im.point(lambda v: max(0, min(255, int((v - lo) * 255 / span))))


# Floyd–Steinberg：把量化误差推给右边的格子，暗部才不会死成一片
def dither(gray, width, height):
    buf = [[float(gray[y * width + x]) for x in range(width)] for y in range(height)]
    dark = [[False] * width for _ in range(height)]
    for y in range(height):
        row, below = buf[y], buf[y + 1] if y + 1 < height else None
        for x in range(width):
            old = row[x]
            new = 255.0 if old > 127.5 else 0.0
            dark[y][x] = new == 0.0
            err = old - new
            if x + 1 < width:
                row[x + 1] += err * 7 / 16
            if below is not None:
                if x > 0:
                    below[x - 1] += err * 3 / 16
                below[x] += err * 5 / 16
                if x + 1 < width:
                    below[x + 1] += err * 1 / 16
    return dark


# 盲文点位：一个字符装 2×4 个采样点，等效分辨率是字符数的四倍
BRAILLE_BITS = ((0, 0, 0x01), (0, 1, 0x02), (0, 2, 0x04),
                (1, 0, 0x08), (1, 1, 0x10), (1, 2, 0x20),
                (0, 3, 0x40), (1, 3, 0x80))


# 头像 → 盲文点阵。纯 ASCII 字符画在这个尺寸分不出五官，点阵才有足够采样
def portrait_block(theme):
    from PIL import Image, ImageFilter

    art = ART
    im = Image.open(AVATAR_FILE).convert("L")
    if art["crop"]:
        im = im.crop(art["crop"])
    im = stretch(im)
    im = im.filter(ImageFilter.UnsharpMask(5, 160, 2))
    im = im.point(lambda v: int(255 * (v / 255) ** art["gamma"]))
    sw, sh = art["cols"] * 2, art["rows"] * 4
    im = im.resize((sw, sh), Image.LANCZOS)
    dark = dither(im.tobytes(), sw, sh)

    lines = []
    for r in range(art["rows"]):
        row = []
        for c in range(art["cols"]):
            code = 0
            for dx, dy, bit in BRAILLE_BITS:
                if dark[r * 4 + dy][c * 2 + dx]:
                    code |= bit
            row.append(chr(0x2800 + code))
        lines.append("".join(row))

    # 盲文字形在 Menlo 里没有，会落到回退字体（Chrome 实测步进 8.203px）
    # 各系统回退不同，用 textLength 把整行锁成固定宽度，跨渲染器都不错位
    return "\n".join(
        f'<text x="{art["x"]}" y="{art["y"] + (i + 1) * art["line"]:.1f}" '
        f'font-size="{art["font"]}" textLength="{art["width"]}" '
        f'lengthAdjust="spacingAndGlyphs" style="white-space:pre">{line}</text>'
        for i, line in enumerate(lines)
    )



# 拼出整张 SVG：画布、样式、左侧图、右侧清单
def render(theme, stats):
    art = portrait_block(theme) if CONFIG["portrait"] == "braille" else image_block(theme)

    # 配置留空的行整行不出现（写 "" 就消失，不用改代码）
    rows = [
        kv_row("OS", CONFIG["os"]),
        kv_row("Uptime", uptime(CONFIG["since"])),
        kv_row("IDE", CONFIG["ide"][0]),
        kv_row("IDE.JetBrains", CONFIG["ide"][1]),
        "",
    ]
    for key, value in (
        (PROG_KEY, ", ".join(prog_list(stats))),
        ("Languages.Markup", CONFIG.get("computer", "")),
        ("Languages.Real", CONFIG.get("real", "")),
    ):
        if value:
            rows.append(kv_row(key, value))
    rows.append("")
    for key, value in (
        ("Hobbies.Software", CONFIG.get("hobby_sw", "")),
        ("Hobbies.Hardware", CONFIG.get("hobby_hw", "")),
    ):
        if value:
            rows.append(kv_row(key, value))
    rows += [
        "",
        ("sec", "- Contact"),
        *[kv_row(key, value) for key, value in CONFIG["contact"]],
        "",
        ("sec", "- GitHub Stats"),
        kv_pair("Repos", str(stats["repos"]), "Stars", str(stats["stars"])),
        kv_pair("Followers", str(stats["followers"]), "Following", str(stats["following"])),
        kv_row("Top lang", ", ".join(stats["top_langs"]) or "-"),
        f'<tspan class="cc">. updated {stats["updated"]} by GitHub Actions</tspan>',
    ]

    header_y = TOP_Y
    rule_from = TEXT_X + len(CONFIG["handle"]) * CHAR_W + 8
    blocks = [
        f'<text x="{TEXT_X}" y="{header_y}">'
        f'<tspan class="head">{escape(CONFIG["handle"])}</tspan></text>',
        f'<line x1="{rule_from:.0f}" y1="{header_y - 5}" x2="{CANVAS_W - 15}" '
        f'y2="{header_y - 5}" stroke="{theme["rule"]}" stroke-width="1.5"/>',
    ]
    for i, row in enumerate(rows):
        if not row:
            continue
        y = header_y + (i + 1) * LINE_H
        if isinstance(row, tuple):
            blocks.append(f'<text x="{TEXT_X}" y="{y}">{section_row(row[1])}</text>')
            blocks.append(section_line(row[1], y, theme))
        else:
            blocks.append(f'<text x="{TEXT_X}" y="{y}">{row}</text>')

    return f"""<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, 'Courier New', monospace" width="{CANVAS_W}px" height="{CANVAS_H}px" font-size="16px">
<style>
.key {{fill: {theme["key"]};}}
.value {{fill: {theme["value"]};}}
.head {{fill: {theme["fg"]};}}
.cc {{fill: {theme["cc"]};}}
text, tspan {{white-space: pre;}}
</style>
<rect width="{CANVAS_W}px" height="{CANVAS_H}px" fill="{theme["bg"]}" rx="15"/>
<g fill="{theme["fg"]}">
{art}
{chr(10).join(blocks)}
</g>
</svg>
"""


# 两张主题各写一份：light_mode.svg 给浅色，dark_mode.svg 给深色
def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--offline", action="store_true", help="不联网，只用本地缓存")
    args = parser.parse_args()

    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    right = TEXT_X + TOTAL_CHARS * CHAR_W_WORST
    if right > CANVAS_W - 15:
        raise SystemExit(
            f"列宽 {TOTAL_CHARS} 字符在最坏字体下要到 {right:.0f}px，超出画布 {CANVAS_W}px"
        )
    print(f"值列右边界最坏 {right:.0f}px / 画布 {CANVAS_W}px")
    if not args.offline:
        fetch_avatar(CONFIG["login"])
    if not os.path.exists(AVATAR_FILE):
        raise SystemExit("没有 avatar.png，先联网跑一次")
    stats = load_stats(CONFIG["login"], args.offline)

    for name, theme in THEMES.items():
        svg = render(theme, stats)
        with open(name, "w", encoding="utf-8") as f:
            f.write(svg)
        print(f"{name}  {len(svg)} bytes")
    print(
        f'repos={stats["repos"]} stars={stats["stars"]} '
        f'followers={stats["followers"]} langs={",".join(stats["top_langs"])}'
    )


if __name__ == "__main__":
    main()
