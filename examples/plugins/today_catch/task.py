"""Private local ledger. No protocol connection, image storage or network calls."""
import re
import sqlite3
import time
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path
from contextlib import closing

ZONE = timezone(timedelta(hours=8))
GRADES = ("普通","罕见","稀有","珍贵","史诗","传说","神话")
GRADE = re.compile("|".join(GRADES))


def clean(s):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", s)).strip("@【】[]:：")


def parse(c):
    data = c["data"]
    lines = [clean(b["text"]) for b in data["boxes"] if b.get("text")]
    owners = set()
    nicknames = set()
    for uid in data["targets"]:
        p = c["profiles"].get(uid)
        if not p:
            continue
        opt = p["settings"]
        name = opt["nickname"].strip() or p["cards"].get(data["group"]) or p["nickname"]
        names = {clean(n) for n in [name, *re.split("[,，]", opt["aliases"])]} - {""}
        nicknames.update(names)
        if names.intersection(lines):
            owners.add(uid)
    if len(owners) != 1:
        return "未匹配到唯一游戏昵称，请核对账号设置"
    text = "".join(lines)
    if any(s in text for s in ("钓鱼记录","鱼获周报","今日鱼获","鱼类图鉴","逃走了","脱钩了")):
        return "跳过历史记录或脱钩提示"
    if not re.search("获得(金币|经验|灵视|业力)", text):
        return "缺少结算奖励，未计入"
    fish = []
    start = 0
    for i, line in enumerate(lines):
        if "评分" not in line:
            continue
        score = re.search(r"评分[:+]?(\d{1,7})(?!\d)", line + (lines[i+1] if i+1 < len(lines) and line.endswith(("评分","评分:")) else ""))
        title = [v for v in lines[max(start,i-3):i] if v not in nicknames] + [line.split("评分")[0]]
        start = i + 1
        grade = GRADE.search("".join(title))
        if not grade or not score:
            continue
        for token in reversed(title):
            name = GRADE.sub("", token).strip("·【】[]()「」|:★")
            if re.fullmatch(r"[\u3400-\u9fffA-Za-z·]{1,16}", name) and not re.search("获得|剩余|等级|经验|评分|金币", name):
                fish.append((name, grade.group(), int(score[1])))
                break
    if not fish or len(fish) != text.count("评分"):
        return "未读全鱼名、品质和评分，未计入"
    def amount(label):
        return sum(int(v.replace(",", "")) for v in re.findall("获得"+label+r"[:+]?(\d+(?:,\d{3})*)", text))
    return owners.pop(), fish, amount("金币"), amount("经验")


def _original_run(c):
    home = Path(c["storage"])
    with closing(sqlite3.connect(home/"catch.sqlite3")) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS catches(uid TEXT, hash TEXT, ts REAL, gold INTEGER, xp INTEGER, PRIMARY KEY(uid,hash))")
        db.execute("CREATE TABLE IF NOT EXISTS fish(uid TEXT, hash TEXT, name TEXT, grade TEXT, score INTEGER)")
        db.execute("CREATE INDEX IF NOT EXISTS fish_id ON fish(uid,hash)")
        db.execute("CREATE TABLE IF NOT EXISTS sent(uid TEXT, period INTEGER, PRIMARY KEY(uid,period))")
        if c["job"]["kind"] == "record":
            result = parse(c)
            if isinstance(result, str):
                return {"log":result, "panel":result}
            uid, fish, gold, xp = result
            d = c["data"]
            if not db.execute("INSERT OR IGNORE INTO catches VALUES(?,?,?,?,?)",
                              (uid,d["sha256"],d["timestamp"],gold,xp)).rowcount:
                return {"log":"重复图片已跳过"}
            db.executemany("INSERT INTO fish VALUES(?,?,?,?,?)", [(uid,d["sha256"],*f) for f in fish])
            c["_digest_changed"] = [uid]
            msg = f"尾号 {uid[-4:]} · 新增 {len(fish)} 条 · 金币 {gold}"
            return {"log":msg,"panel":msg}
        return report(c, db, home)


