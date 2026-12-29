# unity-ui-import

把美术给的 PSD、H5 或切图导入 Unity 的 AI skill。AI 负责判断和搭界面，仓库里的 Python 工具负责读文件、取图、查重、写进项目、和设计稿对比画面。

全部在本机运行，不上传文件，也不需要在 Unity 项目里安装任何包。

## 安装

需要 Windows 和 Python 3.11 以上。

```powershell
.\install.ps1
```

它会准备好 `.venv`，并把这个文件夹链接到 Claude Code 和 Codex 的 skills 目录（装了哪个就链接哪个）。因为是链接，改完代码或文档立即生效。移动过仓库后要重新运行一次。

## 使用

在 Unity 项目目录打开 Claude Code 或 Codex，把 PSD、H5、图片、文件夹或 zip 的路径发给它，说明要做什么，例如：

> 按 D:\art\签到.psd 做一个签到界面

> 用 D:\art\新图标.zip 替换商店里的图标

> 照着 D:\art\开宝箱.html 还原开箱动效

AI 会先看清文件，再取图、查重、放进项目、搭界面、对比画面；拿不准的事会停下来问。

## 支持什么

**PSD**

- 默认导出美术保存时的画面。隐藏内容会列出来，可以单独取图，也可以切换显隐后导出另一个状态。
- 智能对象和带效果的分组默认合成一张图，也可以拆开、合并或按原始尺寸取图。
- 阴影、描边、渐变等效果默认是近似渲染。本机有 Photoshop 时可以交给它画，结果与 PS 一致，已在 Photoshop CC 2018（64 位）上验证。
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
| `SKILL.md` | AI 的工作流程 |
| `reference/` | 按需查阅的细节：PSD、H5、导入决定、Unity 搭界面、导出文件格式 |
| `assets/UiProbe.cs` | 临时编辑器脚本：读预制体结构、渲染预制体、按设计坐标摆放节点。用时拷进项目，用完删除 |
| `scripts/` | Python 工具，入口是 `scripts/ui.py` |
| `tests/` | 测试 |
| `docs/usability/` | 早期版本（当时叫 Auto UI）的试用记录 |

## 开发

```powershell
.venv\Scripts\python.exe scripts\ui.py --help
$env:PYTHONPATH = 'scripts'; .venv\Scripts\python.exe -m unittest discover -s tests
```

H5 测试需要本机有 Chrome 或 Edge，没有时自动跳过。会打开 Photoshop 的测试默认跳过，改了 `photoshop_export.jsx` 时先设 `$env:UI_IMPORT_TEST_PHOTOSHOP = 1` 再跑。

## 从 Auto UI 升级

这个项目原来叫 Auto UI，有桌面程序和 Unity 包，现在只剩 skill：

- `AutoUI.exe`、桌面窗口和 Unity 包 `com.rickit.autoui` 都不再需要。Unity 项目里的这条依赖可以删除，已生成的预制体不受影响。
- 项目档案（`autoui.profile.json`）、页面配置（`ui.recipe.json`）、页面登记表和自动生成预制体已去掉，界面由 AI 按位置数据和项目写法来搭。
- 旧版导出的文件夹仍能读取和导入，但不能再导出到同一个文件夹，请换一个目录。
