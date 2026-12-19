"""FishMeow / FishDroid 内置锚。每个群每轮最多发送一次。"""
import json
import os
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


def rank_images(output, day, results, finish, mobile=False):
    if mobile:
        for key in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
            os.environ[key] = "1"
    from rapidocr_onnxruntime import RapidOCR
    import numpy as np
    options = dict(use_cls=False, intra_op_num_threads=1 if mobile else 2, inter_op_num_threads=1)
    if mobile:
        options["rec_batch_num"] = 1
    engine = RapidOCR(**options)
    scores = {}
    for group in results:
        if not results[group].startswith("已保存") or time.monotonic() >= finish:
            continue
        try:
            with Image.open(output / f"pond_{day}_{group}.png") as im:
                im = im.resize((1200, round(1200*im.height/im.width)))
                area = im.crop((40, 310, 410, im.height-130))
                lines = engine(np.array(area)[:, :, ::-1].copy())[0] or []
            weather, gold = parse_effect("".join(x[1] for x in lines if x[2] >= .70))
            results[group] += f" {weather}" + (f" 金币+{gold}%" if gold else "")
            if gold:
                scores[group] = [weather, gold]
        except Exception:
            results[group] += " 识别失败"
    return scores


def refresh_groups(call, uid, bot, storage, deadline, extra_groups=""):
    # 6.1.0 的 get_group_list 有缓存时不主动更新。群号 0 不会命中，
    # get_group_info 会触发 QQ 重拉列表并等待约 2 秒，无发消息操作。
    try:
        call("get_group_info", group_id=0, no_cache=False)
    except ValueError as exc:
        if str(exc) != "get_group_info":
            raise
    rows = call("get_group_list", no_cache=True)
    if not isinstance(rows, list) or not rows:
        raise ValueError("empty group list")
    ids = list(dict.fromkeys(str(g["group_id"]) for g in rows
                            if str(g.get("group_id", "")).isdigit() and int(g["group_id"]) > 0))
    if not ids or str(call("get_login_info")["user_id"]) != uid:
        raise ValueError("group list or account changed")
    listed = len(ids)
    extras = list(dict.fromkeys(g for g in re.split(r"[,，、;；\s]+", extra_groups)
                                if re.fullmatch(r"[1-9][0-9]{4,11}", g) and g not in ids))
    ids = extras + ids
    path = Path(storage) / f"pond_groups_{uid}_{bot}.json"
    try:
        previous = set(json.loads(path.read_text("utf8"))["groups"])
    except (OSError, ValueError, TypeError, KeyError):
        previous = None
    groups, skipped = [], 0
    # 新群优先核实。历史快照仅用于比较，不能作为发送依据。
    for pos, group in enumerate(sorted(ids, key=lambda g: g in (previous or ()))):
        if time.monotonic() >= deadline:
            skipped += len(ids) - pos
            break
        try:
            for who in (uid, bot):
                m = call("get_group_member_info", group_id=int(group), user_id=int(who), no_cache=True)
                if str(m.get("user_id")) != who or str(m.get("group_id")) != group:
                    raise ValueError("not a member")
            groups.append(group)
        except Exception:
            skipped += 1
    current = set(groups)
    note = f"群列表 {listed} 个，补查 {len(extras)} 个，可查 {len(groups)} 个，跳过 {skipped} 个"
    pending = [g for g in extras if g not in current]
    if pending:
        note += " · 补查未核实 " + "、".join(pending)
    if not groups:
        return [], note + "，保留上次记录"
    if previous is not None:
        for label, diff in (("新增", current-previous), ("本轮未列入", previous-current)):
            if diff:
                note += f" · {label} {len(diff)} 个 " + "、".join(sorted(diff)[:6])
    path.parent.mkdir(exist_ok=True, parents=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps({"groups": sorted(groups), "time": int(time.time())}), "utf8")
    temp.replace(path)
    return groups, note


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
    cfg = ctx["settings"]
    if ctx["event"] == "on_start":
        if ctx.get("debug") or not (cfg.get("install_patch") or cfg.get("restore_patch")) or not ctx["job"].get("install_patch"):
            return {}
        try:
            from host.install import install_for_plugin
            status = install_for_plugin(ctx)
        except (ValueError, RuntimeError) as exc:
            status = "切群补丁未变更：" + str(exc)[:100]
        except Exception as exc:
            status = "切群补丁安装失败，请检查目录权限和备份：" + type(exc).__name__
        return {"panel": status, "log": status}
    uid, bot = str(ctx["uid"]), cfg["bot"].strip()
    if ctx.get("debug") or not cfg["enabled_all"] or not bot.isdigit() or not uid.isdigit():
        return {"panel": "未授权全群查询或账号设置无效。"}
    mobile = ctx.get("platform") == "android"
    port = account_port(ctx)
    call = client(port)
    try:
        online = str(call("get_login_info")["user_id"])
    except Exception:
        return {"panel": f"无法连接本机锚端口 {port}，请检查账号在线状态和端口。"}
    if online != uid:
        return {"panel": "OneBot 登录账号与插件授权账号不同，已停止。"}
    finish = time.monotonic() + 108
    if ctx["event"] == "on_schedule":
        time.sleep(max(0, 5 - (time.time()+28800) % 86400))
    try:
        groups, refresh_note = refresh_groups(call, uid, bot, ctx["storage"], finish-40,
                                             cfg.get("extra_groups", ""))
    except Exception as exc:
        return {"panel": "群列表刷新失败，本轮不发送 " + type(exc).__name__, "log": "群列表刷新失败"}
    output = Path(ctx["storage"]) / "reports"
    output.mkdir(exist_ok=True, parents=True)
    count = len(groups)
    day = ctx["job"]["day"]
    results = query(call, uid, bot, groups, cfg["window"], output, day, finish-(28 if mobile else 20))
    ok = sum(x.startswith("已保存") for x in results.values())
    title = refresh_note + f"\n鱼塘图 {ok}/{count} 群"
    try:
        scores = rank_images(output, day, results, finish+4, mobile) if ok else {}
    except Exception as exc:
        title += " OCR 不可用 " + type(exc).__name__
        scores = {}
    if scores:
        best = max(scores, key=lambda g: (scores[g][0]=="宝涡", scores[g][1], -int(g)))
        title += f" 推荐 {best} {scores[best][0]} +{scores[best][1]}%"
    else:
        title += " 未识别出金币提升"
    if cfg["auto_switch"] and not ctx["job"].get("host_ready"):
        title += "（仅推荐）"
    return {"panel": "\n".join([title] + [f"{g}  {v}" for g,v in results.items()])[:1000],
            "log": title, "result": {"saved": ok, "scores": scores, "day": day}}
