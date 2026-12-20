"""FishMeow / FishDroid 内置锚。每个群每批最多发送一次，调度器负责去重和补查。"""
import json
import re
import time
from urllib.parse import unquote
from pathlib import Path
from urllib.request import build_opener, ProxyHandler, Request, HTTPRedirectHandler

from PIL import Image

class LocalOnly(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


LOCAL = build_opener(ProxyHandler({}), LocalOnly())


def client(port):
    def call(action, **params):
        req = Request(f"http://127.0.0.1:{port}/{action}", json.dumps(params).encode(),
                      {"Content-Type": "application/json"})
        with LOCAL.open(req, timeout=4) as response:
            reply = json.load(response)
        if reply.get("status") != "ok":
            raise ValueError(action)
        return reply["data"]
    return call


def pond_image(path):
    with Image.open(path) as im:
        w, h = im.size
        if not (600 <= w <= 3000 and 1.45 <= w/h <= 2.05):
            return None
        # 左栏 Level 白色标签和中、右栏标题前的蓝色标记。
        sample = im.convert("RGB").resize((1200, round(h*1200/w)))
        label = sample.crop((65, 136, 235, 167)).convert("L")
        if sum(label.histogram()[175:]) < label.width * label.height * .48:
            return None
        for x in (445, 832):
            pixels = sample.crop((x-4, 61, x+5, 87))
            if sum(b > 150 and b > r+25 for r, g, b in pixels.getdata()) < 32:
                return None
        return im.convert("RGB")


def find_reply(messages, request, uid, bot, group, old_id, seen, call=None):
    # 用发送前的消息判断历史顺序，绝不匹配指令之前的图片。
    ids = [str(m.get("message_id")) for m in messages]
    if request not in ids:
        return None
    index = ids.index(request)
    forward = old_id in ids and ids.index(old_id) < index
    if old_id not in ids and len(messages) > 1:
        first, last = messages[0].get("time"), messages[-1].get("time")
        if isinstance(first, (int, float)) and isinstance(last, (int, float)):
            forward = first < last
    for msg in (messages[index+1:] if forward else reversed(messages[:index])):
        mid = str(msg.get("message_id"))
        sender = msg.get("user_id") or msg.get("sender", {}).get("user_id")
        if str(sender) != bot or str(msg.get("group_id")) != group or mid in seen:
            continue
        parts = msg.get("message", [])
        if any(p["type"] == "at" and str(p["data"].get("qq")) != uid for p in parts):
            continue
        if any(p["type"] == "reply" and str(p["data"].get("id")) != request for p in parts):
            continue
        for part in parts:
            if part["type"] != "image":
                continue
            info = part["data"]
            filename = info.get("path") or ""
            if not filename and str(info.get("url", "")).startswith("file:///"):
                filename = unquote(info["url"][7:])
            if not filename and call and re.fullmatch(r"[\w.-]{1,160}", str(info.get("file") or "")):
                try:
                    filename = call("get_image", file=info["file"]).get("file") or ""
                except Exception:
                    continue
            path = Path(filename)
            if not path.is_absolute() or path.drive.startswith("\\\\"):
                continue
            if path.suffix.lower() not in (".jpg", ".jpeg", ".png", ".webp"):
                continue
            try:
                image = pond_image(path)
            except (OSError, ValueError, Image.DecompressionBombError):
                continue
            if image is not None:
                return image
            seen.add(mid)
    return None


def query(call, uid, bot, groups, window, output, day, finish):
    pending, results = {}, {}
    next_send = time.monotonic()
    while groups or pending:
        now = time.monotonic()
        if now >= finish:
            break
        if groups and now >= next_send and now + window + 5 < finish:
            group = groups.pop(0)
            try:
                before = call("get_group_msg_history", group_id=int(group), count=1)["messages"]
                old = str(before[0]["message_id"]) if before else ""
                if str(call("get_login_info")["user_id"]) != uid:
                    raise ValueError("账号变化")
                receipt = call("send_group_msg", group_id=int(group), message="查看鱼塘")
                mid = str(receipt["message_id"])
                sent = time.monotonic()
                pending[group] = (mid, old, sent, sent+3, set())
            except Exception as exc:
                results[group] = "发送未确认 " + type(exc).__name__
            next_send = time.monotonic() + 4
        for group, (mid, old, sent, poll, seen) in list(pending.items()):
            now = time.monotonic()
            if now < poll:
                continue
            try:
                rows = call("get_group_msg_history", group_id=int(group), count=12)["messages"]
                image = find_reply(rows, mid, uid, bot, group, old, seen, call)
                if image is not None:
                    dest = output / f"pond_{day}_{group}.png"
                    image.thumbnail((1600, 1000))
                    image.save(dest)
                    results[group] = f"已保存，{time.monotonic()-sent:.1f} 秒检出"
                    del pending[group]
                    continue
                reason = "超时，未找到匹配图片"
            except Exception as exc:
                reason = "回图读取失败 " + type(exc).__name__
            if time.monotonic()-sent >= window:
                results[group] = reason
                del pending[group]
            else:
                pending[group] = mid, old, sent, min(sent+window, time.monotonic()+2), seen
        if not pending and (not groups or time.monotonic()+window+5 >= finish):
            break
        time.sleep(.15)
    for g in groups + list(pending):
        results[g] = "任务时间不足"
    return results


def parse_effect(text):
    text = re.sub(r"\s+", "", text).replace("％", "%").replace("＋", "+")
    weather = re.search(r"天气[^一-龥]*([一-龥]{2})", text)
    name = weather[1] if weather else "未知"
    effect = text.split("效果")[-1]
    if name == "宝涡" and not re.search(r"金币(?:降低|减少|-)", effect):
        return name, 25
    match = re.search(r"金币(?:(?:提升|增加|加成)\+?|\+)([1-9]\d?)%", effect)
    return name, int(match[1]) if match else 0


def account_port(ctx):
    port = ctx["settings"].get("http_port", 0)
    if port:
        return port
    root = Path(ctx["storage"]).resolve().parents[2]
    try:
        rows = json.loads((root / "config" / "standalone.json").read_bytes())["onebot"]
        for row in rows:
            if str(row.get("uin")) == str(ctx["uid"]):
                port = int(row.get("anchor_http_port") or 3000)
                if 1 <= port <= 65535:
                    return port
    except (OSError, KeyError, TypeError, ValueError):
        pass
    return 3000


def run(ctx):
    if ctx.get("event") == "on_install":
        from host.install import apply
        return apply(ctx)
    return {}
