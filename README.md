# FishDroid 插件仓库

这里提供 [FishDroid](https://github.com/hyahua/fishdroid) 的签名插件、示例源码和[开发指南](docs/插件开发指南.md)。除单独注明的平台限制外，PC 和安卓共用插件包。

| 插件源码 | 最低主程序版本 | 用法 | 安装包 |
| --- | --- | --- | --- |
| [自动商店](examples/plugins/auto_shop/) | 6.1.2 · Android / Windows | 1.0.0 · 零点共享货架，各账号按白名单优先买便宜商品，购后统一刷新道具 | [下载签名包](https://raw.githubusercontent.com/hyahua/fishdroid-plugins/main/examples/plugins/auto_shop.zip) |
| [更好的道具](examples/plugins/better_items/) | 6.1.0 · Android / Windows | 1.3.0 · 兼容 6.1.0 至 6.3.0，支持忘机追加编织和双生、归元联动、单药溢出、模式和保留数量 | [下载签名包](https://raw.githubusercontent.com/hyahua/fishdroid-plugins/main/examples/plugins/better_items.zip) |
| [自动查鱼塘](examples/plugins/auto_pond/) | 6.4.0 · Android / Windows | 1.4.0 · 卡片独立查塘，手动和定时共用自动选号、补查、切群及私信统计。安装时确认适配，重启后启用 | [下载签名包](https://raw.githubusercontent.com/hyahua/fishdroid-plugins/main/examples/plugins/auto_pond.zip) |
| [自动查鱼塘 · 旧版补丁](docs/auto_pond-6.3.0.md) | 仅 6.3.0 · Android / Windows | 1.1.0 · 仅搭配 [1.3.0 原始签名包](https://raw.githubusercontent.com/hyahua/fishdroid-plugins/d9db4a9bde2a7cf95fc7049044d42cc2b5cad5c6/examples/plugins/auto_pond.zip) 使用 | [下载旧版补丁](https://raw.githubusercontent.com/hyahua/fishdroid-plugins/main/examples/plugins/pond_fix630.zip) |
| [今日鱼获·完整版](examples/plugins/fish_report/) | 6.4.0 | 1.3.0 · 鱼获统计卡片、稀有度图表、七种海报样式与多账号查询 | [下载完整版](https://raw.githubusercontent.com/hyahua/fishdroid-plugins/main/examples/plugins/fish_report.zip) |
| [今日鱼获·轻量版](examples/plugins/today_catch/) | 6.0.0 | 共享 OCR、六款海报、定时日报 | [下载 ZIP](https://raw.githubusercontent.com/hyahua/fishdroid-plugins/main/examples/plugins/today_catch.zip) |
| [诗词献祭](examples/plugins/poetry_offering/) | 6.4.0 | 1.2.0 · 内置 300 句，支持自定义词库与排除项，跨账号共用，零点刷新 | [下载 ZIP](https://raw.githubusercontent.com/hyahua/fishdroid-plugins/main/examples/plugins/poetry_offering.zip) |
| [抛收竿策略示例](examples/plugins/strategy_demo/) | 6.0.0 | 直接收竿、短延时、普通竿、替换倒转和动态超时 | [下载 ZIP](https://raw.githubusercontent.com/hyahua/fishdroid-plugins/main/examples/plugins/strategy_demo.zip) |
| [钓鱼简报](examples/plugins/daily_board/) | 5.32.0 | 发送 `/简报` 或 `钓鱼简报`，在总览查看收益合计 | [下载 ZIP](https://raw.githubusercontent.com/hyahua/fishdroid-plugins/main/examples/plugins/daily_board.zip) |
| [问候指令](examples/plugins/hello_fish/) | 5.30.0 | 配置回复文字，发送 `/问好` 测试 | [下载 ZIP](https://raw.githubusercontent.com/hyahua/fishdroid-plugins/main/examples/plugins/hello_fish.zip) |
| [今日收益合计](examples/plugins/income_sum/) | 5.30.0 | 每分钟在插件日志显示授权账号的收益合计 | [下载 ZIP](https://raw.githubusercontent.com/hyahua/fishdroid-plugins/main/examples/plugins/income_sum.zip) |
| [道具计划预览](examples/plugins/item_preview/) | 5.30.0 | 查看普通道具计划，默认只记录。开启跳过 25 会更改计划 | [下载 ZIP](https://raw.githubusercontent.com/hyahua/fishdroid-plugins/main/examples/plugins/item_preview.zip) |

**今日鱼获·完整版 1.3.0** 在 6.4.0 插件中心授权账号、以增强模式保存后，点「查看鱼获」选择账号执行本地查询。插件启动时自动从本体献祭簿补录北京时间今天的精灵和幽影，重复启动只补缺失记录，不会自动发图。请开启本体献祭记录。发送 `/今日鱼获 @s` 查当前账号，`/今日鱼获 @a` 为每个有权限的账号分别生成一张海报，`/昨日鱼获 123456789` 按 QQ 号查昨天。结算图识别仍限群 B 收竿到下次抛竿。

完整版使用主程序原生接口，不再修改本体或内置锚。跨群查询默认关闭，升级后请按需开启「允许跨群查询」，账号群范围须为继承。仅本人和管理员可查询，海报在原群可见。支持查询黑名单。[设置与排查](examples/plugins/fish_report/) · [6.1.0 至 6.3.x 下载旧版 1.2.10](https://raw.githubusercontent.com/hyahua/fishdroid-plugins/12a1b5629754e46ce112368e33ef861e3d209f84/examples/plugins/fish_report.zip) · [6.0.x 用户下载 1.2.2](https://raw.githubusercontent.com/hyahua/fishdroid-plugins/e1912fea2085b3225a66566f2e4882212909b0cd/examples/plugins/fish_report.zip)

两版均支持自动对应昵称。升级后请确认账号、群授权和回图开关，再保存启用。

## 今日鱼获 · 海报预览

两个版本都提供六款海报，只能启用其中一个。切换版本前请先停用另一版。两版数据库独立。完整版使用 [Icons8](https://icons8.com) 道具图标。

| 5 · 原版长图 | 6 · 原版收藏宽图 |
| --- | --- |
| ![原版长图](previews/classic5.png) | ![原版收藏宽图](previews/classic6.png) |

![落日海湾、月下锦鲤、像素渔场、深海声呐，示例数据](previews/today_catch.png)

在插件设置中选择样式，或发送「今日鱼获 2」临时切换。查看[使用说明](examples/plugins/today_catch/)。

## 更好的道具 · 手机与电脑安装

在插件市场刷新目录并安装「更好的道具」。支持安装任务的控制台会在确认后执行补丁，文件有变化时等各账号收竿后自动重启并刷新。随后选择账号，允许群 A，使用忘机或归元的追加功能时还要允许群 B，选择接管并保存启用。

已发布的 6.1.0 旧核心会在首次启用时补装。Windows 尝试通过本机接口重启，未成功时需手动重启。旧 Android 需在 FishDroid 停止再启动服务。刷新默认控制台，在「账号列表 → 道具管理」设置。手机窄屏会按道具显示卡片。

**旧版升级**　6.2 和 6.3 使用主程序内置适配加载旧版时，可直接更新并确认补丁。如果已从 6.1.0 或 6.1.1 云更新到 6.1.2 正式版，安装 1.3.0 时会核验并迁移遗留的 1.2.3 补丁。若还在使用旧主程序且补丁生效，请先卸载插件并重启服务，再升级主程序和安装市场版。道具设置会保留。详见[安装顺序、权限与卸载说明](examples/plugins/better_items/)。

## 表格内签名插件的安装

1. 下载表格中对应的 ZIP，保留压缩包原样。
2. 打开控制台的「插件」，选择本地安装，核对签名、权限和版本。
3. 选择授权账号和群，保存后启用。首次使用可以先试问候指令。

插件能够执行 Python 代码，请只安装可信来源的包。提交问题时请删除账号、令牌和消息中的个人信息。

## 开发和分发

[插件索引](catalog.json) 列出清单、下载地址、字节数和 SHA-256 摘要。安装前还应由客户端验证包内签名。修改示例后需换用自己的插件 ID，移除失效的 manifest.sig，并按开发指南在本机核准测试。

提交新插件请附源码、权限说明、支持版本和模拟测试结果。请勿提交密钥、真实配置、聊天记录或未经授权的资源。
