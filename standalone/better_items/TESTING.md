# 更好的道具 1.1.0 · 权限与模拟测试

适用于 Windows 版 FishMeow / FishDroid 6.1.0 默认控制台。[联合安装包](https://raw.githubusercontent.com/hyahua/fishdroid-plugins/main/standalone/better_items/better_items-1.1.0-windows.zip)的[校验文件](better_items-1.1.0-windows.zip.sha256)对应整个下载包。`setup` 中的摘要仅用于内层插件。

## 权限与补丁范围

[插件清单](setup/manifest.json)声明了面板（`panel`）、读取背包（`read_bag`）、使用道具（`use_item`）、装饵（`control_bait`）和体力管理（`control_stamina`）权限。需在控制台授权账号和群 A 并启用接管。

联合安装包还包含以当前系统用户权限执行的[安装器](setup/install.py)。它会备份并修改主程序和控制台文件，登记该版本的本地信任记录。[归元与双生逻辑](setup/twin.py)通过主程序处理抛竿指令和技能冷却回执，超出插件清单的接口范围。[卸载恢复逻辑](setup/lifecycle.py)会检查文件是否发生冲突。安装及卸载步骤见[使用说明](README.md)。

## 复现测试

在本仓库的 `standalone/better_items` 目录执行，使用具备主程序依赖的 Python 3.12、Node.js 和 jsdom 26.1.0。将最后一行的路径换成包含 `app` 和 `web` 的干净 6.1.0 源码目录。测试脚本仅随仓库提供。

```powershell
npm install --no-save --package-lock=false jsdom@26.1.0
$env:PYTHONUTF8 = "1"
python -B setup/verify.py "C:\FishDroid-6.1.0" --ui
```

测试在临时副本中运行，使用模拟回执，无需登录或消耗道具。本次在 6.1.0 源码上通过以下检查。

- 88 项道具的列表加载、控件、排序、保存及账号继承。
- 归元成功后追加双生，保留丰收或渎神，双生冷却等待、重试上限和账号设置隔离。
- 安装失败回滚、外部改动冲突保护、卸载失败回滚，以及从控制台卸载后逐字节比对原文件。
