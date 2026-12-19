# 今日鱼获·完整版 1.2.6

[下载签名 ZIP](https://raw.githubusercontent.com/hyahua/fishdroid-plugins/main/examples/plugins/fish_report.zip) · [查看轻量版](../today_catch/) · [主程序 6.0.x 下载 1.2.2](https://raw.githubusercontent.com/hyahua/fishdroid-plugins/e1912fea2085b3225a66566f2e4882212909b0cd/examples/plugins/fish_report.zip)

**需要 FishDroid 6.1.0 或更高版本。** Android 和 Linux 复用本体共享 OCR，避免插件在后台逐张加载 ONNX 模型及反复重试。Windows 继续使用插件独立识别结果入库。升级保留同一插件的历史数据和显式保存的回图设置，旧版漏识别的图片不会自动补录。

## 1.2.6 跨平台海报和全群查询

六款海报和空记录卡片均使用随包提供的常规、粗体两套中文字体。手机无需另装系统字体。长图和宽图优先保留全彩 PNG，超过 8 MiB 时再缩减色数。数据量不同会改变海报高度，聊天客户端按屏幕缩放后的字号也会受影响。

### 手机只能在群 A、B 回复时

1. 更新签名 ZIP，确认账号已授权，使用增强模式，开启「查询后在原群回复图片」。
2. 主程序 6.1.0 内置锚用户在插件**全局设置**里选择 **「安装并允许全群回复」** 并保存启用。此项会在本地备份并修改本体。即使之前勾了「仅下列群」，也允许管理员和账号本人在该账号所在的其他群查询。请保持此选项。其他插件、群发及群 B 收竿到抛竿的识别范围不变。海报会被指令所在群的成员看到。
3. 确认插件日志显示安装成功。待收竿后，Android 停止服务并重新启动，Windows 重启主程序。若账号连接常驻，再重启相应账号的内置锚。刷新网页无法加载修改。
4. 在插件面板手动生成一次报告，查看全群模块是否已加载和已更新的锚文件数。若数量不足，重启对应账号的锚再查看。群内可发 `/今日鱼获`。兼容半角和全角斜杠。

默认「保持现状」不会安装或还原补丁。旧选项「备份并安装」继续遵守显式群白名单。通过「还原备份」保存启用、确认日志并重启可撤回适配，随后改回「保持现状」。升级 1.2.5 已安装的适配会沿用原始备份。手工修改和更新本体前先核对本机备份，停用插件不会自动还原。

适配只接受已知 6.1.0 版本，支持 Windows、Android 手机和模拟器内置锚。使用自动查鱼塘时先安装其切群补丁，再安装本适配。其他版本和外接协议仍可在原群使用插件。内置锚发送图片优先使用 QQ 媒体目录，再使用账号缓存，失败时不发送占位文字。

校验并更新的文件包括 `app/commands.py`、`app/plugins_530.py`、`anchor-runtime/anchor/onebot.cjs` 和 `config/all_group_commands.json` 的鱼获条目。备份位于 `fish_report_backup/`。未知文件版本停止安装。旧版下载 [1.2.5](https://raw.githubusercontent.com/hyahua/fishdroid-plugins/9af2e5bddc506bb62040c9d3f892a27a20b8bb62/examples/plugins/fish_report.zip)。

## 安装与升级

1. 先停用轻量版，从市场安装完整版或直接导入上方 ZIP。两个版本使用各自的数据库，切换不会自动导入历史。
2. 选择账号和群 B，确认游戏昵称和图片识别开关，启用增强模式并保存。群 B 直接使用主程序配置，旧版群号字段仅用于保留设置。
3. 需要自动填写昵称时，另授权群 A，点击「自动对应」并确认。主程序会向游戏机器人查询钓鱼记录，插件只填空白昵称，请核对结果。
4. 主程序成功收竿并收到结算图后，由账号本人或管理员在授权群（启用全群适配后也可以在其他群）发送 `/今日鱼获`。新装默认回图，关闭回图后可从插件面板查看。定时日报和私聊推送默认关闭。

旧版可下载 [1.2.4 签名 ZIP](https://raw.githubusercontent.com/hyahua/fishdroid-plugins/7826d27c5506eaef887c96aa8d8fcdbd44af2c97/examples/plugins/fish_report.zip)。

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

需要 Pillow、NumPy、OpenCV 及可用 OCR。Catch Sans SC 由 [Noto Sans SC](https://github.com/notofonts/noto-cjk) 制作，静态字重 450 和 750，保留基本汉字、通用中西文标点和常用符号。两款字体和 [SIL OFL 1.1 许可](resources/OFL.txt) 随签名包分发。

道具图标来自 [Icons8 Doodle](https://icons8.com)，详见 [授权说明](https://icons8.com/license) 和 resources/assets/item_icons/manifest.json。原版装饰素材来自 Pixabay 与 Openclipart，编号见图片文件名。

## 指令与样式

- 设置「海报样式」，或发送 `/今日鱼获 5` 临时指定。0 原版自动，1 落日海湾，2 月下锦鲤，3 像素渔场，4 深海声呐，5 原版长图，6 原版收藏宽图。
- 支持 `/鱼获`、`/鱼获统计`、`/昨日鱼获`、`/鱼获周报`。今日鱼获、昨日鱼获、鱼获周报也支持省略斜杠，新样式展示数量最多的鱼种。
- 安装包包含运行所需图标。请直接使用签名 ZIP，源码目录仅展示代码、清单和说明。主程序 6.1.0 起可从插件市场安装本版。

两个版本都保留原版海报。同一账号请只启用其中一个版本。旧主程序用户可以[下载 1.1.1](https://raw.githubusercontent.com/hyahua/fishdroid-plugins/de73240768bad3173be998305d3859b6fe875329/examples/plugins/fish_report.zip)。

[下载 1.2.0](https://raw.githubusercontent.com/hyahua/fishdroid-plugins/5ab6dc55eb13d89f9b06f0a73f3cf9ae963f2b75/examples/plugins/fish_report.zip)
