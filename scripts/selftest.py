#!/usr/bin/env python3
"""技能自检：用合成截图验证测量、排版和绘制逻辑，不依赖任何真实截图。

两种用法：
  scripts/run.sh --selftest              跑内置的全部用例（合成图，无隐私数据）
  scripts/run.sh --selftest --image 图.png  额外用一张真实截图跑同样的检查

每个用例都会核对一组与截图内容无关的硬性规则：输出尺寸与原图一致、没有 warnings、
没有一字一行、气泡不越出聊天区、右侧面板和顶部信息栏未被改动。任何一条不通过即退出码 1。
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile

import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
RC = os.path.join(HERE, "retouch_chat.py")
sys.path.insert(0, HERE)
import retouch_chat as rc  # noqa: E402

BG = (245, 246, 250)
BUBBLE = (0xE1, 0xEF, 0xFF)
AVATAR = (0xD1, 0xE0, 0xFF)
GRAY = (0x89, 0x8B, 0x8F)
TEXT = (0x25, 0x29, 0x31)


def _font(size):
    return ImageFont.truetype(rc.find_font(), size)


def make_fixture(path, scale=1.0, bubble=True, card=False, nick=True, wide_bubble=False, av_d=32, buyer=True, edge_noise=False):
    """画一张尽量接近飞鸽工作台的合成截图，用来验证定位、测量和排版。"""
    W, H = int(1200 * scale), int(900 * scale)
    chat_w = int(800 * scale)
    img = Image.new("RGB", (W, H), (255, 255, 255))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, chat_w - 1, H - 1], fill=BG)

    # 顶部买家信息
    d.ellipse([int(16 * scale), int(12 * scale), int(48 * scale), int(44 * scale)], fill=(200, 200, 205))
    d.text((int(58 * scale), int(16 * scale)), "测试买家", font=_font(int(14 * scale)), fill=TEXT)

    # 底部输入栏
    tb = int(780 * scale)
    d.rectangle([0, tb, chat_w - 1, tb], fill=(0xE4, 0xE5, 0xE9))
    for i in range(6):
        x = int((14 + i * 34) * scale)
        d.rectangle([x, int(802 * scale), x + int(18 * scale), int(820 * scale)], outline=(120, 122, 128))
    d.text((int(10 * scale), int(838 * scale)), "发送给 测试买家，使用Enter 发送消息，使用Ctrl+Enter 换行",
           font=_font(int(13 * scale)), fill=(0xA8, 0xAB, 0xB2))
    d.rounded_rectangle([chat_w - int(120 * scale), int(856 * scale), chat_w - int(28 * scale), int(890 * scale)],
                        radius=int(4 * scale), fill=(0x22, 0x5C, 0xF0))
    d.text((chat_w - int(96 * scale), int(862 * scale)), "发送", font=_font(int(14 * scale)), fill=(255, 255, 255))

    if card:
        d.rounded_rectangle([int(200 * scale), int(180 * scale), int(700 * scale), int(380 * scale)],
                            radius=int(6 * scale), fill=(255, 255, 255))
        d.text((int(215 * scale), int(195 * scale)), "订单号6932052097582660771", font=_font(int(13 * scale)), fill=TEXT)
        d.text((int(215 * scale), int(300 * scale)), "已读", font=_font(int(12 * scale)), fill=GRAY)

    if bubble:
        bx0, by0 = chat_w - int(330 * scale), int(300 * scale)
        bx1, by1 = chat_w - int(56 * scale), int(344 * scale)
        d.rounded_rectangle([bx0, by0, bx1, by1], radius=int(6 * scale), fill=BUBBLE)
        d.text((bx0 + int(13 * scale), by0 + int(8 * scale)), "这是原图里的客服消息", font=_font(int(14 * scale)), fill=TEXT)
        d.text((bx0 - int(46 * scale), by1 - int(14 * scale)), "未读", font=_font(int(12 * scale)), fill=GRAY)
        if nick:
            d.ellipse([chat_w - int(46 * scale), by0, chat_w - int(18 * scale), by0 + int(28 * scale)], fill=AVATAR)
            d.text((chat_w - int(92 * scale), by0 + int(2 * scale)), "西米", font=_font(int(12 * scale)), fill=TEXT)

    if wide_bubble:
        # 宽气泡形态：气泡右缘贴住聊天区右边界，头像与气泡横向重叠（真实长话术截图的形态）
        bx0w, by0w = chat_w - int(700 * scale), int(380 * scale)
        bx1w, by1w = chat_w - int(24 * scale), by0w + int(96 * scale)
        d.rounded_rectangle([bx0w, by0w, bx1w, by1w], radius=int(6 * scale), fill=BUBBLE)
        d.text((bx0w + int(12 * scale), by0w + int(8 * scale)),
               "这是一条很长很长的客服消息，宽度几乎贴住聊天区右边界，头像与气泡横向重叠",
               font=_font(int(14 * scale)), fill=TEXT)
        d.text((bx0w - int(46 * scale), by1w - int(14 * scale)), "未读", font=_font(int(12 * scale)), fill=GRAY)
        # 头像紧贴气泡上方、与气泡横向重叠；真实飞鸽客服头像是 ~16px 的小圆标
        d.ellipse([chat_w - int(38 * scale), by0w - int(16 * scale), chat_w - int(22 * scale), by0w + int(1 * scale)], fill=AVATAR)
        d.text((chat_w - int(58 * scale), by0w - int(16 * scale)), "吉", font=_font(int(12 * scale)), fill=TEXT)

    # 一条买家消息（av_d = 会话内买家头像直径；气泡起点 = 16 + av_d + 12）
    if buyer:
        d.ellipse([int(16 * scale), int(500 * scale), int((16 + av_d - 1) * scale), int((500 + av_d - 1) * scale)], fill=(190, 160, 120))
        bxb = int((16 + av_d + 12) * scale)
        d.rounded_rectangle([bxb, int(500 * scale), bxb + int(120 * scale), int(534 * scale)],
                            radius=int(6 * scale), fill=(255, 255, 255))
        d.text((bxb + int(12 * scale), int(508 * scale)), "好的", font=_font(int(14 * scale)), fill=TEXT)

    if edge_noise:
        # 左缘 1-2 列纯白细线（真实截图出现过）：y_low 不过滤行内像素数时会被它顶低
        d.rectangle([0, int(350 * scale), max(1, int(2 * scale) - 1), int(779 * scale)], fill=(255, 255, 255))

    img.save(path)
    return path


def run_pipeline(img, args):
    out = os.path.join(tempfile.mkdtemp(), "out.png")
    cmd = [sys.executable, RC, img, "--out", out] + args
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        return None, out, p.stderr.strip() or p.stdout.strip()
    try:
        return json.loads(p.stdout.strip().splitlines()[-1]), out, ""
    except Exception:
        return None, out, "报告不是合法 JSON：" + p.stdout[:200]


def check(name, src, out, rep, src_size, expect=None):
    """与截图内容无关的硬性规则，任何一张图都必须满足。"""
    errs = []
    if rep is None:
        return [f"{name}：脚本没有输出报告"]
    if not rep.get("version"):
        errs.append("报告缺少 version 字段")
    if list(rep.get("size", [])) != list(src_size):
        errs.append(f"输出尺寸 {rep.get('size')} 与原图 {list(src_size)} 不一致")
    if rep.get("warnings"):
        errs.append(f"出现 warnings：{rep['warnings']}")
    for m in rep.get("appended", []):
        if len(m["text"].strip()) > 1 and any(len(ln) <= 1 for ln in m["lines"]):
            errs.append(f"排版成了一字一行：{m['lines']}")
        x0, y0, x1, y1 = m["bubble"]
        if x0 < 0 or x1 > rep["panel_left"] or y1 > rep["toolbar_y"]:
            errs.append(f"气泡越出聊天区：{m['bubble']}（聊天区宽 {rep['panel_left']}）")
    tb = rep.get("textbox")
    if tb:
        x0, y0, x1, y1 = tb["box"]
        if x0 < 0 or x1 > rep["panel_left"] or y1 > rep["size"][1]:
            errs.append(f"文字框越界：{tb['box']}")
    if rep.get("replaced"):
        nb, ob = rep["replaced"]["bubble"], rep["replaced"]["old_bubble"]
        if abs(nb[2] - ob[2]) > 2:
            errs.append(f"替换后的气泡右边缘 {nb[2]} 与原气泡 {ob[2]} 不一致")
    # 右侧面板和顶部信息栏必须逐像素不变
    a = np.asarray(Image.open(src).convert("RGB")).astype(int)
    b = np.asarray(Image.open(out).convert("RGB")).astype(int)
    pl = rep["panel_left"]
    if (np.abs(a[:, pl:] - b[:, pl:]).max() if a.shape == b.shape else 1) > 0:
        errs.append("右侧订单面板被改动")
    hb = int(rc.REF["header_bottom"] * rep["scale"])
    if a.shape == b.shape and (np.abs(a[:hb] - b[:hb]).max() > 0):
        errs.append("顶部信息栏被改动")
    if expect:
        for k, v in expect.items():
            if rep.get(k) != v:
                errs.append(f"{k} 期望 {v}，实际 {rep.get(k)}")
    return [f"{name}：{e}" for e in errs]


def unit_tests():
    """纯函数级检查：测量保护和排版保护。"""
    errs = []
    f = _font(14)
    img = np.full((200, 300, 3), 245.0)
    img[50:90, 100:250] = BUBBLE          # 真气泡
    img[120, 150:160] = BUBBLE            # 单行杂点
    img[150:180, 270:280] = BUBBLE        # 细条
    bands = rc.blue_bands(img, 300, 190)
    if bands != [(50, 89, 100, 249)]:
        errs.append(f"unit/blue_bands 没有过滤杂点：{bands}")
    if rc.sane_bubble_geom({"right_margin": 1064, "max_bubble_w": 16}, 532) is not None:
        errs.append("unit/sane_bubble_geom 没有拒绝异常测量值")
    if rc.sane_bubble_geom({"right_margin": 52, "max_bubble_w": 320}, 532) is None:
        errs.append("unit/sane_bubble_geom 误杀了正常测量值")
    if rc.layout_lines("哈哈哈", f, 10, 266) != ["哈哈哈"]:
        errs.append("unit/layout_lines 宽度塌陷时没有重排")
    try:
        rc.layout_lines("哈哈哈", f, 10, 10)
        errs.append("unit/layout_lines 排不下时没有报错")
    except SystemExit:
        pass
    return errs


def main():
    ap = argparse.ArgumentParser(description="kefu-dialogue-retouch 自检")
    ap.add_argument("--image", help="额外用这张真实截图跑一遍完整流程")
    ap.add_argument("--keep", action="store_true", help="保留合成的测试图和输出图")
    args = ap.parse_args()

    tmp = tempfile.mkdtemp(prefix="kefu_selftest_")
    fails, passed = [], 0
    cases = []

    def add(name, src, out, rep, expect=None):
        nonlocal passed
        e = check(name, src, out, rep, Image.open(src).size, expect)
        if e:
            fails.extend(e)
            print(f"  ✗ {name}")
            for x in e:
                print(f"      {x}")
        else:
            passed += 1
            print(f"  ✓ {name}")

    print("单元测试")
    for e in unit_tests():
        fails.append(e)
        print("  ✗ " + e)
    if not [x for x in fails if x.startswith("unit/")]:
        passed += 1
        print("  ✓ blue_bands / sane_bubble_geom / layout_lines")

    print("版本用例（--version / --check-update）")
    p = subprocess.run([sys.executable, RC, "--version"], capture_output=True, text=True)
    ver_expect = rc.VERSION
    vp = os.path.join(os.path.dirname(HERE), "VERSION")
    if os.path.isfile(vp):
        with open(vp, encoding="utf-8") as f:
            ver_expect = f.read().strip().splitlines()[0].strip() or rc.VERSION
    p2 = subprocess.run([sys.executable, RC, "--check-update"], capture_output=True, text=True)
    ok2, j2 = p2.returncode == 0, None
    try:
        j2 = json.loads(p2.stdout.strip().splitlines()[-1])
    except Exception:
        ok2 = False
    e = []
    if p.returncode != 0 or p.stdout.strip() != ver_expect:
        e.append(f"--version 输出 {p.stdout.strip()!r}，期望 {ver_expect!r}")
    if not ok2 or "version" not in (j2 or {}):
        e.append(f"--check-update 未输出含 version 的 JSON：{p2.stdout[:120]}")
    if e:
        fails.extend([f"版本用例：{x}" for x in e])
        for x in e:
            print(f"  ✗ {x}")
    else:
        passed += 1
        print(f"  ✓ 版本用例（--version={ver_expect}，--check-update 正常）")

    print("预检用例（--inspect，不带 --out 也能跑）")

    def run_inspect(img):
        p = subprocess.run([sys.executable, RC, img, "--inspect"], capture_output=True, text=True)
        if p.returncode != 0:
            return None, p.stderr.strip() or p.stdout.strip()
        try:
            return json.loads(p.stdout.strip().splitlines()[-1]), ""
        except Exception:
            return None, "预检报告不是合法 JSON：" + p.stdout[:200]

    # 1) 宽气泡形态（头像在气泡上方，与真实飞鸽版式一致）：应找到 1 个身份行、未读 ≥1、没有回到最后按钮
    #    注：标准合成图把头像画在气泡侧面（非真实版式），几何检测会正确地不算它作身份行
    src = make_fixture(os.path.join(tmp, "insp1.png"), bubble=False, nick=False, wide_bubble=True)
    insp, err = run_inspect(src)
    e = []
    if insp is None:
        e.append(f"预检-常规：{err}")
    else:
        if insp.get("inspect") is not True:
            e.append("预检-常规：报告缺少 inspect=true")
        if list(insp.get("size", [])) != list(Image.open(src).size):
            e.append(f"预检-常规：size {insp.get('size')} 与原图不一致")
        if insp.get("identity_rows_found") != 1:
            e.append(f"预检-常规：identity_rows_found 期望 1，实际 {insp.get('identity_rows_found')}")
        if insp.get("unread_count", 0) < 1:
            e.append(f"预检-常规：unread_count 期望 ≥1，实际 {insp.get('unread_count')}")
        if insp.get("back_to_last") is not False:
            e.append(f"预检-常规：无按钮时 back_to_last 应为 false，实际 {insp.get('back_to_last')}")
    if e:
        fails.extend(e)
        for x in e:
            print(f"  ✗ {x}")
    else:
        passed += 1
        print("  ✓ 预检-常规（身份行 1、未读 ≥1、无按钮）")

    # 2) 无昵称行形态：identity_rows_found 必须是 0（决定后面要不要追问昵称）
    src = make_fixture(os.path.join(tmp, "insp2.png"), nick=False)
    insp, err = run_inspect(src)
    if insp is None:
        fails.append(f"预检-无昵称行：{err}")
        print(f"  ✗ 预检-无昵称行：{err}")
    elif insp.get("identity_rows_found") != 0:
        fails.append(f"预检-无昵称行：identity_rows_found 期望 0，实际 {insp.get('identity_rows_found')}")
        print(f"  ✗ 预检-无昵称行：identity_rows_found 期望 0，实际 {insp.get('identity_rows_found')}")
    else:
        passed += 1
        print("  ✓ 预检-无昵称行（identity_rows_found=0）")

    print("流程用例")
    common = ["--mark-read", "--textbox", "12345678"]

    # 1) 常规：追加客服 + 买家
    src = make_fixture(os.path.join(tmp, "f1.png"))
    rep, out, err = run_pipeline(src, common + ["--append-agent", "小蝌蚪找妈妈", "--append-buyer", "行的"])
    add("常规追加（1x）", src, out, rep, {"warnings": None})

    # 2) 缩放 1.25x / 0.8x
    for sc, tag in ((1.25, "1.25x"), (0.8, "0.8x")):
        src = make_fixture(os.path.join(tmp, f"f_{tag}.png"), scale=sc)
        rep, out, err = run_pipeline(src, common + ["--append-agent", "小蝌蚪找妈妈", "--append-buyer", "行的"])
        add(f"缩放 {tag}", src, out, rep)

    # 3) 超长文案
    src = make_fixture(os.path.join(tmp, "f3.png"))
    long_text = "亲，实在抱歉，这边已经给您安排补发，四十八小时内发出，请您注意查收，有问题随时联系我"
    rep, out, err = run_pipeline(src, common + ["--append-agent", long_text, "--append-buyer", "好的"])
    add("超长文案换行", src, out, rep)

    # 4) 表情符号
    src = make_fixture(os.path.join(tmp, "f4.png"))
    rep, out, err = run_pipeline(src, common + ["--append-agent", "亲😊 收到啦", "--append-buyer", "好哒😀"])
    add("含表情符号", src, out, rep)

    # 5) 只有商品卡片、没有文字气泡
    src = make_fixture(os.path.join(tmp, "f5.png"), bubble=False, card=True)
    rep, out, err = run_pipeline(src, common + ["--append-agent", "您好，已经为您安排发货", "--append-buyer", "好的"])
    add("只有商品卡片", src, out, rep)

    # 6) 原图没有客服昵称
    src = make_fixture(os.path.join(tmp, "f6.png"), nick=False)
    rep, out, err = run_pipeline(src, common + ["--append-agent", "您好，已经为您安排发货", "--append-buyer", "好的"])
    add("原图无客服昵称", src, out, rep)

    # 7) 替换末尾客服消息
    src = make_fixture(os.path.join(tmp, "f7.png"))
    rep, out, err = run_pipeline(src, ["--mark-read", "--replace-agent", "跨境电商发货克里斯丁合法拉卡萨代发拉卡萨登记",
                                       "--append-buyer", "非常好", "--textbox", "8800123456"])
    add("替换末尾客服消息", src, out, rep)

    # 7b) 宽气泡形态：头像与气泡横向重叠，旧检测会漏检昵称行
    src = make_fixture(os.path.join(tmp, "f7b.png"), bubble=False, nick=False, wide_bubble=True)
    rep, out, err = run_pipeline(src, common + ["--append-agent", "已经为您安排补发", "--append-buyer", "好的"])
    e = check("宽气泡头像重叠", src, out, rep, Image.open(src).size)
    if rep is not None and rep.get("identity_rows_found", 0) < 1:
        e.append("宽气泡用例：元素盘点没找到身份行（应为 ≥1）")
    if rep is not None and rep.get("agent_identity", {}).get("drawn") is not True:
        e.append(f"宽气泡用例：昵称行没有绘制 drawn={rep.get('agent_identity')}")
    if e:
        fails.extend(e)
        print("  ✗ 宽气泡头像重叠")
        for x in e:
            print(f"      {x}")
    else:
        passed += 1
        print("  ✓ 宽气泡头像重叠")

    # 7c) 无昵称行 + 素材合成路径（--identity-dir）
    id_dir = os.path.join(tmp, "identities")
    os.makedirs(os.path.join(id_dir, "测试客服"), exist_ok=True)
    with open(os.path.join(id_dir, "测试客服", "nick.txt"), "w", encoding="utf-8") as f:
        f.write("测试客服\n")
    av = Image.new("RGBA", (40, 40), (0, 0, 0, 0))
    ImageDraw.Draw(av).ellipse((2, 2, 37, 37), fill=(209, 224, 255, 255))
    av.save(os.path.join(id_dir, "测试客服", "avatar.png"))
    src = make_fixture(os.path.join(tmp, "f7c.png"), nick=False)
    rep, out, err = run_pipeline(src, common + ["--append-agent", "您好，已经为您安排发货", "--append-buyer", "好的",
                                                "--identity-dir", id_dir])
    e = check("无昵称行素材合成", src, out, rep, Image.open(src).size)
    if rep is not None:
        ai = rep.get("agent_identity", {})
        if ai.get("source") != "asset" or ai.get("drawn") is not True:
            e.append(f"素材合成用例：agent_identity 应为 source=asset drawn=True，实际 {ai}")
    if e:
        fails.extend(e)
        print("  ✗ 无昵称行素材合成")
        for x in e:
            print(f"      {x}")
    else:
        passed += 1
        print("  ✓ 无昵称行素材合成")

    # 7d) 会话头像 28px 版式（顶栏仍 40px）：追加头像直径必须实测对齐，不再固定 40
    #     （真实事故：会话头像 28px 的截图被贴了 40px 头像，放大 1.4 倍）
    src = make_fixture(os.path.join(tmp, "f7d.png"), av_d=28)
    rep, out, err = run_pipeline(src, common + ["--append-agent", "您好，已经为您安排发货", "--append-buyer", "好的"])
    e = check("会话头像28px版式", src, out, rep, Image.open(src).size)
    if rep is not None:
        if rep.get("chat_avatar_d") != 28:
            e.append(f"28px 版式：chat_avatar_d 期望 28，实际 {rep.get('chat_avatar_d')}")
        av = [m for m in rep.get("appended", []) if m.get("role") == "buyer"]
        if not av or av[0].get("avatar_d") != 28:
            e.append(f"28px 版式：追加买家头像直径期望 28，实际 {av[0].get('avatar_d') if av else '无买家消息'}")
    if e:
        fails.extend(e)
        for x in e:
            print(f"  ✗ {x}")
    else:
        passed += 1
        print("  ✓ 会话头像28px版式（追加头像实测 28px）")

    # 7e) 对话以客服消息结尾 + 左缘白细线噪声：紧接的客服消息不应再画昵称行
    src = make_fixture(os.path.join(tmp, "f7e.png"), buyer=False, edge_noise=True)
    rep, out, err = run_pipeline(src, common + ["--append-agent", "您好，已经为您安排发货", "--append-buyer", "好的"])
    e = check("末条客服消息+左缘噪声", src, out, rep, Image.open(src).size)
    if rep is not None:
        ai = rep.get("agent_identity", {})
        if ai.get("drawn") is not False:
            e.append(f"末条客服消息用例：紧接的客服消息不应再画昵称行 drawn=False，实际 {ai}")
    if e:
        fails.extend(e)
        for x in e:
            print(f"  ✗ {x}")
    else:
        passed += 1
        print("  ✓ 末条客服消息+左缘噪声（昵称行不重复绘制）")

    # 8) 真实截图（可选）
    if args.image:
        rep, out, err = run_pipeline(args.image, common + ["--append-agent", "小蝌蚪找妈妈", "--append-buyer", "行的"])
        add("真实截图 " + os.path.basename(args.image), args.image, out, rep)

    print()
    if fails:
        print(f"自检未通过：{len(fails)} 项失败")
        return 1
    print(f"自检通过：{passed} 项全部合格")
    if args.keep:
        print("测试图与输出图保留在：" + tmp)
    return 0


if __name__ == "__main__":
    sys.exit(main())
