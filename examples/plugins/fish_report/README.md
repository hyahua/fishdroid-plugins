## 1.2.0 自动对应

请先升级主程序至 6.0.0，安装同一版本类型的插件，在插件设置中选择账号及群 A，确认新增权限并保存启用。点击「自动对应」并确认后，会逐号向游戏机器人查询钓鱼记录，识别成功时只填入空缺的昵称。可随时停止，已发出的查询不会撤回。请核对结果，识别失败时可手动填写。

两个版本都保留原版海报。同一账号请只启用其中一个版本。旧主程序用户可以[下载 1.1.1](https://raw.githubusercontent.com/hyahua/fishdroid-plugins/de73240768bad3173be998305d3859b6fe875329/examples/plugins/fish_report.zip)。

# 今日鱼获·完整版

使用 FishReport 原图识别和独立数据库。首次启用前停用轻量版，选择账号和群，填写游戏昵称。使用 /今日鱼获 查询，默认只在面板显示，可开启原群回图。自动日报和管理员推送默认关闭。依赖 Pillow、NumPy、OpenCV 及可用 OCR。原图仅供任务处理，鱼获裁图和统计会保存在本机。

道具图标来自 [Icons8 Doodle](https://icons8.com)，详见 [授权说明](https://icons8.com/license) 和 resources/assets/item_icons/manifest.json。原版装饰素材来自 Pixabay 与 Openclipart，编号见图片文件名。

[下载完整版 ZIP](https://raw.githubusercontent.com/hyahua/fishdroid-plugins/main/examples/plugins/fish_report.zip) · [查看轻量版](../today_catch/)

## 选择版本

完整版沿用 fish_report 数据目录，适合保留原图裁剪、道具和事件记录。轻量版沿用 today_catch 数据目录，复用主程序 OCR。两个版本有相同指令，请先停用另一版。两个数据库相互独立，切换不会迁移历史。原有独立运行的外置程序也不会自动导入。

## 使用

- 设置「海报样式」，或发送 `/今日鱼获 5` 临时指定。0 原版自动，1 落日海湾，2 月下锦鲤，3 像素渔场，4 深海声呐，5 原版长图，6 原版收藏宽图。
- 支持 `/鱼获`、`/鱼获统计`、`/昨日鱼获`、`/鱼获周报`。完整版请保留斜杠，新样式展示数量最多的鱼种。
- 安装包包含运行所需图标。请直接使用签名 ZIP，源码目录仅展示代码、清单和说明。主程序 6.0.0 起可从插件市场安装本版。
