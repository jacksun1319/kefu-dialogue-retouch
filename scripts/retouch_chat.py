#!/usr/bin/env python3
"""抖音电商飞鸽客服工作台截图修图（保留底部输入栏）。

能力：
  1. --mark-read          把聊天区内客服消息下方的“未读”改成“已读”
  2. --remove-back        去掉聊天区右下角的“回到最后”按钮
  3. --append-agent 文本  在现有对话末尾追加一条客服消息（右侧蓝色气泡，下方带已读/未读状态；
                          对话末尾不是客服消息时，气泡上方复制原图中的客服昵称和头像）
  4. --append-buyer 文本  再追加一条买家消息（左侧头像 + 白色气泡）
                          追加时聊天内容整体上移，输入栏保持不动
  5. --textbox 数字        在底部输入框区域画一个白底细边框文字框，内容为“QIC编码：”+数字
  6. --replace-agent 文本 把对话末尾那条已有的客服文字气泡换成这段自定义话术
  7. --resize-width / --jpeg-quality  按需缩小并导出 JPG（默认保持原尺寸 PNG）
  8. --inspect            预检模式：只分析原图（身份行/未读/回到最后/气泡测量），输出报告，不改图、不写文件

依赖：Pillow、numpy
用法：
  python retouch_chat.py 原图.png --inspect                                  # 先预检，决定要问用户什么
  python retouch_chat.py 原图.png --out 输出.png --mark-read --append-agent "亲，给您补发哦" --append-buyer "好的"
"""
import argparse
import glob
import json
import os
import sys
import time

import numpy as np
from PIL import Image, ImageDraw, ImageFont

# 版本兜底值；真实版本以技能根目录 VERSION 文件为单一来源（发布时只改那个文件）
VERSION = "1.0.0"
# 更新检查源：依次尝试，第一个成功即用——raw.githubusercontent 即时但国内常不可达，
# jsdelivr 国内直连可达但有数小时缓存。可用环境变量 KEFU_UPDATE_URL 覆盖为单一地址。
UPDATE_CHECK_URLS = [
    "https://raw.githubusercontent.com/jacksun1319/kefu-dialogue-retouch/main/VERSION",
    "https://cdn.jsdelivr.net/gh/jacksun1319/kefu-dialogue-retouch@main/VERSION",
]

FONT_CANDIDATES = [
    "/Users/sun/Library/Fonts/SourceHanSansSC-Regular.otf",
    "/Users/sun/Library/Fonts/SourceHanSansSC-Normal.otf",
    "/Users/sun/Library/Fonts/msyh.ttc",
    "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/AssetsV2/com_apple_MobileAsset_Font8/*/AssetData/PingFang.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/opentype/source-han-sans/SourceHanSansSC-Regular.otf",
    "C:/Windows/Fonts/msyh.ttc",
]
# 以 1490px 宽截图为基准测得的界面参数（像素）
REF = dict(
    header_bottom=62, avatar_d=40, avatar_x=16, avatar_cx=37, avatar_cy=28,
    font_chat=14, line_h=20, font_small=12,
    # 买家白色气泡
    pad_x=14, pad_y=6, radius=6, buyer_gap=12,
    # 客服蓝色气泡
    agent_pad_x=10, agent_pad_top=1, agent_pad_bottom=6, agent_radius=6,
    agent_bubble_rgb=(0xE1, 0xEF, 0xFF), status_gap=14, status_lift=8, gray_rgb=(0x8E, 0x90, 0x94),
    identity_lift=20,  # nickname/avatar row top to bubble top
    # 输入框区域内的文字框（白底细边框，内容 = 说明文字 + 用户给的数字；粗体大字，在输入区内居中）
    textbox_font=44, textbox_pad_x=24, textbox_pad_y=10, textbox_radius=8, textbox_border=(0xC9, 0xCC, 0xD4),
    textbox_top_gap=48,  # region below the toolbar icons row where the box is centred
    msg_gap=22, bottom_pad=25, right_margin=59, max_bubble_w=630,
    text_rgb=(0x25, 0x29, 0x31), gray_lum=145,
)


def local_version():
    """技能根目录 VERSION 文件是版本单一来源；文件缺失时退回脚本内兜底值。"""
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir, "VERSION")
    try:
        with open(p, encoding="utf-8") as f:
            v = f.read().strip().splitlines()[0].strip()
        if v:
            return v
    except (OSError, IndexError):
        pass
    return VERSION


def newer_than(a, b):
    """版本 a 是否比 b 新：按 . 分段数字比较，解析失败退回字符串比较。"""
    try:
        return tuple(int(x) for x in a.split(".")) > tuple(int(x) for x in b.split("."))
    except ValueError:
        return a > b


def check_update(force=False):
    """对比本地与更新源的版本。24 小时内只查一次（缓存），离线或未配置时静默跳过。"""
    out = dict(version=local_version(), update_available=False)
    urls = [u for u in [os.environ.get("KEFU_UPDATE_URL")] + UPDATE_CHECK_URLS if u]
    if not urls:
        out["note"] = "未配置更新源，跳过检查"
        return out
    cache = os.path.join(os.path.expanduser("~/.cache/kefu-dialogue-retouch"), "update.json")
    if not force and os.path.isfile(cache) and time.time() - os.path.getmtime(cache) < 86400:
        try:
            with open(cache, encoding="utf-8") as f:
                cached = json.load(f)
            out["latest_version"] = cached.get("latest")
            out["update_available"] = bool(cached.get("newer"))
            return out
        except (OSError, ValueError):
            pass
    latest = None
    for url in urls:
        try:
            import urllib.request
            with urllib.request.urlopen(url, timeout=2) as r:
                latest = r.read().decode("utf-8", "ignore").strip().splitlines()[0].strip()
            break
        except Exception:
            continue
    if latest is None:
        out["note"] = "检查更新失败（离线或源不可达）"
        return out
    out["latest_version"] = latest
    out["update_available"] = bool(newer_than(latest, out["version"]))
    try:
        os.makedirs(os.path.dirname(cache), exist_ok=True)
        with open(cache, "w", encoding="utf-8") as f:
            json.dump({"latest": latest, "newer": out["update_available"]}, f)
    except OSError:
        pass
    return out


def find_font():
    for pat in FONT_CANDIDATES:
        hits = sorted(glob.glob(pat))
        if hits:
            return hits[0]
    sys.exit("找不到可用的中文字体，请用 --font 指定字体文件（如思源黑体、微软雅黑、Noto Sans CJK）。")


def find_bold_font(font_path):
    """Bold face next to the regular font if available, else None (regular + stroke is used)."""
    d = os.path.dirname(font_path)
    base = os.path.basename(font_path)
    for key in ("Bold", "Heavy", "Medium", "Semibold", "SemiBold"):
        for cand in sorted(glob.glob(os.path.join(d, "*" + key + "*.otf")) + glob.glob(os.path.join(d, "*" + key + "*.ttf")) + glob.glob(os.path.join(d, "*" + key + "*.ttc"))):
            if base.split("-")[0].lower() in cand.lower() or base.split(".")[0].lower() in cand.lower():
                return cand
    for cand in sorted(glob.glob(os.path.join(d, "*Bold*"))):
        return cand
    return None


def lum(a):
    return a[..., :3].mean(axis=2)


def integral(img):
    return np.pad(img, ((1, 0), (1, 0))).cumsum(0).cumsum(1)


