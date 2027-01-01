"""One plain QQ message. Never rely on fixed-width Chinese or emoji glyphs."""
from collections import Counter


def clean(value, width=14):
    text = " ".join(str(value).split())
    text = "".join(c for c in text if c.isprintable()).replace("[CQ:", "［CQ：")
    return (text[:width-1] + "…" if len(text) > width else text) or "未命名"


def ranked(items, limit):
    ordered = sorted(items.items(), key=lambda pair: (-pair[1], pair[0]))
    output = [f"{clean(label, 10)} ×{n}" for label, n in ordered[:limit]]
    if len(ordered) > limit:
        output.append(f"另有 {len(ordered)-limit} 种")
    return "、".join(output)


def poster(info, title, name, start, end, pending=False, enabled=True):
    span = (f"{start:%m.%d}  {start:%H:%M}–{end:%H:%M}" if start.date() == end.date()
            else f"{start:%m.%d %H:%M}–{end:%m.%d %H:%M}")
    header = [f"🎣 {title} · {clean(name, 18)}", span + "  北京时间"]
    if not info.has_records:
        tip = ("结算图正在识别，请稍后再查。" if pending else
               "暂无有效结算记录。" if enabled else "暂无记录，自动识别已关闭。")
        return "\n".join([*header, "", tip])

    fish, items, events = Counter(), Counter(), Counter()
    for f in info.fish:
        fish[f.fish_name] += f.count
    for it in info.items:
        items[it.item_name] += it.quantity
    for ev in info.events:
        events[ev.event_name] += ev.count
    rows = [*header, "", f"共钓获 {info.fish_count} 条 · {len(fish)} 种鱼",
            f"金币 {info.coins_earned:+,}  ·  经验 {info.experience_earned:+,}"]
    if fish:
        rows.extend(["", "🐟 鱼获明细"])
        for label, count in sorted(fish.items(), key=lambda pair: (-pair[1], pair[0]))[:5]:
            rows.append(f"  {clean(label)} ×{count}")
        if len(fish) > 5:
            rows.append(f"  另有 {len(fish)-5} 种鱼")
        rarity = list(info.rarity_counts.items())[:7]
        for start_at in range(0, len(rarity), 3):
            rows.append("  ·  ".join(f"{clean(k, 5)} {v}" for k,v in rarity[start_at:start_at+3]))
    rows += ["", "✨ 遭遇与掉落",
             f"精灵 {info.spirit_encounters} 次  ·  幽影 {info.shadow_encounters} 次"]
    if items:
        rows.append(f"道具 {info.item_count} 件｜{ranked(items, 3)}")
    if events:
        rows.append(f"事件 {info.event_count} 次｜{ranked(events, 2)}")
    if info.review_count:
        rows.append(f"待核对 {info.review_count} 项")
    # Keep the total and encounter counts even on extremely long data.
    text = "\n".join(rows)
    if len(text) > 500:
        text = "\n".join([*rows[:5], "", f"精灵 {info.spirit_encounters} 次  ·  幽影 {info.shadow_encounters} 次",
                          f"道具 {info.item_count} 件  ·  事件 {info.event_count} 次", "完整明细请查看图片海报。"])
    return text
