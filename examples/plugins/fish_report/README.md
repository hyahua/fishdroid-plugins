# 今日鱼获·完整版 1.2.4

[下载签名 ZIP](https://raw.githubusercontent.com/hyahua/fishdroid-plugins/main/examples/plugins/fish_report.zip) · [查看轻量版](../today_catch/) · [主程序 6.0.x 下载 1.2.2](https://raw.githubusercontent.com/hyahua/fishdroid-plugins/e1912fea2085b3225a66566f2e4882212909b0cd/examples/plugins/fish_report.zip)

**需要 FishDroid 6.1.0 或更高版本。** Android 和 Linux 复用本体共享 OCR，避免插件在后台逐张加载 ONNX 模型及反复重试。Windows 继续使用插件独立识别结果入库。升级保留同一插件的历史数据和显式保存的回图设置，旧版漏识别的图片不会自动补录。

## 安装与升级

1. 先停用轻量版，从市场安装完整版或直接导入上方 ZIP。两个版本使用各自的数据库，切换不会自动导入历史。
2. 选择账号和群 B，确认游戏昵称和图片识别开关，启用增强模式并保存。群 B 直接使用主程序配置，旧版群号字段仅用于保留设置。
3. 需要自动填写昵称时，另授权群 A，点击「自动对应」并确认。主程序会向游戏机器人查询钓鱼记录，插件只填空白昵称，请核对结果。
4. 主程序成功收竿并收到结算图后，由账号本人或管理员在授权群发送 `/今日鱼获`。新装默认回图，关闭回图后可从插件面板查看。定时日报和私聊推送默认关闭。

## 识别范围与排查

只处理本体成功收竿后到下次成功抛竿前群 B 游戏机器人发来的图片。支持自定义收竿文案，手动聊天不触发本体收竿事件。无 @ 图片按游戏昵称精确匹配，重名或归属不明时跳过。

| 现象 | 建议 |
| --- | --- |
| 一直没有收图提示 | 核对本体的群 B、游戏机器人、账号授权和收抛竿时间。 |
| 正在识别结算图 | 当前账号在查询时段有候选图，等待识别完成后再查。 |
| 共享 OCR 未返回文字 | 查看主程序 OCR 日志。共享识别仍依赖本体的 OCR 环境。 |
| 昵称未精确匹配 | 核对卡片上的昵称和插件别名。小字或超长图可能漏识别。 |
| 跨日后无记录 | 按北京时间统计，使用 `/昨日鱼获` 查询前一天。 |

手机端将结算图缩放至宽 600 像素，在本机按图片、群、候选账号和时间匹配共享识别结果。处理后删除临时副本，保留统计与裁图。超时副本在 5 分钟后的清理任务中删除，暂存超过 48 MiB 时优先清理最早的副本。

## 依赖与素材

需要 Pillow、NumPy、OpenCV 及可用 OCR。备用字体 [ZCOOL XiaoWei](https://github.com/google/fonts/tree/main/ofl/zcoolxiaowei) 及[许可](resources/OFL.txt)随签名包分发。

道具图标来自 [Icons8 Doodle](https://icons8.com)，详见 [授权说明](https://icons8.com/license) 和 resources/assets/item_icons/manifest.json。原版装饰素材来自 Pixabay 与 Openclipart，编号见图片文件名。

## 指令与样式

- 设置「海报样式」，或发送 `/今日鱼获 5` 临时指定。0 原版自动，1 落日海湾，2 月下锦鲤，3 像素渔场，4 深海声呐，5 原版长图，6 原版收藏宽图。
- 支持 `/鱼获`、`/鱼获统计`、`/昨日鱼获`、`/鱼获周报`。今日鱼获、昨日鱼获、鱼获周报也支持省略斜杠，新样式展示数量最多的鱼种。
- 安装包包含运行所需图标。请直接使用签名 ZIP，源码目录仅展示代码、清单和说明。主程序 6.1.0 起可从插件市场安装本版。

两个版本都保留原版海报。同一账号请只启用其中一个版本。旧主程序用户可以[下载 1.1.1](https://raw.githubusercontent.com/hyahua/fishdroid-plugins/de73240768bad3173be998305d3859b6fe875329/examples/plugins/fish_report.zip)。

[下载 1.2.0](https://raw.githubusercontent.com/hyahua/fishdroid-plugins/5ab6dc55eb13d89f9b06f0a73f3cf9ae963f2b75/examples/plugins/fish_report.zip)