def box_sum(img, h, w):
    ii = integral(img)
    return ii[h:, w:] - ii[:-h, w:] - ii[h:, :-w] + ii[:-h, :-w]


def ncc(ink, tmpl):
    """Normalized cross-correlation of a template over an ink map. Returns map aligned to top-left placements."""
    H, W = ink.shape
    h, w = tmpl.shape
    if H < h or W < w:
        return None
    t = tmpl - tmpl.mean()
    tn = float(np.sqrt((t * t).sum()))
    if tn < 1e-6:
        return None
    tp = np.zeros_like(ink)
    tp[:h, :w] = t
    corr = np.fft.irfft2(np.fft.rfft2(ink) * np.conj(np.fft.rfft2(tp)), s=ink.shape)[: H - h + 1, : W - w + 1]
    s1 = box_sum(ink, h, w)
    s2 = box_sum(ink * ink, h, w)
    var = s2 - s1 * s1 / (h * w)
    var = np.where(var < 1e-6, np.inf, var)
    return corr / (np.sqrt(var) * tn)


def render_text(text, font):
    """Render text to a float ink array (0..1) cropped to its ink bounding box."""
    l, t, r, b = font.getbbox(text)
    img = Image.new("L", (r - l + 6, b - t + 6), 0)
    ImageDraw.Draw(img).text((3 - l, 3 - t), text, font=font, fill=255)
    arr = np.asarray(img).astype(float) / 255.0
    ys, xs = np.where(arr > 0.05)
    if len(ys) == 0:
        return arr[3:4, 3:4]
    return arr[ys.min(): ys.max() + 1, xs.min(): xs.max() + 1]


def peaks(score, thr, min_dist, limit=60):
    m = score.copy()
    out = []
    while len(out) < limit:
        idx = int(np.argmax(m))
        y, x = divmod(idx, m.shape[1])
        sc = float(m[y, x])
        if sc < thr:
            break
        out.append((int(x), int(y), sc))
        m[max(0, y - min_dist): y + min_dist, max(0, x - min_dist): x + min_dist] = -1
    return out


def ink_map(a, bg_l, text_l):
    return np.clip((bg_l - lum(a)) / max(1.0, bg_l - text_l), 0, 1)


def detect_layout(a):
    H, W, _ = a.shape
    L = lum(a)
    # 1) 聊天区 / 右侧面板分界：右侧面板大部分行是纯白
    rows = slice(int(H * 0.05), int(H * 0.95))
    white = (L[rows, :] >= 253).mean(axis=0)
    cand = np.where(white > 0.6)[0]
    cand = cand[cand >= 0.4 * W]
    panel_left = int(cand.min()) if len(cand) else W
    # 2) 聊天区背景色 = 聊天区出现最多的颜色（避免取样点落在订单卡上）
    colpix = a[rows, : max(1, panel_left - 1), :3].reshape(-1, 3)
    vals, counts = np.unique(colpix, axis=0, return_counts=True)
    bg = vals[int(np.argmax(counts))].astype(float)
    bg_l = float(L[rows, : max(1, panel_left - 1)].mean())
    # 3) 输入栏上边线：横跨聊天区的浅灰细线
    for y in range(int(H * 0.45), H):
        seg = a[y, : max(1, panel_left - 1), :3]
        if (np.abs(seg - np.array([0xE4, 0xE5, 0xE9])).max(axis=1) <= 8).mean() > 0.7:
            return dict(bg=bg, bg_lum=bg_l, panel_left=panel_left, toolbar_y=y, H=H, W=W)
    sys.exit("未能定位底部输入栏上边线，请确认截图包含完整的输入栏。")


def blue_bands(a, panel_left, y_max):
    """聊天区内的客服蓝色气泡带 [(y0, y1, x0, x1), ...]。

    必须过滤两类假阳性：输入栏里蓝色“发送”按钮的抗锯齿像素、客服头像淡蓝圆边的单行杂点。
    它们曾把 max_bubble_w 测成 16px，导致新消息被排成一字一行。"""
    blue = (np.abs(a[..., 0] - 0xE1) < 4) & (np.abs(a[..., 1] - 0xEF) < 4) & (np.abs(a[..., 2] - 0xFF) < 6)
    blue[:, panel_left:] = False
    blue[y_max:, :] = False
    rows = np.where(blue.any(axis=1))[0]
    if len(rows) == 0:
        return []
    bands = []
    r = prev = int(rows[0])
    for y in rows[1:]:
        y = int(y)
        if y - prev > 3:
            bands.append((r, prev))
            r = y
        prev = y
    bands.append((r, prev))
    out = []
    for y0, y1 in bands:
        if y1 - y0 + 1 < 12:  # 单行杂点
            continue
        xs = np.where(blue[y0:y1 + 1].any(axis=0))[0]
        if len(xs) == 0 or int(xs.max() - xs.min() + 1) < 40:  # 头像圆边
            continue
        out.append((int(y0), int(y1), int(xs.min()), int(xs.max())))
    return out


def sane_bubble_geom(m, panel_left):
    """测量结果不合理时返回 None：宁可退回默认值，也不能把气泡画到聊天区外。"""
    if not m:
        return None
    rm, mw = float(m.get("right_margin", 0)), float(m.get("max_bubble_w", 0))
    if not (8 <= rm <= panel_left * 0.45):
        return None
    if not (100 <= mw <= panel_left - rm - 8):
        return None
    return m


def measure_agent_bubble(a, panel_left, bg_l, y_max):
    """从原图末尾的客服蓝色气泡量取内边距、状态文字位置和气泡最大宽度（不同飞鸽版本数值不同）。

    从最后一条往前找第一条能通过 sane_bubble_geom 的：末尾可能是“好的”这类窄气泡
    （宽 <100px 会被 sane 拒绝），只看最后一条会退回默认右边距，追加气泡与原图错位
    30px（真实事故）；往前借一条宽气泡取参数，右边缘仍对齐最近的气泡。"""
    bands = blue_bands(a, panel_left, y_max)
    for by0, by1, bx0, bx1 in reversed(bands):
        m = _measure_agent_band(a, panel_left, bg_l, by0, by1, bx0, bx1)
        if m and sane_bubble_geom(m, panel_left):
            return m
    return None


def _measure_agent_band(a, panel_left, bg_l, by0, by1, bx0, bx1):
    ink = np.abs(lum(a) - bg_l) > 60
    ink[: by0 + 2] = False
    ink[by1 - 1:] = False
    ink[:, : bx0 + 2] = False
    ink[:, bx1 - 1:] = False
    rws = np.where(ink.any(axis=1))[0]
    if len(rws) == 0:
        return None
    lines = []
    r = prev = int(rws[0])
    for y in rws[1:]:
        y = int(y)
        if y - prev > 4:
            lines.append((r, prev))
            r = y
        prev = y
    lines.append((r, prev))
    box_top = lines[0][0] - 8  # 14px 字：行盒上沿到墨迹上沿约 8px
    box_bot = box_top + len(lines) * 20
    cs = np.where(ink[lines[0][0]: lines[0][1] + 1].any(axis=0))[0]
    out = dict(bubble_box=[int(bx0), int(by0), int(bx1), int(by1)],
               agent_pad_x=max(4, int(cs.min()) - bx0), agent_pad_top=max(2, box_top - by0),
               agent_pad_bottom=max(4, (by1 + 1) - box_bot), max_bubble_w=int(bx1 - bx0 + 1),
               right_margin=max(8, panel_left - (bx1 + 1)))
    # 状态文字“未读/已读”在气泡左下角
    y0r, x0r = max(0, by1 - 32), max(0, bx0 - 50)
    reg = a[y0r: by1 + 6, x0r: bx0 - 2, :3]
    g = (np.abs(reg[..., 0] - 137) < 32) & (np.abs(reg[..., 1] - 139) < 32) & (np.abs(reg[..., 2] - 143) < 32)
    ys, xs2 = np.where(g)
    if len(ys):
        out["status_gap"] = max(2, int(bx0 - (x0r + xs2.max())))
        out["status_lift"] = max(4, int((by1 + 1) - (y0r + ys.min() - 3)))
    return out


