from PIL import Image


def save(info, path, title, name, style):
    from .fish_report_q import render_heavy
    from .fish_report_v6 import render_report
    title = title + " · " + name[:10]
    # A name badge marks entries that do not have an original cropped image.
    from .fish_report_q import _font
    from PIL import ImageDraw
    import tempfile
    with tempfile.TemporaryDirectory(dir=path.parent.resolve()) as tmp:
        for j, item in enumerate(info.fish):
            if item.crop_path:
                continue
            icon = Image.new("RGB",(144,144),"#e2f5ed")
            ImageDraw.Draw(icon).text((72,72),item.fish_name[:1],font=_font(84, True),anchor="mm",fill="#24685f")
            item.crop_path = str(path.parent / tmp / f"{j}.png")
            icon.save(item.crop_path)
        draw(info,path,title,name,style,render_heavy,render_report)


def draw(info,path,title,name,style,render_heavy,render_report):
    wide = style == "原版收藏宽图" or (style == "原版自动" and info.fish_count > 150)
    image = render_report(info, title, account_name=name) if wide else render_heavy(info, title)
    image.convert("RGB").quantize(colors=256, method=Image.Quantize.MEDIANCUT,
        dither=Image.Dither.NONE).save(path, format="PNG", optimize=True)


