# FishDroid 插件仓库

这里提供 [FishDroid](https://github.com/hyahua/fishdroid) 的签名插件、示例源码和[开发指南](docs/插件开发指南.md)。8.0.4 的插件市场优先从镜像下载，失败时尝试 GitHub。Windows 和 Android 共用插件包，Linux 沿用 Android 平台标识，具体兼容性请查看各插件说明。

| 插件源码 | 最低主程序版本 | 用法 | 安装包 |
| --- | --- | --- | --- |
| [自动商店](examples/plugins/auto_shop/) | 7.0.3 · Android / Windows | 1.3.0 · 每日共享货架，固定玩家 ID，可改昵称，按余额优先补款或自动均分 | [下载签名包](https://raw.githubusercontent.com/hyahua/fishdroid-plugins/main/examples/plugins/auto_shop.zip) |
| [更好的道具](examples/plugins/better_items/) | 7.1.17 起 · Android / Windows / Linux | 2.3.1 · 全收集批量保留、护符保护、组合模式、批量补药、优先顺序和忘机归元联动 | [下载签名包](https://raw.githubusercontent.com/hyahua/fishdroid-plugins/main/examples/plugins/better_items.zip) |
| [自动查鱼塘](examples/plugins/auto_pond/) | 6.4.0 · Android / Windows | 1.4.0 · 卡片独立查塘，手动和定时共用自动选号、补查、切群及私信统计。新版使用内置切群接口，启用前核对账号和群授权 | [下载签名包](https://raw.githubusercontent.com/hyahua/fishdroid-plugins/main/examples/plugins/auto_pond.zip) |
| [自动查鱼塘 · 旧版补丁](docs/auto_pond-6.3.0.md) | 仅 6.3.0 · Android / Windows | 1.1.0 · 仅搭配 [1.3.0 原始签名包](https://raw.githubusercontent.com/hyahua/fishdroid-plugins/d9db4a9bde2a7cf95fc7049044d42cc2b5cad5c6/examples/plugins/auto_pond.zip) 使用 | [下载旧版补丁](https://raw.githubusercontent.com/hyahua/fishdroid-plugins/main/examples/plugins/pond_fix630.zip) |
| [今日鱼获·完整版](examples/plugins/fish_report/) | 8.0.2 | 1.4.1 · 默认图片、文字海报、多账号查询与游戏身份匹配 | [下载完整版](https://raw.githubusercontent.com/hyahua/fishdroid-plugins/main/examples/plugins/fish_report.zip) |
| [今日鱼获·轻量版](examples/plugins/today_catch/) | 6.0.0 | 1.2.2 · 共享 OCR、六款海报、定时日报 | [下载 ZIP](https://raw.githubusercontent.com/hyahua/fishdroid-plugins/main/examples/plugins/today_catch.zip) |
| [诗词献祭](examples/plugins/poetry_offering/) | 6.4.0 | 1.2.0 · 内置 300 句，支持自定义词库与排除项，跨账号共用，零点刷新 | [下载 ZIP](https://raw.githubusercontent.com/hyahua/fishdroid-plugins/main/examples/plugins/poetry_offering.zip) |
| [抛收竿策略示例](examples/plugins/strategy_demo/) | 6.0.0 | 直接收竿、短延时、普通竿、替换倒转和动态超时 | [下载 ZIP](https://raw.githubusercontent.com/hyahua/fishdroid-plugins/main/examples/plugins/strategy_demo.zip) |
| [钓鱼简报·日报周报](examples/plugins/angler_digest/) | 8.0.0 | 1.5.2 · 日报周报、道具补算。全服榜默认开启，公开昵称与战绩，升级需重新启用并核对设置 | [下载签名包](https://raw.githubusercontent.com/hyahua/fishdroid-plugins/main/examples/plugins/angler_digest.zip) |
| [钓鱼简报](examples/plugins/daily_board/) | 5.32.0 | 发送 `/简报` 或 `钓鱼简报`，在总览查看收益合计 | [下载 ZIP](https://raw.githubusercontent.com/hyahua/fishdroid-plugins/main/examples/plugins/daily_board.zip) |
| [问候指令](examples/plugins/hello_fish/) | 5.30.0 | 配置回复文字，发送 `/问好` 测试 | [下载 ZIP](https://raw.githubusercontent.com/hyahua/fishdroid-plugins/main/examples/plugins/hello_fish.zip) |
| [今日收益合计](examples/plugins/income_sum/) | 5.30.0 | 每分钟在插件日志显示授权账号的收益合计 | [下载 ZIP](https://raw.githubusercontent.com/hyahua/fishdroid-plugins/main/examples/plugins/income_sum.zip) |
| [道具计划预览](examples/plugins/item_preview/) | 5.30.0 | 查看普通道具计划，默认只记录。开启跳过 25 会更改计划 | [下载 ZIP](https://raw.githubusercontent.com/hyahua/fishdroid-plugins/main/examples/plugins/item_preview.zip) |

**今日鱼获·完整版 1.4.1** 支持主程序 8.0.2 及以上。8.0.3 起，确认启用完整版会自动停用已开启的轻量版，保留两版各自的设置和数据。8.0.2 请先手动停用轻量版。升级后请核对账号授权，以增强模式保存。「查询昵称和 ID」会在群 A 中 @ 游戏机器人发送「我是谁」，只填写空白项。

默认使用图片海报。发送 `/今日鱼获 文字` 查看文字版，`/今日鱼获 @a 文字` 按账号分别回复，`/昨日鱼获 123456789 图片` 按 QQ 号查询。启动时自动补录当天的精灵和幽影，结算图仍仅识别群 B 收竿至下次抛竿之间的机器人图片。

跨群查询默认关闭，升级后请按需开启「允许跨群查询」，账号群范围须为继承。仅本人和管理员可查询，海报在原群可见。支持查询黑名单。[设置与排查](examples/plugins/fish_report/) · [6.4.0 至 8.0.1 下载 1.3.0](https://raw.githubusercontent.com/hyahua/fishdroid-plugins/5e8dfd9f3d505c7040f13e37a58b856493aefca1/examples/plugins/fish_report.zip) · [6.1.0 至 6.3.x 下载旧版 1.2.10](https://raw.githubusercontent.com/hyahua/fishdroid-plugins/12a1b5629754e46ce112368e33ef861e3d209f84/examples/plugins/fish_report.zip) · [6.0.x 用户下载 1.2.2](https://raw.githubusercontent.com/hyahua/fishdroid-plugins/e1912fea2085b3225a66566f2e4882212909b0cd/examples/plugins/fish_report.zip)

两版均支持自动对应昵称。升级后请确认账号、群授权和回图开关，再保存启用。

完整版 1.4.1 与轻量版 1.2.2 均可向本机的钓鱼简报（`angler_digest` 1.5.2）共享最近 14 天的有效鱼获和神话鱼计数。启用任一版鱼获及简报，并授权相同账号即可。此功能对应 `angler_digest`，与上表的 `daily_board` 是两个不同插件。

## 钓鱼简报 · 日报与周报

[其他脚本接入全服排行榜](docs/排行榜接入.md) · [angler_digest 1.5.2 源码和安装说明](examples/plugins/angler_digest/) · [下载签名 ZIP](https://github.com/hyahua/fishdroid-plugins/raw/main/examples/plugins/angler_digest.zip)

适用于 FishAuto 8.0.0 起。日报和周报可分别选择各号自发，个人周报包含每日战绩、平均每红杆数和道具累计。可由非管理员账号另发汇总及排行。可预览日报和周报，定时发送到授权群聊或管理员私聊。默认仅预览。可与今日鱼获完整版 1.4.1 或轻量版 1.2.2 共享统计，无有效鱼获记录时按巨浪估算。此插件独立于上表中提供 `/简报` 指令的 `daily_board`。

## 今日鱼获 · 海报预览

完整版保留默认图片和纯文字两种形式，使用 [Icons8](https://icons8.com) 道具图标。以下六款可选样式仅适用于轻量版。

| 5 · 原版长图 | 6 · 原版收藏宽图 |
| --- | --- |
| ![原版长图](previews/classic5.png) | ![原版收藏宽图](previews/classic6.png) |

![落日海湾、月下锦鲤、像素渔场、深海声呐，示例数据](previews/today_catch.png)

在轻量版设置中选择样式，或发送「今日鱼获 2」临时切换。查看[使用说明](examples/plugins/today_catch/)。

## 更好的道具 · 手机与电脑安装

先将主程序云更新到 **7.1.17 或以上**，再从插件市场安装 2.3.1。复核账号、群和接管模式并启用，刷新页面后打开「道具管理」。使用原生注册接口，无需安装补丁或因安装插件重启。

7.1.14 至 7.1.16 请保留 [2.3.0 签名包](https://raw.githubusercontent.com/hyahua/fishdroid-plugins/f226beee992bafc98035856942e1a40c3cc8a86e/examples/plugins/better_items.zip)。7.1.13 请保留 [2.2.0 签名包](https://raw.githubusercontent.com/hyahua/fishdroid-plugins/fcf38379bb3d1633e76625cd7d1f94b763fd0185/examples/plugins/better_items.zip)。[1.4.1 签名包](https://raw.githubusercontent.com/hyahua/fishdroid-plugins/976cba2b92ab8004b2f0eed0a5795058abe35c6b/examples/plugins/better_items.zip) 适用 6.4.0 及部分已适配的 7.0 主程序。原始 7.0.0 可保留 [1.4.0 签名包](https://raw.githubusercontent.com/hyahua/fishdroid-plugins/af04b2355efdf2b7f7339f5bc34d967869460f4a/examples/plugins/better_items.zip)。

6.1 至 6.3 保留 [1.3.0 签名包](https://raw.githubusercontent.com/hyahua/fishdroid-plugins/736aa2a657b1477f5d9dc247857bc0fc53f97606/examples/plugins/better_items.zip)。详见[设置、安装与卸载说明](examples/plugins/better_items/)。

## 表格内签名插件的安装

1. 下载表格中对应的 ZIP，保留压缩包原样。
2. 打开控制台的「插件」，选择本地安装，核对签名、权限和版本。
3. 选择授权账号和群，保存后启用。首次使用可以先试问候指令。

插件能够执行 Python 代码，请只安装可信来源的包。提交问题时请删除账号、令牌和消息中的个人信息。

## 开发和分发

[插件索引](catalog.json) 列出清单、下载地址、字节数和 SHA-256 摘要。安装前还应由客户端验证包内签名。修改示例后需换用自己的插件 ID，移除失效的 manifest.sig，并按开发指南在本机核准测试。

提交新插件请附源码、权限说明、支持版本和模拟测试结果。请勿提交密钥、真实配置、聊天记录或未经授权的资源。