def measure_card(a, panel_left):
    """客服只发了商品卡片、没有文字气泡时，用卡片的左右边缘推算右边距和可用宽度。"""
    white = a[..., :3].min(axis=2) >= 252
    white[:, panel_left:] = False
    white[: int(a.shape[0] * 0.05)] = False
    white[int(a.shape[0] * 0.95):] = False
    # 只保留“整列几乎都是白”的列，避免把头像里的白色小鸟图标算进来
    colsum = white.sum(axis=0)
    keep = colsum >= max(30, 0.5 * colsum.max())
    xs = np.where(keep)[0]
    if len(xs) == 0:
        return None
    return dict(card_left=int(xs.min()), card_right=int(xs.max()))


def detect_scale(ink, font_path):
    """Estimate UI scale from the size of a gray 未读/已读 label (23x11 px at scale 1)."""
    best = None
    for s in (0.6, 0.7, 0.8, 0.9, 1.0, 1.1, 1.25, 1.5, 2.0):
        f = ImageFont.truetype(font_path, max(8, round(REF["font_small"] * s)))
        for label in ("未读", "已读"):
            t = render_text(label, f)
            nm = ncc(ink, t)
            if nm is None:
                continue
            idx = int(np.argmax(nm))
            y, x = divmod(idx, nm.shape[1])
            sc = float(nm[y, x])
            if best is None or sc > best[0]:
                best = (sc, x, y, t.shape)
    sc, x, y, (th, tw) = best
    win = ink[max(0, y - 6): y + th + 6, max(0, x - 6): x + tw + 6]
    ys, xs = np.where(win > 0.25)
    if len(ys) == 0:
        return 1.0, sc
    h_px, w_px = ys.max() - ys.min() + 1, xs.max() - xs.min() + 1
    s_est = (h_px / 11 + w_px / 23) / 2
    return float(min(3.0, max(0.4, round(s_est, 2)))), sc


def load_identity_assets(identity_dir, d):
    """从素材夹读取一个客服身份（昵称文字 + 头像图）。

    素材夹约定：每个子夹 = 一个身份，夹名即昵称，内含 nick.txt（可缺省，缺省用夹名）
    和 avatar.png。返回 dict(nick=昵称文本, avatar=PIL.Image, nick_size=(宽,高))，
    需要调用方用返回的图像对象绘制。夹子不存在或没有头像图时报错退出。"""
    if not os.path.isdir(identity_dir):
        sys.exit(f"素材夹不存在：{identity_dir}")
    subs = sorted([n for n in os.listdir(identity_dir) if os.path.isdir(os.path.join(identity_dir, n))])
    if not subs:
        sys.exit(f"素材夹 {identity_dir} 里没有任何身份子夹（每个子夹=一个客服：nick.txt + avatar.png）")
    chosen = subs[0]  # 单夹直接用；多夹默认第一个，选择权交给 --identity-dir 指向更具体的子夹
    sub = os.path.join(identity_dir, chosen)
    nick_file = os.path.join(sub, "nick.txt")
    nick = chosen
    if os.path.isfile(nick_file):
        with open(nick_file, encoding="utf-8") as f:
            t = f.read().strip()
        if t:
            nick = t
    av_path = os.path.join(sub, "avatar.png")
    if not os.path.isfile(av_path):
        sys.exit(f"身份素材缺头像图：{av_path}")
    av = Image.open(av_path).convert("RGBA")
    # 白底头像（简笔画/卡通头像常见）：白色→透明，只留图案。
    # 否则白底会连图案一起贴进聊天区，成品是一块突兀的白色圆板
    alpha = av.getchannel("A")
    if alpha.getextrema()[0] >= 250:
        arr = np.asarray(av).astype(int)
        near_white = (arr.min(axis=2) >= 235)
        if near_white.mean() > 0.25:
            a8 = np.asarray(av).copy()
            # 白色全透明，200-255 之间按亮度渐变（保留图案边缘平滑）
            white_soft = (255 - np.clip(arr.min(axis=2) - 200, 0, 55)).astype(np.uint8)
            a8[..., 3] = np.minimum(a8[..., 3], white_soft)
            av = Image.fromarray(a8, "RGBA")
    # 缩放到目标头像直径，圆形蒙版
    k = d / max(av.width, av.height)
    av = av.resize((max(1, round(av.width * k)), max(1, round(av.height * k))), Image.LANCZOS)
    mask = Image.new("L", av.size, 0)
    ImageDraw.Draw(mask).ellipse((0, 0, av.size[0] - 1, av.size[1] - 1), fill=255)
    return dict(nick=nick, avatar=av, mask=mask)


def find_identity_rows(a, lay, s, bg):
    """元素盘点：扫描聊天区右缘窄条，返回所有客服身份行（头像+昵称）候选。

    不预设"头像在最后一条气泡右缘的右边"——宽气泡截图里头像与气泡横向重叠，
    那个假设会漏检。这里全程扫描右缘窄条，并用行内蓝色像素数区分头像带与气泡带：
    气泡行横跨几十上百个像素，头像行只有十几个，与气泡宽度无关。"""
    pl, tb = lay["panel_left"], lay["toolbar_y"]
    top = int(REF["header_bottom"] * s) + int(34 * s)  # skip the collapse chevron overlay
    x0, x1 = pl - int(90 * s), pl - 2
    strip = a[top:tb, x0:x1, :3]
    bluish = (strip[..., 2] - strip[..., 0] >= 10)
    rows = bluish.sum(axis=1)
    y = 0
    bands = []
    while y < len(rows):
        if rows[y] >= 2:
            ys = y
            while y < len(rows) and rows[y] >= 2:
                y += 1
            bands.append((ys, y))
        else:
            y += 1
    cands = []
    for b0, b1 in bands:
        # 带内按“行内像素数断崖”再分段：头像行 ≤30 像素，气泡行横跨几十上百像素。
        # 昵称文字的墨迹可能让头像带与气泡带之间没有空白行，靠像素数回落分段。
        counts = bluish[b0:b1].sum(axis=1)
        thresh = int(34 * s)
        sub_bands = []
        start = None
        for i, c in enumerate(counts):
            if c <= thresh:
                if start is None:
                    start = i
            elif start is not None:
                sub_bands.append((start, i))
                start = None
        if start is not None:
            sub_bands.append((start, len(counts)))
        for s0, s1 in sub_bands:
            h = s1 - s0
            if not (12 * s <= h <= 40 * s):  # 16px 小头像也是真实形态
                continue
            # 该分段内行内像素必须都是头像量级（防把带字 nick 的行算进去）
            seg = bluish[b0 + s0: b0 + s1]
            row_counts = seg.sum(axis=1)
            if row_counts.max() > thresh:
                continue
            # 圆斑判别：头像的行内像素数呈圆弧（顶部行窄，往下渐宽再收窄）；
            # 窄气泡段是纯色矩形，首行就接近满宽。短消息的气泡（高<40px）会伪装成
            # 头像量级，靠首行像素比把它排除（实测真头像 0.2-0.3，气泡段 ~1.0）
            if row_counts[0] > 0.6 * row_counts.max():
                continue  # 平顶矩形 → 气泡段，不是头像
            if row_counts[-1] > 0.85 * row_counts.max():
                continue  # 底部也满宽：头像圆底不可能这么平
            col_cov = seg.mean(axis=0)
            cols = np.where(col_cov >= 0.45)[0]
            if len(cols) == 0:
                continue
            ax0, ax1 = x0 + int(cols.min()), x0 + int(cols.max()) + 1
            if not (12 * s <= ax1 - ax0 <= 44 * s):
                continue
            cands.append((ax0, ax1, top + b0 + s0, top + b0 + s1))
    return cands


