"""Poster output helpers for the isolated plugin worker."""
from pathlib import Path


def chinese_font(size, *preferred):
    from PIL import ImageFont
    for face in (*preferred, "/system/fonts/NotoSansCJK-Regular.ttc",
                 "/system/fonts/NotoSansSC-Regular.otf", "/system/fonts/NotoSansCJK-VF.ttc",
                 "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
                 "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc"):
        try:
            return ImageFont.truetype(str(face), size)
        except OSError:
            continue
    return ImageFont.truetype(str(Path(__file__).with_name("ZCOOLXiaoWei-Regular.ttf")), size)


def empty_report(path, title, name, start, end, enabled, pending=False):
    from PIL import Image, ImageDraw
    image = Image.new("RGB", (900, 490), "#f3f6ef")
    draw = ImageDraw.Draw(image)
    def line(y, text, size, color="#153938"):
        draw.text((52, y), text, font=chinese_font(size, "msyh.ttc"), fill=color, anchor="lm")
    line(60, title + "  /  " + name[:10], 36)
    line(117, f"{start:%Y.%m.%d %H:%M}  —  {end:%Y.%m.%d %H:%M}   北京时间", 24, "#466866")
    draw.line((52, 164, 848, 164), fill="#9bc6b7", width=2)
    line(235, "正在识别结算图" if pending else "暂无有效结算记录", 56, "#007564")
    line(316, "仅统计群 B 收竿成功后至下一次抛竿前的结算图。", 29)
    if pending and enabled:
        line(374, "识别完成后，请再次查询。", 29)
    else:
        line(374, "请核对游戏昵称和插件识别日志。" if enabled else "本账号已关闭识别，请在插件设置中开启。", 29)
    line(446, "FISHDROID   /   " + ("跨日后可用 /昨日鱼获 查看昨天的记录。" if title=="今日鱼获" else "请查看插件日志中的识别结果。"), 23, "#466866")
    image.save(path, format="PNG")


def run_checked(task, c):
    if c["event"] != "on_command":
        return task(c)
    try:
        result = task(c)
        for item in result.get("deliver", []):
            if "image" in item:
                path = Path(c["storage"]) / "reports" / item["image"]
                if path.stat().st_size > 8 * 1024 * 1024:
                    raise OverflowError("poster too large")
        return result
    except Exception as exc:
        reason = type(exc).__name__
        if isinstance(exc, ImportError):
            reason += " " + str(exc.name or "")[:50]
        note = "海报生成失败（" + reason + "）"
        message = "海报生成失败，请查看插件日志。"
        if isinstance(exc, OverflowError):
            message = "海报过大，请尝试 /今日鱼获 1 或缩短统计时段。"
        replies = [dict(to="reply", text=message)] if c["settings"]["reply_image"] else []
        return dict(log=note, panel=note, deliver=replies)

