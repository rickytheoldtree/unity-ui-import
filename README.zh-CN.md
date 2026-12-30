# unity-ui-import

[English](README.md) | 中文

把美术给的 PSD、H5 动效或切图导入 Unity 的 AI skill。AI 负责判断和搭界面，仓库里的 Python 工具负责读文件、取图、查重、写进项目、和设计稿对比画面。

全部在本机运行，不上传文件，也不需要在 Unity 项目里安装任何包。

## 安装

装了 Node.js 的话，用一条命令安装，支持 Claude Code、Codex、Cursor 等能读取 skill 的工具：

```
npx skills add rickytheoldtree/unity-ui-import -g
```

`-g` 表示装到用户目录，不会装进 Unity 项目里。更新用 `npx skills update unity-ui-import -g`。更新会替换整个文件夹，之后 AI 会重新准备 Python 环境，下载 PhotoCraft 前也会再问一次。

没有 Node.js 就把仓库克隆到 AI 工具的 skills 目录，文件夹名用 `unity-ui-import`，也可以直接让 AI 装。这种方式用 `git pull` 更新，上面两样都会保留：

> 安装这个 skill：https://github.com/rickytheoldtree/unity-ui-import

需要 Python 3.12 以上。Python 环境由 AI 在第一次使用时按 `SKILL.md` 建好，不用手动准备。

不需要安装 Photoshop。图层效果由免费修图软件 [PhotoCraft](https://github.com/storytold/photocraft) 的命令行程序来画；第一次用到时，AI 会先问你，同意后只下载这一个程序（约 90 MB）到 skill 文件夹里。版本是固定的，PhotoCraft 以后更新不影响使用。

目前只在 Windows 上测试过。

## 使用

在 Unity 项目目录打开 AI 工具，把 PSD、H5、图片、文件夹或 zip 的路径发给它，说明要做什么，例如：

> 按 D:\art\签到.psd 做一个签到界面

> 用 D:\art\新图标.zip 替换商店里的图标

> 照着 D:\art\开宝箱.html 还原开箱动效

AI 会先看清文件，再取图、查重、放进项目、搭界面、对比画面；拿不准的事会停下来问。

## 支持什么

**PSD**

- 默认导出美术保存时的画面。隐藏内容会列出来，可以单独取图，也可以切换显隐后导出另一个状态。
- 智能对象和带效果的分组默认合成一张图，也可以拆开、合并或按原始尺寸取图。
- 阴影、描边、渐变等效果由 PhotoCraft 画，和 Photoshop 非常接近，只有带描边的文字边缘可能略有出入。没有 PhotoCraft 时是近似渲染，报告会列出受影响的图。
- 改版稿可以和旧版比较，只处理变了的图层；颜色、字号、描边、投影这类微调直接给出改动前后的数值。
- 要求 RGB、8 bit，画布不超过 3200 万像素，文件不超过 4 GB。请美术保存时开启“最大兼容性”，否则没有参考图可比。

**H5**

- 用本机的 Chrome 或 Edge 逐帧录制（装在别处时设环境变量 `UI_IMPORT_BROWSER`），取出图片、每帧的位置缩放旋转透明度，以及参考帧。
- 代码画的光效、WebGL、网格变形取不出动作，报告会列出来，需要在 Unity 里重写，或导出成序列帧。
- 只输出数据，不生成 Unity 动画。

**放进 Unity 项目**

- 直接写 PNG 和 `.meta`，不用打开 Unity。先报告要做什么，确认后才写入；中途失败会恢复原状。
- 写入前在整个 `Assets` 里查重，尺寸和透明边不同的同款也能认出来。
- 替换旧图保留 GUID、引用、导入设置和九宫格，并列出哪些资源在用它。

## 目录

| 路径 | 内容 |
| --- | --- |
| `SKILL.md` | 给 AI 的工作流程 |
| `reference/` | AI 按需查阅的细节：PSD、H5、导入决定、Unity 搭界面、导出文件格式 |
| `assets/UiProbe.cs` | 临时编辑器脚本：读预制体结构、渲染预制体、按设计坐标摆放节点。用时拷进项目，用完删除 |
| `scripts/` | Python 工具，入口是 `scripts/ui.py` |
| `tests/` | 测试 |

## 开发

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:PYTHONPATH = 'scripts'; .venv\Scripts\python.exe -m unittest discover -s tests
```

H5 测试需要本机有 Chrome 或 Edge，没有时自动跳过。用 PhotoCraft 画图的测试也一样，可以用 `scripts/ui.py get-photocraft` 下载。

只使用下载到 `.photocraft/` 里的程序，不用本机安装的 PhotoCraft；想试别的版本，把环境变量 `UI_IMPORT_PHOTOCRAFT` 设为它的 `photocraft-cli` 路径。版本和校验值写在 `scripts/unity_ui_import/photocraft_setup.py`。程序从 PhotoCraft 官方 Release 下载，官方的没了就用[本仓库 Release](https://github.com/rickytheoldtree/unity-ui-import/releases) 里的备份。Linux 没有单独的命令行包，需要自己取得同一版本的 PhotoCraft 并设置这个变量。

## 许可证

[MIT](LICENSE)。PhotoCraft 是独立的项目，使用它自己的许可证（MIT 或 Apache-2.0）。