def find_agent_identity(a, lay, s, bg, index=None):
    """Locate the agent's nickname + avatar row (nickname text left of a round blue avatar,
    right-aligned in the chat column). index=None 取最近一位（最靠下），否则取第 index 位。"""
    cands = find_identity_rows(a, lay, s, bg)
    if not cands:
        return None, []
    if index is None:
        ax0, ax1, b0, b1 = cands[-1]  # the most recent agent identity row in the screenshot
    else:
        if not (1 <= index <= len(cands)):
            sys.exit(f"--identity-index 超出范围：原图里共 {len(cands)} 个客服身份行（1-{len(cands)}）")
        ax0, ax1, b0, b1 = cands[-index]  # 1=最近一位，2=再上一位
    d = ax1 - ax0
    # nickname: ink columns directly left of the avatar, above the bubble top
    y_top = b0 - 2
    y_bot = b0 + int(17 * s)
    diff = np.abs(a[y_top:y_bot, :, :3] - bg).max(axis=2).max(axis=0)
    left = ax0
    gap = 0
    x = ax0 - 1
    while x > ax0 - int(90 * s) and gap < 10:
        if diff[x] > 25:
            left = x
            gap = 0
        else:
            gap += 1
        x -= 1
    return dict(avatar=[int(ax0), int(y_top), int(ax0 + d), int(y_top + d)], nick_left=int(left - 3) if left < ax0 else None, nick_rows=[int(y_top), int(y_bot)]), cands


def last_is_agent_message(a, bg_l, panel_left, toolbar_y, s, f_small):
    """True when the lowest element in the chat column is a 已读/未读 status label,
    i.e. the conversation currently ends with an agent message (the run continues).

    订单卡片（系统消息）下方也挂"未读/已读"，几何上满足同样的"最低状态字"条件，
    但语义上不是客服发言——客服接着发言仍应显示昵称行。用白卡特征区分：
    卡片行有长串连续纯白像素且右缘紧贴订单面板；客服气泡右缘离面板约 59px。"""
    nonbg = np.abs(lum(a) - bg_l) > 8
    col = nonbg[: toolbar_y - 2, : panel_left - int(110 * s)]  # skip the floating 回到最后 button column
    # 每行 >=3 个非背景像素才算内容：过滤截图左缘 1-2 列的白细线噪声
    # （真实事故：x0-1 两列白像素把 y_low 顶低 16px，判定反转，昵称行被重复绘制）
    rows = np.where(col.sum(axis=1) >= 3)[0]
    if len(rows) == 0:
        return False
    y_low = int(rows.max())
    ink = ink_map(a, bg_l, REF["gray_lum"])
    best = -1
    for label in ("未读", "已读"):
        nm = ncc(ink, render_text(label, f_small))
        if nm is None:
            continue
        for x, y, sc in peaks(nm, 0.55, 30):
            if x < panel_left and y < toolbar_y:
                best = max(best, y + 11 * s)
    if not (best >= 0 and (y_low - best) <= 8 * s):
        return False
    # 最低状态字上方若是订单卡（宽白卡、右缘贴面板），不算客服消息
    white = (a[: toolbar_y - 2, : panel_left, :3].min(axis=2) >= 248)
    card_rows = white[int(best) - 90: int(best) - 6, :].sum(axis=1)
    if len(card_rows) and card_rows.max() > 200 * s:  # 卡片行：长串连续白
        xs = np.where(white[int(best) - 90: int(best) - 6, :].any(axis=0))[0]
        if len(xs) and (panel_left - xs.max()) <= 3 * s:
            return False  # 白卡右缘紧贴订单面板 → 是订单卡片不是客服气泡
    return True


def content_bottom(a, bg_l, panel_left, toolbar_y, header_bottom):
    """聊天区现有对话内容的最下一行。"""
    nonbg = np.abs(lum(a) - bg_l) > 5
    col = nonbg[header_bottom: toolbar_y - 2, : panel_left - 110]
    rows = np.where(col.any(axis=1))[0]
    return header_bottom + int(rows.max()) if len(rows) else header_bottom