def report(c, db, home):
    from artwork import render
    now = datetime.fromtimestamp(c["time"], ZONE)
    midnight = now.replace(hour=0,minute=0,second=0,microsecond=0)
    kind = c["job"]["kind"]
    title = {"today":"今日鱼获","yesterday":"昨日鱼获","week":"鱼获周报","daily":"鱼获日报"}[kind]
    start, end = midnight, now
    if kind == "week":
        start -= timedelta(days=6)
    elif kind == "yesterday":
        start, end = midnight-timedelta(days=1), midnight
    elif kind == "daily":
        period = c["job"]["hour"]
        end = datetime.fromtimestamp((period-8)*3600, ZONE)
        start = end-timedelta(days=1)
    folder = home/"reports"
    folder.mkdir(exist_ok=True)
    for f in folder.glob("catch_*.png"):
        if time.time()-f.stat().st_mtime > 86400*c["settings"]["keep_days"]:
            f.unlink(missing_ok=True)
    deliveries, notes = [], []
    for uid,p in c["profiles"].items():
        opt = p["settings"]
        if kind == "daily":
            if not opt["daily"] or opt["hour"] != end.hour or db.execute("SELECT 1 FROM sent WHERE uid=? AND period=?",(uid,period)).fetchone():
                continue
        elif uid != c["uid"]:
            continue
        reply = c["event"]=="on_command" and opt["reply_image"]
        args = uid,start.timestamp(),end.timestamp()
        fish = db.execute("SELECT name,grade,score FROM fish JOIN catches USING(uid,hash) WHERE uid=? AND ts>=? AND ts<? ORDER BY score DESC",args).fetchall()
        if not fish:
            notes.append(uid[-4:]+" · 暂无已识别的结算图，请核对游戏昵称")
            if reply:
                deliveries.append(dict(to="reply",text=title+"暂无记录，仅统计启用后成功识别的结算图。"))
            continue
        gold,xp = db.execute("SELECT SUM(gold),SUM(xp) FROM catches WHERE uid=? AND ts>=? AND ts<?",args).fetchone()
        style = c["job"].get("style") or opt["style"]
        name = opt["nickname"].strip() or p["nickname"] or uid[-4:]
        path = folder/f"catch_{time.time_ns()}_{uid[-4:]}.png"
        if style.startswith("原版"):
            from classic.poster import save
            from classic.fish_stats import ReportSummary, FishAggregate
            from collections import Counter
            counts = Counter((n,g) for n,g,_ in fish)
            info = ReportSummary(start,end,fish=[FishAggregate(n,g,None,k) for (n,g),k in counts.items()],
                                 coins_earned=gold,experience_earned=xp)
            save(info,path,title,name,style)
        else:
            render(path,style,title,name,start,end,fish,gold,xp)
        notes.append(f"{name} · {style} · {len(fish)} 条 · 金币 {gold}")
        if reply:
            deliveries.append(dict(to="reply", image=path.name))
        if kind=="daily" and opt["push"] and db.execute("INSERT OR IGNORE INTO sent VALUES(?,?)",(uid,period)).rowcount:
            deliveries.append(dict(to="admins",uid=uid,image=path.name))
    text = "\n".join(notes)
    return dict(log=text,panel=text,deliver=deliveries)


def _digest_counts(path, uid, days):
    from contextlib import closing
    from datetime import datetime, timedelta, timezone
    import sqlite3
    DAY = timedelta(days=1)
    if not path.is_file():
        return {}
    start = datetime.combine(min(days), datetime.min.time()).timestamp()
    end = datetime.combine(max(days)+DAY, datetime.min.time()).timestamp()
    # Group locally by device day. Full stores ISO China time, Lite stores epoch seconds.
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro", uri=True, timeout=0.25)) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("PRAGMA trusted_schema=OFF")
        cursor = db.execute("""
            SELECT date(ts,'unixepoch','localtime'), COUNT(*), SUM(CASE WHEN grade='神话' THEN 1 ELSE 0 END)
            FROM fish JOIN catches USING(uid,hash)
            WHERE uid=? AND ts>=? AND ts<? GROUP BY 1
        """, (uid,start,end))
        return {day:[total,myth] for day,total,myth in cursor}


def _export_digest(c, targets):
    """Publish only daily [fish, myth] totals, never raw cards or identities."""
    import json
    import os
    from datetime import date, timedelta
    home = Path(c["storage"])
    today = date.fromtimestamp(c["time"])
    days = [today-timedelta(days=i) for i in range(14)]
    failure = {}
    for uid in targets:
        if uid not in c["profiles"] or not re.fullmatch("[0-9]+", uid):
            continue
        try:
            source = home / "catch.sqlite3"
            totals = _digest_counts(source, uid, days)
            folder = home / "digest-v1"
            folder.mkdir(exist_ok=True)
            dest = folder / (uid + ".json")
            temp = dest.with_suffix(".tmp")
            payload = dict(version=1, updated=int(c["time"]), days=totals)
            temp.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf8")
            os.replace(temp, dest)
        except Exception as exc:
            # An optional export must not roll back a catch or suppress a poster.
            failure = {"log":"简报共享更新失败 " + type(exc).__name__}
    return failure


def run(c):
    sync = c["job"].get("kind") == "digest_sync"
    result = {} if sync else _original_run(c)
    if not c.get("debug"):
        targets = c["profiles"] if sync else c.get("_digest_changed", ())
        if targets:
            note = _export_digest(c, targets)
            if note:
                result["log"] = (result.get("log","") + " " + note["log"]).strip()
    return result
