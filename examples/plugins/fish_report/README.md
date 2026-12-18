# 今日鱼获·完整版 1.2.2

[下载签名 ZIP](https://raw.githubusercontent.com/hyahua/fishdroid-plugins/main/examples/plugins/fish_report.zip) · [轻量版](../today_catch/) · [上一公开版 1.2.0](https://raw.githubusercontent.com/hyahua/fishdroid-plugins/5ab6dc55eb13d89f9b06f0a73f3cf9ae963f2b75/examples/plugins/fish_report.zip)

## 安装与升级

1. 先停用轻量版，从插件市场安装完整版，或直接导入上方 ZIP。升级时保留同一插件 ID，原统计库继续使用。两个版本和独立程序的历史数据各自保存。
2. 选择账号、授权群 B，保存并启用增强模式。填写游戏昵称。也可额外授权群 A，点击「自动对应」并确认。主程序逐号查询钓鱼记录，只填空缺的昵称。请核对结果。
3. 主程序 6.1.0 支持下载前筛选，无需重复输入群号。6.0.0 和 6.0.1 请在插件设置的「结算群 B 群号」填写该账号实际的群 B。旧本体会先读图，插件再筛选，留空会跳过自动识别。
4. 等主程序成功收竿一轮，由账号本人或管理员在授权群发送 `/今日鱼获`。默认在原群回图，升级会保留显式关闭的设置。自动日报和私聊管理员默认关闭。

## 识别范围与排查

- 成功收竿后开始，下一次成功抛竿时结束。按主程序发送结果判断，支持自定义收竿文案。手动在聊天框发文字不触发本体收竿事件。
- 无 @ 图片也可识别。先按账号和时间筛选，再精确匹配游戏昵称。重名、多人同图或归属不明时跳过。群 A 的自动对应查询独立执行。
- 收到「暂无有效结算记录」时，先核对时段和授权群，再查看插件日志。看到「已排队识别」后等待任务完成。昵称不一致时可设置别名。跨过北京时间零点可查 `/昨日鱼获`。
- 完整版依赖 Pillow、NumPy、OpenCV 和 OCR。修正部分结算图中带百分比、箭头的金币和经验读取。旧记录不会自动重新识别。备用字体 [ZCOOL XiaoWei](https://github.com/google/fonts/tree/main/ofl/zcoolxiaowei) 及[许可](resources/OFL.txt)随签名包分发。原图仅用于处理，裁图及统计保存在本机。
- 道具图标来自 [Icons8 Doodle](https://icons8.com)，详见 [授权说明](https://icons8.com/license) 和 resources/assets/item_icons/manifest.json。原版装饰素材来自 Pixabay 与 Openclipart，编号见图片文件名。

## 指令与样式

- 设置「海报样式」，或发送 `/今日鱼获 5` 临时指定。0 原版自动，1 落日海湾，2 月下锦鲤，3 像素渔场，4 深海声呐，5 原版长图，6 原版收藏宽图。
- 支持 `/鱼获`、`/鱼获统计`、`/昨日鱼获`、`/鱼获周报`。今日鱼获、昨日鱼获、鱼获周报也支持省略斜杠，新样式展示数量最多的鱼种。
- 安装包包含运行所需图标。请直接使用签名 ZIP，源码目录仅展示代码、清单和说明。主程序 6.0.0 起可从插件市场安装本版。

两个版本都保留原版海报。同一账号请只启用其中一个版本。旧主程序用户可以[下载 1.1.1](https://raw.githubusercontent.com/hyahua/fishdroid-plugins/de73240768bad3173be998305d3859b6fe875329/examples/plugins/fish_report.zip)。