def measure_chat_avatar_d(a, lay):
    """实测会话内买家头像直径：扫描聊天区左缘窄条的非背景圆斑，取中位高度。

    REF 的 avatar_d=40 来自 1490px 宽参考截图（那版顶栏=会话=40px）；另一版飞鸽
    界面顶栏 40px、会话内仅 28px，固定值会把追加的买家头像画大 1.4 倍（真实事故：
    会话头像 28px 的截图上贴了 40px 头像）。所以直径必须实测，顶栏头像裁出后
    缩放到实测直径再贴。量不到（会话里没有买家消息）时返回 None，由调用方兜底。"""
    tb, bg = lay["toolbar_y"], lay["bg"]
    hb = int(REF["header_bottom"])
    strip = a[hb:tb, 4:72]
    nonbg = (np.abs(strip - bg).max(axis=2) > 12)
    rows = nonbg.sum(axis=1)
    bands, y = [], 0
    while y < len(rows):
        if rows[y] >= 3:
            y0 = y
            while y < len(rows) and rows[y] >= 3:
                y += 1
            bands.append((y0, y))
        else:
            y += 1
    hs = sorted(y1 - y0 for y0, y1 in bands if 14 <= y1 - y0 <= 60)
    if not hs:
        return None
    return int(round(hs[len(hs) // 2]))


def gray_text_color(a, box):
    x, y, w, h = box
    reg = a[y: y + h, x: x + w, :3].reshape(-1, 3)
    dk = reg[np.argsort(reg.sum(axis=1))[: max(10, len(reg) // 20)]]
    return tuple(int(v) for v in np.median(dk, axis=0))


def layout_lines(text, font, max_w, floor_w):
    """按最大宽度换行；若量到的宽度小到把文字排成一字一行，改用安全宽度重排。

    蓝色气泡被误检时 max_bubble_w 会塌成十几像素，这里做最后一道保险：
    排不出正常版面就直接报错，不输出竖排的废图。"""
    lines = wrap(text, font, max_w)
    if len(text.strip()) > 1 and len(lines) > 1 and any(len(ln) <= 1 for ln in lines):
        lines = wrap(text, font, floor_w)
        if len(lines) > 1 and any(len(ln) <= 1 for ln in lines):
            sys.exit("排版失败：聊天区可用宽度太小（max_w=%.0f），请检查截图或用 --font 指定字体。" % max_w)
    return lines


def wrap(text, font, max_w):
    lines = []
    for para in text.split("\n"):
        cur = ""
        for ch in para:
            if font.getlength(cur + ch) <= max_w or not cur:
                cur += ch
            else:
                lines.append(cur)
                cur = ch
        lines.append(cur)
    return lines


def draw_lines(draw, lines, font, x, y_top, line_h, size, rgb):
    for i, ln in enumerate(lines):
        ty = y_top + i * line_h + (line_h - size) / 2
        draw.text((x, ty), ln, font=font, fill=rgb)


def main():
    ap = argparse.ArgumentParser(description="飞鸽客服工作台截图修图")
    ap.add_argument("image", nargs="?", help="原图路径（--version / --check-update 不需要）")
    ap.add_argument("--version", action="store_true", help="打印技能版本号（以根目录 VERSION 文件为准）")
    ap.add_argument("--check-update", action="store_true",
                    help="检查更新：对比本地与更新源的版本，输出单行 JSON（忽略缓存）")
    ap.add_argument("--inspect", action="store_true",
                    help="预检模式：只分析原图并输出报告（不改图、不写文件），用于出图前判断要向用户追问哪些问题")
    ap.add_argument("--out", help="输出文件路径（--inspect 预检模式不需要）")
    ap.add_argument("--mark-read", action="store_true", help="聊天区内的“未读”改为“已读”")
    ap.add_argument("--remove-back", action="store_true", help="去掉“回到最后”按钮")
    ap.add_argument("--append-agent", help="追加的客服消息文本（先于买家消息）")
    ap.add_argument("--append-buyer", help="追加的买家消息文本")
    ap.add_argument("--textbox", help="在底部输入框区域绘制的内容（如一串数字）")
    ap.add_argument("--textbox-prefix", default="QIC编码：", help="文字框内容前的说明文字")
    ap.add_argument("--font", help="中文字体文件路径")
    ap.add_argument("--replace-agent", help="把对话末尾那条已有的客服文字气泡换成这段自定义话术")
    ap.add_argument("--identity-dir", help="身份素材夹：原图里没有可复制的客服昵称/头像时，用素材合成身份行"
                                           "（每个子夹=一个客服：nick.txt + avatar.png，夹名即昵称）")
    ap.add_argument("--identity-index", type=int, help="多客服身份行时选择第几位（1=最近一位，默认）；"
                                                       "客服换人接待时用于指定新消息顶谁的身份")
    ap.add_argument("--resize-width", type=int, help="输出宽度（保持比例）")
    ap.add_argument("--jpeg-quality", type=int, default=90)
    args = ap.parse_args()
    if args.version:
        print(local_version())
        return
    if args.check_update:
        print(json.dumps(check_update(force=True), ensure_ascii=False))
        return
    if not args.image:
        sys.exit("缺少原图路径")
    if not args.inspect and not args.out:
        sys.exit("缺少 --out（只分析不改图请用 --inspect，不需要 --out）")

    font_path = args.font or find_font()
    src = Image.open(args.image).convert("RGB")
    a = np.asarray(src).astype(float)
    lay = detect_layout(a)
    bg, bg_l, panel_left, toolbar_y = lay["bg"], lay["bg_lum"], lay["panel_left"], lay["toolbar_y"]
    warnings = []
    measured = sane_bubble_geom(measure_agent_bubble(a, panel_left, bg_l, toolbar_y), panel_left)
    report_measured = None
    s, probe = detect_scale(ink_map(a, bg_l, REF["gray_lum"]), font_path)
    if abs(s - 1.0) <= 0.05:
        s = 1.0  # 字号与原图一致时按 1 处理，避免把实测像素再放大一次
    if measured:
        report_measured = {k: (round(v / s, 2) if isinstance(v, (int, float)) else v) for k, v in measured.items()}
        REF.update({k: v for k, v in report_measured.items() if isinstance(v, (int, float))})
        # 文字颜色取自原图气泡内的深色像素：比固定色值更贴近原文，避免新字显得发虚
        bb = measured.get("bubble_box")
        if bb:
            x0, y0, x1, y1 = bb
            inner = a[y0 + 4: y1 - 4, x0 + 8: x1 - 8, :3].reshape(-1, 3)
            if len(inner):
                dk = inner[np.argsort(inner.sum(axis=1))[: max(20, len(inner) // 50)]]
                REF["text_rgb"] = tuple(int(v) for v in np.median(dk, axis=0))
                report_measured["text_rgb"] = "#%02X%02X%02X" % REF["text_rgb"]
    else:
        # 客服只发了商品卡片、没有文字气泡：用卡片右边缘对齐新气泡，宽度不超过卡片
        card = measure_card(a, panel_left)
        if card:
            rm_c = (panel_left - card["card_right"] - 1) / s
            mw_c = (card["card_right"] - card["card_left"] + 1) / s
            if 8 <= rm_c <= panel_left * 0.45 and 100 <= mw_c <= panel_left - rm_c - 8:
                REF["right_margin"] = rm_c
                REF["max_bubble_w"] = min(REF["max_bubble_w"], mw_c)
                report_measured = dict(right_margin=round(rm_c, 2), max_bubble_w=round(REF["max_bubble_w"], 2), source="card")
            else:
                warnings.append("商品卡片测量异常（right_margin=%.0f, max_bubble_w=%.0f），已改用默认值" % (rm_c, mw_c))
        if not report_measured:
            warnings.append("未能量到客服气泡或商品卡片，已用默认右边距和宽度，请重点目检新气泡有没有越界")
    report = dict(scale=s, scale_probe=round(probe, 3), panel_left=panel_left, toolbar_y=toolbar_y, bg="#%02X%02X%02X" % tuple(int(v) for v in bg))
    if warnings:
        report["warnings"] = warnings
    if report_measured:
        report["measured"] = report_measured

    def font(size):
        return ImageFont.truetype(font_path, max(8, round(size * s)))

    # 0. 预检模式：只分析、不画图、不写文件。出图前先跑一遍，据此决定要向用户追问哪些问题
    #    （昵称行缺失要问昵称怎么办、多位客服要问顶谁的身份；未读/回到最后自动处理，不必问）。
    #    几何检测（身份行、未读、按钮）以本报告为准，肉眼看图容易漏小元素。
    if args.inspect:
        f_small_i = font(REF["font_small"])
        ink = ink_map(a, bg_l, REF["gray_lum"])
        tpl_un = render_text("未读", f_small_i)
        nm_un = ncc(ink, tpl_un)
        nm_rd = ncc(ink, render_text("已读", f_small_i))
        tw, th = tpl_un.shape[1], tpl_un.shape[0]
        unread = []
        if nm_un is not None:
            for x, y, sc in peaks(nm_un, 0.55, max(tw, th)):
                if x >= panel_left or y >= toolbar_y:
                    continue  # 只统计聊天区
                if nm_rd is not None and nm_rd[y, x] > sc + 0.03:
                    continue  # 已是已读
                col = gray_text_color(a, (x, y, tw, th))
                if not (100 <= float(np.mean(col)) <= 175):
                    continue  # 不是灰色状态小字
                unread.append(dict(x=int(x), y=int(y), score=round(sc, 3)))
        # “回到最后”按钮：与正式运行同一套检测，只报位置不擦除
        ink_g = ink_map(a, bg_l, 118)  # 按钮文字是中灰
        best = None
        for size in (12, 13, 14, 15):
            tpl = render_text("回到最后", ImageFont.truetype(font_path, max(8, round(size * s))))
            nm = ncc(ink_g, tpl)
            if nm is None:
                continue
            idx = int(np.argmax(nm))
            y, x = divmod(idx, nm.shape[1])
            sc = float(nm[y, x])
            if best is None or sc > best[0]:
                best = (sc, int(x), int(y))
        id_rows = find_identity_rows(a, lay, s, bg)
        report.update(dict(
            inspect=True,
            size=[src.width, src.height],
            unread_count=len(unread),
            unread=unread,
            back_to_last=bool(best and best[0] >= 0.5 and best[2] > toolbar_y - 90 * s),
            identity_rows_found=len(id_rows),
            identity_rows=[[int(v) for v in r] for r in id_rows],
            last_is_agent_message=bool(last_is_agent_message(a, bg_l, panel_left, toolbar_y, s, f_small_i)),
            agent_bubble_found=bool(blue_bands(a, panel_left, toolbar_y)),
            chat_avatar_d=measure_chat_avatar_d(a, lay),
        ))
        report.update(check_update())
        print(json.dumps(report, ensure_ascii=False))
        return

    img = src.copy()
    draw = ImageDraw.Draw(img)
    bg_rgb = tuple(int(v) for v in bg)
    f_chat = font(REF["font_chat"])
    f_small = font(REF["font_small"])
    line_h = REF["line_h"] * s
    status_col = REF["gray_rgb"]

    # 0. 替换对话末尾那条已有的客服文字气泡（沿用原图的右边缘、上沿、头像和状态文字位置规则）
    if args.replace_agent is not None:
        text = args.replace_agent.strip()
        if not text:
            sys.exit("--replace-agent 不能为空")
        bands = blue_bands(a, panel_left, toolbar_y)
        if not bands:
            sys.exit("原图里找不到可替换的客服蓝色气泡（末尾可能是订单卡或买家消息）")
        by0, by1, bx0, bx1 = bands[-1]
        # 擦掉旧气泡和它左下角的“未读/已读”
        draw.rectangle([bx0 - 3, by0 - 3, bx1 + 3, by1 + 3], fill=bg_rgb)
        draw.rectangle([bx0 - 44, by1 - 28, bx0 - 2, by1 + 10], fill=bg_rgb)
        # 用同一条气泡的右边缘和上沿重画，头像留在原位
        pad_x, pad_t, pad_b = int(REF["agent_pad_x"] * s), int(REF["agent_pad_top"] * s), int(REF["agent_pad_bottom"] * s)
        lines = layout_lines(text, f_chat, min(REF["max_bubble_w"] * s, panel_left - 16) - 2 * pad_x, max(160, panel_left * 0.5))
        bw = int(max(f_chat.getlength(ln) for ln in lines)) + 2 * pad_x
        bh = int(len(lines) * line_h) + pad_t + pad_b
        bx, by = bx1 + 1 - bw, by0
        draw.rounded_rectangle([bx, by, bx + bw, by + bh], radius=int(REF["agent_radius"] * s), fill=REF["agent_bubble_rgb"])
        draw_lines(draw, lines, f_chat, bx + pad_x, by + pad_t, line_h, REF["font_chat"] * s, REF["text_rgb"])
        l, t, rr, bb = f_small.getbbox("未读")
        lx = bx - int(REF["status_gap"] * s) - (rr - l)
        ly = by + bh - int(REF["status_lift"] * s)
        draw.text((lx - l, ly - t), "未读", font=f_small, fill=status_col)
        report["replaced"] = dict(text=text, lines=lines, old_bubble=[bx0, by0, bx1, by1],
                                  bubble=[int(bx), int(by), int(bx + bw), int(by + bh)])

    # 1. 未读 -> 已读
    if args.mark_read:
        cur_a = np.asarray(img).astype(float)
        ink = ink_map(cur_a, bg_l, REF["gray_lum"])
        tpl_un = render_text("未读", f_small)
        nm_un = ncc(ink, tpl_un)
        nm_rd = ncc(ink, render_text("已读", f_small))
        tw, th = tpl_un.shape[1], tpl_un.shape[0]
        hits = peaks(nm_un, 0.55, max(tw, th))
        kept = []
        l, t, _, _ = f_small.getbbox("已读")
        for x, y, sc in hits:
            if x >= panel_left or y >= toolbar_y:
                continue  # only the chat column carries status labels
            if nm_rd[y, x] > sc + 0.03:
                continue  # already 已读
            col = gray_text_color(cur_a, (x, y, tw, th))
            if not (100 <= float(np.mean(col)) <= 175):
                continue  # not a gray status label
            draw.rectangle([x - 3, y - 3, x + tw + 3, y + th + 4], fill=bg_rgb)
            draw.text((x - l, y - t), "已读", font=f_small, fill=col)
            status_col = col
            kept.append(dict(x=int(x), y=int(y), score=round(sc, 3)))
        report["mark_read"] = kept

    # 2. 去掉“回到最后”
    if args.remove_back:
        a2 = np.asarray(img).astype(float)
        ink_g = ink_map(a2, bg_l, 118)  # button text is mid-gray
        best = None
        for size in (12, 13, 14, 15):
            tpl = render_text("回到最后", ImageFont.truetype(font_path, max(8, round(size * s))))
            nm = ncc(ink_g, tpl)
            if nm is None:
                continue
            idx = int(np.argmax(nm))
            y, x = divmod(idx, nm.shape[1])
            sc = float(nm[y, x])
            if best is None or sc > best[0]:
                best = (sc, x, y, tpl)
        removed = []
        if best and best[0] >= 0.5 and best[2] > toolbar_y - 90 * s:
            sc, x, y, tpl = best
            white = (a2[:, :, :3].min(axis=2) >= 249)
            Hh, Ww = white.shape
            x0, x1, y0, y1 = x, x + tpl.shape[1], y, y + tpl.shape[0]
            row, col = max(0, y - 4), max(0, x - 4)  # probe just outside the glyphs, inside the pill padding
            while x0 > 0 and white[row, x0 - 1]:
                x0 -= 1
            while x1 < Ww - 1 and white[row, x1]:
                x1 += 1
            while y0 > 0 and white[y0 - 1, col]:
                y0 -= 1
            while y1 < Hh - 1 and white[y1, col]:
                y1 += 1
            draw.rectangle([x0 - 14, y0 - 4, min(panel_left - 1, x1 + 14), min(toolbar_y - 1, y1 + 14)], fill=bg_rgb)
            removed.append(dict(box=[int(x0), int(y0), int(x1), int(y1)], score=round(sc, 3)))
        report["remove_back"] = removed

    # 3. 追加消息：先客服，后买家。每条消息都让聊天内容上移，输入栏保持不动。
    msgs = []
    if args.append_agent is not None:
        msgs.append(("agent", args.append_agent))
    if args.append_buyer is not None:
        msgs.append(("buyer", args.append_buyer))
    appended = []
    if msgs:
        header_bottom = int(REF["header_bottom"] * s)
        # 会话内买家头像直径以原图实测为准（不同版式 28/40px 都有），
        # 顶栏头像（各版式都是 40px）裁出后缩放到实测直径再贴
        chat_d = measure_chat_avatar_d(a, lay)
        d = chat_d if chat_d else int(REF["avatar_d"] * s)
        report["chat_avatar_d"] = d
        gap = int(REF["msg_gap"] * s)
        y_bottom = toolbar_y - int(REF["bottom_pad"] * s)
        # buyer avatar: reuse the header avatar from the same screenshot, resized to d
        hd = int(REF["avatar_d"] * s)
        cx, cy = int(REF["avatar_cx"] * s), int(REF["avatar_cy"] * s)
        hr = hd // 2
        avatar = src.crop((cx - hr, cy - hr, cx + hr, cy + hr)).convert("RGBA")
        if avatar.size != (d, d):
            avatar = avatar.resize((d, d), Image.LANCZOS)
        mask = Image.new("L", avatar.size, 0)
        ImageDraw.Draw(mask).ellipse((0, 0, avatar.size[0] - 1, avatar.size[1] - 1), fill=255)
        ov_w, ov_h = int(46 * s), int(30 * s)
        # agent nickname + avatar row: copied from the original screenshot (keeps the real nickname),
        # drawn only when the message above is not an agent message, as Feige shows it once per run
        identity = None
        identity_source = None  # "copy"=原图复制 / "asset"=素材合成
        if msgs[0][0] == "agent":
            idn, rows = find_agent_identity(a, lay, s, bg, index=args.identity_index)
            report["identity_rows_found"] = len(rows)
            if idn:
                identity = dict(idn, draw=not last_is_agent_message(np.asarray(img).astype(float), bg_l, panel_left, toolbar_y, s, f_small))
                report["agent_identity"] = dict(avatar=idn["avatar"], nick_left=idn["nick_left"], drawn=identity["draw"])
                identity_source = "copy"
            elif args.identity_dir:
                # 原图没有任何可复制的身份行：用素材合成（昵称+头像来自用户提供的素材夹）
                identity = dict(draw=not last_is_agent_message(np.asarray(img).astype(float), bg_l, panel_left, toolbar_y, s, f_small))
                if identity["draw"]:
                    # 素材头像直径按买家头像比例估算（实测客服小头像：老版≈26/40、新版≈21/28）
                    identity["asset"] = load_identity_assets(args.identity_dir, max(12, round(d * 0.72)))
                    identity["identity_lift_px"] = int(REF["identity_lift"] * s)
                    report["agent_identity"] = dict(source="asset", nick=identity["asset"]["nick"], drawn=True)
                identity_source = "asset"
            else:
                report["agent_identity"] = dict(source="none", drawn=False)

        blocks = []
        for idx, (role, raw) in enumerate(msgs):
            text = raw.strip()
            if not text:
                sys.exit(f"--append-{role} 不能为空")
            if role == "agent":
                pad_x, pad_t, pad_b = int(REF["agent_pad_x"] * s), int(REF["agent_pad_top"] * s), int(REF["agent_pad_bottom"] * s)
                right = panel_left - min(int(REF["right_margin"] * s), int(panel_left * 0.45))
                max_text_w = min(REF["max_bubble_w"] * s, right - 8) - 2 * pad_x
                lines = layout_lines(text, f_chat, max_text_w, max(160, panel_left * 0.5))
                bw = int(max(f_chat.getlength(ln) for ln in lines)) + 2 * pad_x
                bh = int(len(lines) * line_h) + pad_t + pad_b
                lift = int(REF["identity_lift"] * s) if (identity and identity["draw"] and idx == 0) else 0
                block_h = bh + int(6 * s) + lift  # bubble + status label underneath (+ nickname row above)
                blocks.append(dict(role=role, text=text, lines=lines, bw=bw, bh=bh, lift=lift,
                                   block_h=block_h, pad_x=pad_x, pad_t=pad_t, right=right))
            else:
                pad_x, pad_y = int(REF["pad_x"] * s), int(REF["pad_y"] * s)
                bx = int(REF["avatar_x"] * s) + d + int(REF["buyer_gap"] * s)
                max_text_w = min(REF["max_bubble_w"] * s, panel_left - bx - REF["right_margin"] * s) - 2 * pad_x
                lines = layout_lines(text, f_chat, max_text_w, max(160, panel_left * 0.5))
                bw = int(max(f_chat.getlength(ln) for ln in lines)) + 2 * pad_x
                bh = int(len(lines) * line_h) + 2 * pad_y
                block_h = max(d, bh)
                blocks.append(dict(role=role, text=text, lines=lines, bw=bw, bh=bh, block_h=block_h,
                                   pad_x=pad_x, pad_y=pad_y, bx=bx))

        # 对话未占满聊天区时，新消息直接接在最后一条下面；占满后才整体上移
        total_h = sum(b["block_h"] for b in blocks) + gap * (len(blocks) - 1)
        y_cb = content_bottom(np.asarray(img).astype(float), bg_l, panel_left, toolbar_y, header_bottom)
        stack = y_cb + gap + total_h <= y_bottom
        report["content_bottom"] = int(y_cb)
        report["stack"] = bool(stack)
        cursor = y_cb + gap

        for idx, b in enumerate(blocks):
            role, text, lines = b["role"], b["text"], b["lines"]
            bw, bh, block_h, lift = b["bw"], b["bh"], b["block_h"], b.get("lift", 0)
            if stack:
                block_top = cursor
                cursor += block_h + gap
                shift = 0
            else:
                shift = int(block_h + gap)
                # shift chat content up; top rows disappear under the header, bottom rows become background
                cur = np.asarray(img).astype(np.uint8).copy()
                moved = cur[header_bottom + shift: toolbar_y, :panel_left].copy()
                cur[header_bottom: header_bottom + moved.shape[0], :panel_left] = moved
                cur[toolbar_y - shift: toolbar_y, :panel_left] = bg_rgb
                img = Image.fromarray(cur)
                draw = ImageDraw.Draw(img)
                # keep the small chevron overlay at the top-right of the chat area where it was
                img.paste(src.crop((panel_left - ov_w, header_bottom, panel_left, header_bottom + ov_h)), (panel_left - ov_w, header_bottom))
                block_top = y_bottom - block_h

            if role == "agent":
                bx, by = b["right"] - bw, block_top + lift
                if lift:
                    if identity_source == "asset":
                        # 素材合成：昵称文字 + 头像图，按飞鸽版式画在气泡上方（右缘对齐）
                        ast = identity["asset"]
                        f_id = font(REF["font_small"])
                        nl, t_, rr, bb_ = f_id.getbbox(ast["nick"])
                        nick_w = rr - nl
                        av = ast["avatar"]
                        av_x = b["right"] - av.size[0]
                        av_y = block_top + (int(REF["identity_lift"] * s) - av.size[1])
                        img.paste(av, (av_x, av_y), ast["mask"])
                        nick_x = av_x - int(6 * s) - nick_w
                        draw.text((nick_x, av_y + (av.size[1] - (bb_ - t_)) // 2 - t_), ast["nick"], font=f_id, fill=REF["text_rgb"])
                    else:
                        # nickname text + avatar, copied pixel-for-pixel from the original screenshot
                        ax0, y_top, axr, ayb = identity["avatar"]
                        nl = identity["nick_left"] if identity["nick_left"] is not None else ax0
                        # 头像可能比“昵称行高度”矮（缩放后的截图），分段粘贴时要按实际高度截断
                        split = int(min(y_top + lift, ayb))
                        img.paste(src.crop((nl, y_top, axr, split)), (nl, block_top))
                        if ayb > split:
                            img.paste(src.crop((ax0 - 2, split, axr, ayb)), (ax0 - 2, block_top + (split - y_top)))
                draw.rounded_rectangle([bx, by, bx + bw, by + bh], radius=int(REF["agent_radius"] * s), fill=REF["agent_bubble_rgb"])
                draw_lines(draw, lines, f_chat, bx + b["pad_x"], by + b["pad_t"], line_h, REF["font_chat"] * s, REF["text_rgb"])
                status = "未读" if idx == len(blocks) - 1 else "已读"  # the buyer has read it only when they reply afterwards
                l, t, rr, bb = f_small.getbbox(status)
                lx = bx - int(REF["status_gap"] * s) - (rr - l)
                ly = by + bh - int(REF["status_lift"] * s)
                draw.text((lx - l, ly - t), status, font=f_small, fill=status_col)
                appended.append(dict(role=role, text=text, lines=lines, bubble=[int(bx), int(by), int(bx + bw), int(by + bh)], status=status, shift=shift))
            else:
                ax = int(REF["avatar_x"] * s)
                img.paste(avatar, (ax, block_top + block_h - d), mask)
                by = block_top + (block_h - bh) // 2
                draw.rounded_rectangle([b["bx"], by, b["bx"] + bw, by + bh], radius=int(REF["radius"] * s), fill=(255, 255, 255))
                draw_lines(draw, lines, f_chat, b["bx"] + b["pad_x"], by + b["pad_y"], line_h, REF["font_chat"] * s, REF["text_rgb"])
                appended.append(dict(role=role, text=text, lines=lines, bubble=[int(b["bx"]), int(by), int(b["bx"] + bw), int(by + bh)], shift=shift, avatar_d=d))
        report["appended"] = appended
        # 报告坐标修正为最终成品位置：每追加一条消息，聊天内容整体上移一次，
        # 先画好的元素要扣掉其后发生的位移。否则按报告坐标裁剪目检会裁错地方
        # （真实案例：报告里客服气泡 y758，买家消息再上移 62px 后实际在 y696）。
        total_shift = sum(m.get("shift", 0) for m in appended)
        for k, m in enumerate(appended):
            dy = sum(x.get("shift", 0) for x in appended[k + 1:])
            if dy:
                m["bubble"] = [m["bubble"][0], m["bubble"][1] - dy, m["bubble"][2], m["bubble"][3] - dy]
        if report.get("mark_read"):
            for m in report["mark_read"]:
                m["y"] = int(m["y"] - total_shift)
        if report.get("replaced") and total_shift:
            b = report["replaced"].get("bubble")  # old_bubble 描述原图，不修正
            if b:
                report["replaced"]["bubble"] = [b[0], b[1] - total_shift, b[2], b[3] - total_shift]

    # 3b. 输入框区域的文字框（白底细边框，粗体大字，内容 = 说明文字 + 用户给的数字，在输入区内居中）
    if args.textbox is not None:
        content = (args.textbox_prefix or "") + args.textbox.strip()
        if not content.strip():
            sys.exit("--textbox 不能为空")
        bold_path = find_bold_font(font_path)
        stroke = 0 if bold_path else max(1, round(0.6 * s))  # no bold face: fake it with a stroke
        px, py = int(REF["textbox_pad_x"] * s), int(REF["textbox_pad_y"] * s)
        # 字号从 44px 起，按聊天区宽度自动缩小，保证文字框完整落在聊天区内
        size = REF["textbox_font"] * s
        while True:
            f_box = ImageFont.truetype(bold_path or font_path, max(8, round(size)))
            l, t, r, b = f_box.getbbox(content)
            tw, th = r - l, b - t
            if tw + 2 * px <= panel_left - 16 or size <= 9:
                break
            size -= 1
        H_img = img.height
        arr = np.asarray(img).astype(int)
        # 发送按钮（蓝色）位置：文字框不能压到它
        btn_top, btn_x0, btn_x1 = H_img, panel_left, 0
        for y in range(toolbar_y, H_img):
            seg = arr[y, 360:panel_left]
            m = (seg[:, 2] > 170) & (seg[:, 0] < 130)
            if m.any():
                xs_b = np.where(m)[0] + 360
                btn_top, btn_x0, btn_x1 = y, int(xs_b.min()), int(xs_b.max())
                break
        cx = panel_left / 2
        bx0, bx1 = int(cx - tw / 2 - px), int(cx + tw / 2 + px)
        box_h = th + 2 * py
        # 占位文字“发送给 xxx…”所在行的下沿：文字框尽量排在它下面
        # 只取第一段连续墨迹带：占位文字与下方“0/800”计数、窗口底边之间隔着大片空白，
        # 不设空白断点的话整段输入区都会被当成“一行占位文字”，擦除时会把 0/800 拦腰切断
        icon_bot = toolbar_y + int(34 * s)
        ph_top, ph_bot = None, icon_bot
        gap_rows = 0
        for y in range(icon_bot, H_img):
            if (arr[y, 8: max(9, panel_left - 90)].mean(axis=1) < 215).any():
                if ph_top is None:
                    ph_top = y
                ph_bot = y + 1
                gap_rows = 0
            elif ph_top is not None:
                gap_rows += 1
                if gap_rows > 6:  # 空白断行：占位文字带到此为止
                    break
        region_top_a = ph_bot + 2
        region_bot_a = H_img - 6 if (bx1 < btn_x0 or bx0 > btn_x1) else min(H_img, btn_top - 6)
        if region_bot_a - region_top_a >= box_h + 4:
            region_top, region_bot = region_top_a, region_bot_a
        else:
            region_top, region_bot = toolbar_y + int(36 * s), min(H_img, btn_top - 8)
        cy = (region_top + region_bot) / 2
        by0, by1 = int(cy - th / 2 - py), int(cy + th / 2 + py)
        # 文字框压到占位文字时，把整行占位文字擦干净，避免留下半句被切断的提示
        covered_placeholder = False
        if ph_top is not None and not (by1 < ph_top or by0 > ph_bot):
            wx1 = panel_left - 8
            if not (ph_bot < btn_top or ph_top > btn_top + 28):  # 与发送按钮同高时让开按钮
                wx1 = min(wx1, btn_x0 - 6)
            draw.rectangle([8, ph_top - 2, wx1, ph_bot + 1], fill=bg_rgb)
            covered_placeholder = True
        draw.rounded_rectangle([bx0, by0, bx1, by1], radius=int(REF["textbox_radius"] * s), fill=(255, 255, 255), outline=REF["textbox_border"], width=max(2, round(2 * s)))
        draw.text((cx - tw / 2 - l, cy - th / 2 - t), content, font=f_box, fill=REF["text_rgb"], stroke_width=stroke, stroke_fill=REF["text_rgb"])
        report["textbox"] = dict(text=content, box=[bx0, by0, bx1, by1], font=os.path.basename(bold_path or font_path), bold=bool(bold_path), covered_placeholder=covered_placeholder)

    # 4. export
    if args.resize_width and args.resize_width != img.width:
        h = round(img.height * args.resize_width / img.width)
        img = img.resize((args.resize_width, h), Image.LANCZOS)
    out = args.out
    if out.lower().endswith((".jpg", ".jpeg")):
        img.save(out, quality=args.jpeg_quality, subsampling=0)
    else:
        img.save(out)
    report["out"] = out
    report["size"] = img.size
    upd = check_update()
    report.update(upd)
    if upd.get("update_available"):
        print(f"⚠ 技能有新版本 {upd.get('latest_version')}（当前 {upd['version']}），请先更新再出图", file=sys.stderr)
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main()
