"""Four procedurally drawn themes. System fonts only."""
from PIL import Image, ImageDraw, ImageFont
from math import sin, cos, pi
from collections import Counter
from functools import lru_cache
from random import Random

THEMES = ["落日海湾","月下锦鲤","像素渔场","深海声呐"]


@lru_cache(maxsize=80)
def font(size, face):
    for f in [face, "msyh.ttc", "/system/fonts/NotoSansCJK-Regular.ttc",
              "/system/fonts/NotoSansSC-Regular.otf","/system/fonts/NotoSansCJK-VF.ttc"]:
        try:
            return ImageFont.truetype(f,size)
        except OSError:
            pass
    raise OSError("Chinese font required")


def render(path,style,title,name,start,end,fish,gold,xp):
    i = THEMES.index(style)
    bg,ink,accent,muted = [
        ("#fff1d9","#482033","#c53923","#90543d"),
        ("#f3eedf","#1b403b","#ad3827","#547168"),
        ("#192148","#fff7da","#ffcf54","#9ee4e1"),
        ("#041d2a","#e6fcff","#6dffd6","#83b7c4")][i]
    im = Image.new("RGB",(900,1320),bg)
    d = ImageDraw.Draw(im)
    r = Random(48)
    def text(x,y,s,size,color=ink,anchor="lm",width=800,bold=False):
        face = "simkai.ttf" if i==1 else ("msyhbd.ttc" if bold else "msyh.ttc")
        while size>12 and d.textlength(str(s),font=font(size,face))>width:
            size-=2
        d.text((x,y),str(s),font=font(size,face),fill=color,anchor=anchor)
    def circle(x,y,a,c):
        d.ellipse((x-a,y-a,x+a,y+a),fill=c)
    def ridge(y,h,c,step):
        pts=[(x,y-r.randint(0,h)) for x in range(-step,901+step,step)]
        d.polygon(pts+[(1000,y+20),(-100,y+20)],fill=c)
    def swimmer(x,y,k,a,c,fin,spots=False):
        def xy(u,v):
            return (x+k*(u*cos(a)-v*sin(a)),y+k*(v*cos(a)+u*sin(a)))
        def poly(col,*pts):
            d.polygon([xy(*p) for p in pts],fill=col)
        poly(fin,(-80,0),(-138,-46),(-119,1),(-145,43))
        poly(fin,(20,0),(-23,-67),(-34,-26))
        poly(fin,(36,14),(-6,56),(-18,12))
        poly(c,(-94,0),(-30,-30),(25,-36),(66,-23),(87,-5),(91,4),(53,26),(12,34),(-29,25))
        if spots:
            for u,v,b in [(50,-8,16),(8,10,19),(-29,-5,14),(-53,6,7),(12,-20,8)]:
                circle(*xy(u,v),k*b,"#e24729")
        circle(*xy(63,-9),6*k,fin)
        circle(*xy(63,-9),3*k,"#132632")
    if i==0:
        for y in range(470):
            d.line((0,y,900,y),fill=(255,113+y//4,72+y//6))
        circle(670,257,151,"#ffefac")
        ridge(353,105,"#f89262",68)
        ridge(380,88,"#bc4c48",90)
        d.rectangle((0,380,900,580),fill="#e45834")
        for j in range(160):
            y=r.randrange(380,580)
            x=r.gauss(666,75)
            d.line((x-36,y,x+36,y),fill="#ffc56b",width=r.randrange(1,6))
        for j in range(12):
            x,y=r.randrange(420,810),r.randrange(98,275)
            d.line((x-12,y-5,x,y,x+9,y-7),fill=ink,width=3)
        d.polygon([(170,428),(375,428),(340,459),(210,459)],fill=ink)
        d.polygon([(282,267),(282,418),(185,418)],fill=bg)
        d.polygon([(291,296),(291,418),(358,418)],fill=ink)
        for j,c in enumerate(["#912d3d",ink,bg]):
            d.polygon([(x,497+38*j+23*sin(x/86+j*2)) for x in range(0,905,4)]+[(900,600),(0,600)],fill=c)
        text(54,77,"F I S H I N G    /    0 1",22,bold=True)
        text(48,169,title,92,bold=True)
    if i==1:
        for j in range(22000):
            d.point((r.randrange(900),r.randrange(1320)),fill=r.choice(["#e3daca","#fff9e6"]))
        circle(572,285,232,"#194d4d")
        for j in range(6):
            b=78+j*30
            d.arc((572-b,285-b,572+b,285+b),20+j*35,180+j*35,fill="#53817b",width=2)
        circle(653,150,60,"#f5d99a")
        swimmer(527,224,1.36,-.65,"#fff6d8","#e9ae61",True)
        swimmer(642,382,1.03,2.84,"#ed5f38","#ffa85c")
        for j in range(26):
            x,y=r.randrange(260,843),r.randrange(80,515)
            d.ellipse((x,y,x+13,y+6),"#d5ab64")
        for j,ch in enumerate(title):
            text(150,111+j*102,ch,100,anchor="mm")
        d.rectangle((231,349,281,449),fill=accent)
        text(256,373,"鱼",36,bg,"mm")
        text(256,422,"录",36,bg,"mm")
    if i==2:
        d.rectangle((0,0,899,525),"#403879")
        for j in range(100):
            x,y=r.randrange(112)*8,r.randrange(48)*8
            d.rectangle((x,y,x+5,y+5),"#ffe9b3")
        for j in range(-10,11):
            w=int((110-j*j)**.5)*10
            d.rectangle((662-w,247+j*10,662+w,256+j*10),"#ffcc67")
        for j,c in enumerate(["#cc66a0","#65519b","#242e60"]):
            for x in range(0,900,18):
                y=round(310+j*45+35*sin(x/75+j*5)+r.randint(-8,8),-1)
                d.rectangle((x,y,x+18,530),c)
        d.rectangle((0,433,899,537),"#3479a0")
        for j in range(90):
            x,y=r.randrange(90)*10,r.randrange(43,53)*10
            d.rectangle((x,y,x+24,y+5),"#82d5c8")
        for j,row in enumerate(["      3333   ","3   3111113  ","33 311221113 ","3331222213133","3331222221113","33 311111113 ","3   3333333  "]):
            for k,v in enumerate(row):
                if v!=" ":
                    x,y=206+17*k,265+17*j
                    d.rectangle((x,y,x+16,y+16),[ink,accent,"#ff8061",bg][int(v)])
        text(58,77,"PLAYER  01    +    FISHING  LOG",25,accent,bold=True)
        text(61,174,title,88,bg,bold=True)
        text(54,166,title,88,bold=True)
    if i==3:
        for x in range(0,900,36):
            d.line((x,0,x,540),"#103441")
        for y in range(0,540,36):
            d.line((0,y,900,y),"#103441")
        for b in range(45,265,45):
            d.ellipse((637-b,277-b,637+b,277+b),outline="#28747a",width=2)
        for j in range(120):
            a=j*pi/60
            d.line((637+240*cos(a),277+240*sin(a),637+250*cos(a),277+250*sin(a)),accent,width=2)
        for j in range(50):
            a=-j*.014
            d.line((637,277,637+221*cos(a),277+221*sin(a)),(26,70+2*j,81+2*j),width=4)
        for x,y,k in [(609,245,.68),(737,211,.32),(716,324,.53),(541,378,.29)]:
            swimmer(x,y,k,-.25,accent,"#1b9491")
        text(52,105,"SONAR   /   04",26,accent,bold=True)
        text(48,204,title[:2],96,bold=True)
        text(48,320,title[2:],96,bold=True)
        text(55,438,"●   SCAN COMPLETE",22,muted)
    date = start.strftime("%Y.%m.%d") if start.date()==end.date() else start.strftime("%m.%d %H:%M")+" – "+end.strftime("%m.%d %H:%M")
    text(58,624,name,38,width=390,bold=True)
    text(842,624,date,26,muted,"rm",363)
    def rule(y):
        d.line((56,y,844,y),fill=muted,width=2)
    rule(674)
    for j,(label,num) in enumerate([("鱼获 / 条",len(fish)),("获得金币",gold),("获得经验",xp)]):
        x=58+267*j
        text(x,729,label,26,muted)
        text(x,801,f"{num:,}",60,accent if j==0 else ink,width=244,bold=True)
    rule(866)
    best=max(fish,key=lambda f:f[2])
    text(57,923,"最多鱼获",27,muted)
    text(57,997,best[0],54,width=450,bold=True)
    text(840,990,best[1]+"   "+str(best[2])+" 条",37,accent,"rm",319,True)
    counts=Counter(f[0] for f in fish)
    text(57,1090,"鱼种  /  "+str(len(counts)),26,muted)
    text(58,1150,"    ".join(n+" ×"+str(v) for n,v in counts.most_common(3)),34,width=781,bold=True)
    rule(1218)
    text(58,1262,"FISHDROID    /    "+style,22,muted)
    text(842,1262,"仅统计已识别鱼获",22,muted,"rm")
    im.save(path)

