# Auto UI：PSD → 切图与布局 → 引擎 UI

本地运行的两阶段工具。第一阶段与引擎无关，第二阶段目前实现 Unity uGUI 导入器。Cocos、Godot 可消费同一份协议，**尚未实现对应引擎的导入器**。

## 推荐结构

```text
PSD / PSB
    ↓ 第一阶段：独立导出工具（EXE / CLI）
PNG + layout.json + source-layers.json + 效果报告
    ↓ 第二阶段：各引擎适配器
Unity Prefab / 后续 Cocos Prefab、Godot Scene
```

切图引擎不依赖 Unity，不上传源文件。Unity Editor 可以作为调用入口，但不能成为唯一的数据源。将来做团队服务，只需要给相同 CLI 增加任务队列，无需重写切图协议。

## 第一步：切图和信息

Windows 分发位置：`dist/AutoUI/AutoUI.exe`。双击打开桌面窗口；必须保留同目录的 `_internal` 文件夹。

1. 选择分层 PSD 或 PSB。
2. 为每份 PSD 选择独立、空的导出目录。再次导出选择同一个目录。
3. 点击“第一步：导出切图与信息”。
4. 打开效果报告，比较 PSD 缓存参考图、切图重组图、差异图。

建议美术交付 RGB / 8 bit / sRGB，并开启 Photoshop“最大兼容性”。首版画布限制 3200 万像素，源文件限制 4 GB。

输出文件：

| 文件 | 用途 |
| --- | --- |
| `sprites/img_l_530.png` | 按稳定图层身份命名的透明切图 |
| `layout.json` | 引擎无关的节点、层级、全局位置、顺序、资源与控件类型 |
| `source-layers.json` | 原始图层名字、路径、PSD ID、类型、文字信息；包含被合并的子图层 |
| `reference.png` | PSD 保存的缓存合成图，不代表实时 Photoshop 重渲染 |
| `reconstructed.png` | 使用导出切图重组的结果 |
| `difference.png` | 预乘 Alpha 比较的像素差异，显示放大 4 倍 |
| `report.html` / `report.json` | 可视检查与程序检查结果 |
| `.auto-ui-state.json` | 文档稳定身份与来源；请保留以支持后续更新 |

默认只导出可见图层，文字默认保留为图片以保证外观，并附带能读取到的原始文字元数据。有混合、剪贴、组蒙版等相互依赖时自动合并相应分组。智能对象默认按合成图导出，**不拆解其内嵌 PSD**。这意味着一张已经把多个按钮合在一起的图片，不会自动变成多个交互控件。

### 命名：不要求美术改名

- 文件统一为 `img_<stable-id>.png`；不使用图层原名生成文件路径。
- `l_530` 来自 PSD 内部的唯一 layer ID。中文、重复名字、改名、同文档内移动都不影响文件身份。
- 原名保存在 `sourceName` 与 `sourcePath`，报告可以回查。
- 若 PSD 缺少或重复 layer ID，退化为 `f_<结构哈希>` 并报告重排风险。
- 复制/重建图层会产生新身份；另存为另一份 PSD 应使用独立输出目录。
- 不根据“组 1”“背景”等普通名字猜按钮语义；通过配置指定。
- 修改 `name` 别名不会改变资源身份。Unity 节点仍用稳定 ID 命名，通过 `AutoUiView.Find(id)` 查找。

### 节点配置

首次导出后，在报告查节点 ID，创建配置 JSON，再重新导出。不修改 PSD：

```json
{
  "schemaVersion": 1,
  "nodes": {
    "l_20": { "kind": "button", "name": "login" },
    "l_30": { "border": [3, 4, 5, 6], "anchor": "center" },
    "l_40": { "merge": true }
  }
}
```

以上 ID 为示例，必须替换为当前 PSD 的真实 ID。配置支持 `kind`（group/image/button/text）、`merge`、`ignore`、`name`、`text`、`border`、`anchor`。九宫格顺序统一为 **左、上、右、下**；锚点支持 topLeft/topRight/bottomLeft/bottomRight/center/stretch。原始文字的单一基础样式可以生成 TMP；多样式、变形和字体替换需要人工验收。

### Photoshop 原生渲染（保留复杂效果）

第三方 PSD 合成对部分图层效果、调整层和字体渲染支持不完整。复杂稿件建议用以下补充入口：

1. 完成普通导出，在窗口点击“生成 Photoshop 原生脚本”。
2. 在安装 Photoshop 的机器上，选择“文件 → 脚本 → 浏览”，运行导出目录中的 `photoshop-export.jsx`。
3. 脚本按同一组 PSD layer ID 隔离并原生渲染 PNG，只操作临时副本，不保存修改源文件。
4. 回到工具点击“合并 Photoshop 导出结果”，重新生成相同协议并检查差异。

此入口已实现任务生成、源文件校验、原生结果校验与回填；**Photoshop 脚本尚未在 Photoshop 实机运行验证**。准备生产使用前，应在美术机器上验证一次。引擎无须知道使用哪个渲染后端。

CLI 对应命令：

```powershell
AutoUI.exe export 'D:\art\page.psd' --output 'D:\art\page_export'
AutoUI.exe export 'D:\art\page.psd' --output 'D:\art\page_export' --config 'D:\art\page.config.json'
AutoUI.exe photoshop-job 'D:\art\page_export'
AutoUI.exe finalize-photoshop 'D:\art\page_export'
```

`--strict` 遇到待人工检查项返回退出码 2，导出结果仍保留；解析失败返回 1；普通导出成功返回 0。标准输出为 JSON，进度走标准错误，便于编辑器、CI 或服务调用。

## 第二步：Unity 组装

支持 Unity 2022.3、uGUI 和 TextMeshPro。已参考 flappy_drop、dragonrescue_3d；不依赖它们的 RicKit、YooAsset、Addressables，不自动绑定业务事件。

1. Unity → Window → Package Manager → `+` → Add package from disk。
2. 选择本仓库或分发文件夹内的 `unity/com.autoui.pipeline/package.json`。
3. 打开 Tools → Auto UI → 第二步：组装 UI。
4. 选择导出包中的 `layout.json`；若需要动态文字，选择项目 TMP 字体。
5. 查看效果报告。有待检查项时，需要在窗口明确确认后才能导入。
6. 点击“生成 / 更新视觉 Prefab”，再放入预览 Canvas 查看。

结果位于 `Assets/AutoUI/Generated/<documentId>/Visual.prefab`。所有节点、PNG 和 `.meta` 保持稳定路径。更新时直接修改原 Prefab 内容，已验证改美术名字不会改变 Sprite GUID 和原有节点 local file ID。移除的源节点从生成 Prefab 移除，旧 PNG 暂时保留，避免误删其他引用。

生成 Prefab 由工具管理。将现有 RicKit 面板和业务脚本放在外层 Prefab，再嵌套 Visual。按钮只生成 Button 组件，不猜测业务回调。实际屏幕适配仍需要显式锚点和布局配置；预览 Canvas 使用 PSD 画布作为参考分辨率，接入两个游戏时再按其 1080×1920 Canvas 规则验收。

```csharp
var button = visual.GetComponent<AutoUiView>().Find("l_20").GetComponent<UnityEngine.UI.Button>();
button.onClick.AddListener(OnLogin);
```

## 验证记录

- Python：12 项关键验证通过，覆盖透明裁切、顺序、坐标、重复名、改名重排、组透明度、九宫格、失败保留上次结果、越界路径、目录归属及 Photoshop 任务回填与过期检查。
- Unity 2022.3.62f2 隔离项目：实际编译、生成 Prefab、坐标转换、九宫格边距转换、Button、Sprite GUID 和 Prefab local file ID 稳定性、待检查结果拦截和路径检查通过。
- Unity GPU 实际渲染与切图重组结果比较：测试页逐像素一致；真实 UI 页无像素超过 3/255 容差，最大通道差 1/255。
- EXE CLI 已独立执行导出。桌面窗口的自动视觉检查因 Computer Use 辅助进程启动失败而未完成。
- 项目火山 PSB：6 张切图，重组差异在容差内。
- 用户提供的“最终版-背景-顶部高960.psd”：约 769 MB、1920×1920、336 源图层；默认规则导出 15 张 PNG、16 节点。**3.42% 像素超过 3/255 容差，主要涉及道路阴影、边缘效果，未通过视觉验收。** 已成功生成 Unity 视觉 Prefab。
- 该 PSD 外层没有独立文字层，部分 HUD 是合成图片或智能对象。不可从这些像素可靠恢复独立文字和多个按钮。

## 开发与构建

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-build.txt
$env:PYTHONPATH = "$PWD\src"
.venv\Scripts\python -m unittest discover -s tests -v
.venv\Scripts\python -m auto_ui gui
powershell -ExecutionPolicy Bypass -File tools/build.ps1 -SkipInstall
```

打包采用目录分发，避免科学计算依赖每次启动解压。构建依赖固定在 requirements-build.txt，当前完整环境记录在 requirements-lock.txt。原始 PSD、测试生成物、EXE、Unity 验证工程均不提交 Git。没有配置远程仓库或上传源文件。

协议详见 [docs/FORMAT.md](docs/FORMAT.md)。库能力边界可查 [psd-tools 官方文档](https://psd-tools.readthedocs.io/en/latest/)。
