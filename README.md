# Auto UI：PSD → 切图与布局 → 引擎 UI

本地运行的两阶段工具。第一阶段与引擎无关，第二阶段目前实现 Unity uGUI 导入器。Cocos、Godot 可消费同一份协议，**尚未实现对应引擎的导入器**。

## 使用流程

1. **切图**：双击 `AutoUI.exe`，选择 PSD，点「开始切图」。检测到本机 Photoshop 时默认勾选「用 Photoshop 渲染效果」，切图后自动只渲染含阴影、描边等效果的切图；切图配置按输出目录记住，重新导出同一界面时自动带上。
2. **检查还原**：看窗口里的差异和渲染情况，点「查看效果报告」确认。
3. **交给 AI**：选择 Unity 项目，点「复制给 AI 的指令」，在该项目目录打开 Claude Code 粘贴。AI 按 `auto-ui-import` skill 完成页面整理、按项目规范导入、接入面板和验证，需要你决定的事项会停下来问。

首次使用前运行一次发布目录里的 `install-skill.ps1`，把 skill 安装到当前用户（记录 EXE 和 Unity 包的位置）。项目第一次接入时，AI 会起草项目档案并请你确认。skill 的位置、内容和修改方法见下文 [AI skill：auto-ui-import](#ai-skillauto-ui-import)。

## v0.3：用真实界面试用，反馈到工具

以“七日签到”导出包完成了一轮隔离 Unity 导入：原始 148 节点、72 张素材，整理后 105 节点、47 张素材、3 个按钮。新增“打开已有导出包”“组装准备”和上次会话恢复；修改组件名、排除参考背景、指定按钮、收紧点击范围时，无需重读 PSD。Unity 支持拖入包目录、语义名字查找和完整画布预览。

本轮问题、修复与尚未验收项见 [签到试用记录](docs/usability/checkin-trial.md)。这是一份可继续接业务的视觉 Prefab；签到奖励逻辑、可复用 DayItem 和动态文字尚未完成。原始切图仍有视觉差异，不能据此认定原稿还原已验收。

接入各个 Unity 项目自身规范（素材落位、复用已有资源、预制体、本地化）的方案见 [项目适配设计（草案）](docs/ADAPTER_DESIGN.md)。

v0.3.1 新增 Windows「一键 PS 渲染并合并」：通过本机 COM 接口自动启动/连接 PS、执行脚本和回填。自动选择 32/64 位接口，无需安装额外 Python 包。安装修复后，Photoshop CC 2018（64 位）已实际自动启动并完成小样本原生渲染及回填，像素对比完全一致；大文档效果和耗时仍需单独验收。详见 [PS 自动调用记录](docs/usability/photoshop-automation.md)。

v0.8.0：导入计划可以用新图替换项目旧图（`replace`，保留 GUID、引用和导入设置）；同款素材按图形主体比对，允许尺寸和透明边不同，找到后必须在页面配置里决定复用还是新建；九宫格可以写在页面配置里。Unity 包需同步升到 0.8.0。

v0.7.0：AI skill 自带精简版 CLI `AutoUICli.exe`（约 34 MB，完整版约 146 MB），安装时复制进 skill 目录。它只处理已有导出包（`inspect`、`sheet`、`recipe-template`、`compose`、`plan`），不含 PSD 解析和桌面界面的依赖；切图和 Photoshop 渲染仍用完整版。

v0.6.0：Unity 端改为只含编辑器工具的 OpenUPM 包 `com.rickit.autoui`，去掉运行时组件；生成的 Prefab 不再依赖 Auto UI，节点对应关系记在页面登记表。切图时可直接用 Photoshop 渲染效果。

v0.5.0：桌面窗口改为“切图 → 检查还原 → 交给 AI”三步，切图之后由 `auto-ui-import` skill 完成整理、导入、接入和验证。智能对象默认整体导出（美术合并成智能对象即表示一起切）。新增切图配置 `merge: false`/`effectsOn` 拆开带样式的分组，导入计划 `--no-prefab`/`--prune`，Unity 端预制体导出和预览。用这些能力把 flappy_drop 的签到面板换成七日签到新稿，项目自带的 62 项签到验证通过，记录见 [flappy_drop 导入试用](docs/usability/flappy-drop-import.md)。

v0.4.0：PS 默认只渲染 psd-tools 还原不准的切图（七日签到 86 张中的 57 张，55 秒；原先每张主文档切图约 30 秒），结果与全部交给 PS 逐像素一致。新增按项目档案生成导入计划（`plan` 命令）和 Unity 按计划导入，已在 flappy_drop 隔离副本中验证；文字和组件化尚未实现，见 [项目适配设计](docs/ADAPTER_DESIGN.md)。

## 智能对象与重复素材

- 智能对象默认整体导出成一张图：美术想一起切的内容，合并成智能对象即可。需要拆开时，桌面界面高级选项、CLI `--smart-depth` 或配置 `smartDepth`（0–4）按层数展开内嵌 PSD/PSB，也可以只给某个智能对象配 `"expand": true`。
- 智能对象内部 ID 带命名空间，例如 `l_293__l_935`，避免不同内嵌文档 ID 冲突。内部平移、缩放与透明边偏移映射回主画布。
- 当前支持正向、轴对齐缩放和平移，以及实际未变形的规则 custom warp 网格。真实变形、旋转、透视、外层蒙版/效果依赖和非 PSD 内容保留整图，并在报告说明原因。链接型智能对象不擅自读取外部路径。
- 剪贴层随对应基底素材导出，普通分组不会仅因一个剪贴调整层而整体合并。
- 每个 UI 节点独立保留位置、层级、文字和交互配置；RGBA 像素完全相同的图片共用一个 `assetId` 和 PNG。完全透明像素的 RGB 统一为零，半透明像素仍精确比较。
- Unity 在 `SharedSprites` 复用素材，可跨不同 PSD 导出的文档复用。同图不同九宫格生成不同 Sprite 资产，但引用同一个底层 Texture。
- 只做精确去重，不把近似颜色、不同状态、不同烘焙分辨率的素材自动当作同一张图。不同尺寸已烘焙成不同像素的素材仍保留独立资源；暂不猜测运行时染色或缩放策略。
- 不再使用美术图层名作为图片身份。旧导出目录中已不被引用的文件不会自动删除，请以 `layout.json` 的 `assets` 和报告图库为准。

这份真实样本的 v0.2 默认导出：**144 节点、111 图片实例、88 张独立 PNG，复用 23 次**。炮台、底部按钮、上部按钮分别展开为 28、29、28 个子节点；7 个相同炮台底座共用一图，4 个底部按钮底图共用一图。默认还会展开其他满足条件的智能对象；例如希望公主作为完整素材保留，可配置 `"l_297": {"expand": false}`。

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

当前 Windows 分发位置：`dist/v0.8.0/AutoUI/AutoUI.exe`。双击打开桌面窗口；必须保留同目录的 `_internal` 文件夹。旧版 EXE 可继续保留。

1. 选择分层 PSD 或 PSB。输出目录默认是 PSD 旁的 `<名字>_autoui`；每份 PSD 用独立目录，再次导出选同一个目录。
2. 点击「开始切图」。智能对象展开层数和切图配置在「高级选项」里。
3. 点击「查看效果报告」，比较 PSD 缓存参考图、切图重组图、差异图。

建议美术交付 RGB / 8 bit / sRGB，并开启 Photoshop“最大兼容性”。首版画布限制 3200 万像素，源文件限制 4 GB。

输出文件：

| 文件 | 用途 |
| --- | --- |
| `sprites/img_r_<sha256>.png` | 按规范化像素内容命名的透明切图，供多个节点引用 |
| `layout.json` | 引擎无关的节点、层级、全局位置、顺序、资源与控件类型 |
| `source-layers.json` | 原始图层名字、路径、PSD ID、类型、文字信息；包含被合并的子图层 |
| `reference.png` | PSD 保存的缓存合成图，不代表实时 Photoshop 重渲染 |
| `reconstructed.png` | 使用导出切图重组的结果 |
| `difference.png` | 预乘 Alpha 比较的像素差异，显示放大 4 倍 |
| `report.html` / `report.json` | 可视检查与程序检查结果 |
| `.auto-ui-state.json` | 文档稳定身份与来源；请保留以支持后续更新 |

默认只导出可见图层。文字默认导出图片并附带可读取到的文字元数据，指定 kind=text 后生成引擎文字。有跨层混合、组蒙版等依赖时合并相应局部分组。智能对象默认整体导出；真正已经压平的位图不会自动推断多个按钮。

### 命名：不要求美术改名

- 节点用稳定源 ID，PNG 用 `img_r_<像素摘要>.png`；不使用图层原名生成文件路径。
- `l_530` 来自 PSD 内部的唯一 layer ID。中文、重复名字、改名、同文档内移动都不影响文件身份。
- 原名保存在 `sourceName` 与 `sourcePath`，报告可以回查。
- 若 PSD 缺少或重复 layer ID，退化为 `f_<结构哈希>` 并报告重排风险。
- 复制/重建图层会产生新身份；另存为另一份 PSD 应使用独立输出目录。
- 不根据“组 1”“背景”等普通名字猜按钮语义；通过配置指定。
- 修改 `name` 别名不会改变资源身份。修改图片像素会产生新资源，更新时节点引用自动切换；旧文件保留。Unity 中节点 ID 与视觉 Prefab 对象的对应关系记在页面登记表，重新导入时据此找回原对象。

### 节点配置

首次导出后，在报告查节点 ID，创建配置 JSON，再重新导出。不修改 PSD：

```json
{
  "schemaVersion": 1,
  "smartDepth": 1,
  "nodes": {
    "l_20": { "kind": "button", "name": "login" },
    "l_30": { "border": [3, 4, 5, 6], "anchor": "center" },
    "l_40": { "merge": true }
  }
}
```

以上 ID 为示例，必须替换为当前 PSD 的真实 ID。配置支持 `kind`（group/image/button/text）、`merge`、`ignore`、`name`、`text`、`border`、`anchor`、`expand`、`effectsOn`。带样式、透明度、蒙版或剪贴层的分组默认整组合成一张图（报告 `AUTO_MERGED`）；设 `"merge": false` 可拆开，分组样式只在 Photoshop 渲染中作用到子层，并按子层自身轮廓计算。`"effectsOn": ["l_…"]` 指定保留分组样式的子层（例如卡片底框得到整卡外发光），其余子层渲染时临时关掉分组样式。拆开后要重新导出到原目录并用 Photoshop 渲染。可用 `expand=false` 或 `merge=true` 保留指定智能对象。九宫格顺序统一为 **左、上、右、下**；锚点支持 topLeft/topRight/bottomLeft/bottomRight/center/stretch。文字单一样式可以生成 TMP；多样式、变形和字体替换需要人工验收。

### Photoshop 原生渲染（保留复杂效果）

第三方 PSD 合成对部分图层效果、调整层和字体渲染支持不完整。复杂稿件建议用以下补充入口：

Windows 安装好且能正常启动 Photoshop 后，切图时勾选「用 Photoshop 渲染效果」（检测到 Photoshop 时默认勾选）；已有的原始导出包可在「工具」菜单点「用 Photoshop 渲染当前包」。无需手动启动 PS 或选择 JSX；之后交给 AI 时会用更新后的切图。PS 进程必须运行，窗口可能显示；不承诺无窗口运行。工具不自动关闭 PS 或用户已有文档。自动调用失败时，可用「工具」菜单的手动入口：

1. 完成普通导出，在「工具」菜单点「手动生成 Photoshop 脚本」。
2. 在安装 Photoshop 的机器上，选择“文件 → 脚本 → 浏览”，运行导出目录中的 `photoshop-export.jsx`。
3. 任务默认只包含 psd-tools 可能还原不准的切图（图层效果、调整层、混合模式、蒙版羽化/密度、无像素的矢量填充，见节点 `nativeReasons`）；其余切图直接使用 PSD 存储的像素，与 PS 一致。需要全部重渲染时使用 CLI `--all-nodes`。任务自动提取需要的内嵌文档到 `native-render/inputs`，脚本按对应文档中的 layer ID 隔离原生渲染，保留基底的剪贴依赖，只操作临时副本。
4. 回到工具，在「工具」菜单点「合并手动 Photoshop 结果」，内部坐标重新映射回主画布、重新精确去重，并检查差异。

此入口已实现任务生成、源文件校验、原生结果校验与回填；已通过 Photoshop CC 2018（64 位）小样本实机验证。复杂稿件仍需分别检查效果和耗时。引擎无须知道使用哪个渲染后端。

CLI 对应命令：

```powershell
AutoUI.exe export 'D:\art\page.psd' --output 'D:\art\page_export'
AutoUI.exe export 'D:\art\page.psd' --output 'D:\art\page_export' --config 'D:\art\page.config.json'
AutoUI.exe photoshop-job 'D:\art\page_export'
AutoUI.exe finalize-photoshop 'D:\art\page_export'
AutoUI.exe photoshop-render 'D:\art\page_export'
```

`--strict` 遇到待人工检查项返回退出码 2，导出结果仍保留；解析失败返回 1；普通导出成功返回 0。标准输出为 JSON，进度走标准错误，便于编辑器、CI 或服务调用。

## 已有切图包：整理组件后再导入

这一步通常由 AI 按 `auto-ui-import` skill 完成，也可以用下面的命令手动操作。可以在没有源 PSD 的情况下继续工作；原始切图包不被覆盖。`sheet` 命令把切图拼成带节点 ID 的缩略图，方便一次看完需要命名的节点。

`examples/checkin.recipe.json` 是本次“七日签到”的具体配置，只能用于对应文档。其他页面先生成自己的模板，再由人或 AI 根据节点信息填写。当前尚无在预览图上点选节点的编辑器，仍需编辑 JSON。

```powershell
AutoUI.exe inspect 'D:\art\page_export' --nodes
AutoUI.exe sheet 'D:\art\page_export' --unnamed -o 'D:\art\unnamed.png'
AutoUI.exe recipe-template 'D:\art\page_export' -o 'D:\art\page.recipe.json'
AutoUI.exe compose 'D:\art\page_export' --recipe 'D:\art\page.recipe.json' -o 'D:\art\page_ui'
```

配置可以排除参考背景子树、单独保留遮罩层，并把分组标记为按钮、命名和按可见子图片收紧边界。组装包有独立稳定的文档身份，重复执行同一配置会更新同一份 Prefab。原稿的待检查标记继续保留；有意排除背景后，不再把新画面与含背景的原稿直接计算像素误差。协议详见 [组装配置](docs/FORMAT.md#组装配置-uirecipejson)。

## 按项目规范导入（项目档案）

每个 Unity 项目在自己的 `Assets` 里放一份 `autoui.profile.json`，写明素材放哪、怎么命名、哪些目录的已有素材可以直接复用、生成的 Prefab 放哪，以及导入后要运行的项目工具和校验。示例见 `examples/flappy_drop.profile.json`，设计见 [项目适配设计](docs/ADAPTER_DESIGN.md)。

1. 生成导入计划。只读取项目文件，不打开 Unity，也不修改项目：

   ```powershell
   AutoUI.exe plan 'D:\art\page_ui' --project 'D:\repo\game' --profile 'D:\repo\game\Assets\Game\Editor\AutoUI\autoui.profile.json' --module CheckIn
   ```

   打开包目录里的 `import-plan.html`，查看新建、复用、重命名的素材和问题。像素完全一致的已有素材直接引用原资源；同款但尺寸、透明边或渲染略有不同的，需要在页面配置里决定复用（`reuse`）还是新建，对比图在 `import-plan.compare.png`。名称无意义的图层先用临时文件名，在页面配置中起名后，下次导入会重命名并保留 GUID。

2. 在 Unity 中执行计划：调用 `AutoUI.Editor.AutoUiPlanImporter.Apply(计划路径)`，或用命令行：

   ```powershell
   Unity.exe -batchmode -projectPath 'D:\repo\game' -executeMethod AutoUI.Editor.AutoUiPlanImporter.ApplyFromCommandLine -autoUiPlan 'D:\art\page_ui\import-plan.json'
   ```

   换皮已有界面时，`plan` 加 `--no-prefab` 只导入素材、不生成视觉 Prefab；要更新旧图时在页面配置写 `replace`，新图写进原文件，GUID、引用和导入设置不变，计划会列出哪些资源引用它；加 `--prune` 删除本页面上次导入、本次不再使用的文件（只删登记过且未被修改的文件）。设计稿换了新 PSD 时，加 `--adopt-manifest` 接管该页面旧导出包的登记表：像素相同的素材保持登记，旧稿独有的素材先列为 `ORPHAN`，确认后再 `--prune`。Unity 端另有 `AutoUI.Editor.AutoUiPrefabDump.DumpFromCommandLine`（把现有预制体的层级、位置、布局参数和脚本引用导出成 JSON）和 `AutoUiPreview.RenderFromCommandLine`（全屏面板加 `-autoUiCanvas 1080x1920`），供换皮时对照。

   导出包仍有待检查效果时，需加 `-autoUiAcceptReview` 表示已检查。执行前逐项核对计划依据的导出包、档案、登记表和项目素材，任何一项变化都拒绝执行。只修改登记过的文件。结果和项目校验写到 `import-plan.result.json`。

flappy_drop 隔离副本的实测记录见 [flappy_drop 导入试用](docs/usability/flappy-drop-import.md)。

## AI skill：auto-ui-import

切图之后的整理、导入、接入和验证由 AI 按这个 skill 完成。它是 Claude Code 的用户级 skill：安装一次后，在任何 Unity 项目目录打开 Claude Code，粘贴窗口第 3 步复制的指令（以 `/auto-ui-import` 开头）即可触发。

### 文件在哪里

| 位置 | 内容 | 是否在仓库 |
| --- | --- | --- |
| `skills/auto-ui-import/SKILL.md` | 主流程：准备 → 读懂界面 → 页面配置 → 导入计划 → Unity 执行 → 接入（含“换皮已有界面”“拆开被合并的分组”）→ 验证汇报 | 是，源文件 |
| `skills/auto-ui-import/reference/recipe.md` | 页面配置 `ui.recipe.json` 格式 | 是 |
| `skills/auto-ui-import/reference/profile.md` | 首次接入项目时怎么起草项目档案 `autoui.profile.json` | 是 |
| `tools/install_skill.ps1` | 安装脚本；打包时复制为发布目录的 `install-skill.ps1` | 是 |
| `dist/<版本>/AutoUI/skills/auto-ui-import/` | 打包时复制的副本 | 否（dist 不提交） |
| `dist/<版本>/AutoUI/cli/AutoUICli/` | 打包时生成的精简版 CLI | 否（dist 不提交） |
| `%USERPROFILE%\.claude\skills\auto-ui-import\` | 实际生效的安装位置，多一个 `tool.json` 和 `bin\AutoUICli\` | 否 |

skill 处理导出包的命令直接调用自己目录下的 `bin\AutoUICli\AutoUICli.exe`。精简版排除了 numpy、psd_tools、scipy、aggdraw 和 tkinter，需要它们的命令（`export`、`gui`、Photoshop 相关）会提示改用完整版。`tool.json` 由安装脚本生成，记录本机完整版 `AutoUI.exe` 和 Unity 包目录的绝对路径及版本，skill 切图、用 Photoshop 渲染和核对 Unity 包版本时用它。它因机器而异，仓库里已忽略（`skills/*/tool.json`）。

### skill 会做什么、在哪里停下来问

AI 自己完成：读导出包和参考图、写页面配置并起名、生成并逐项处理导入计划（命名、近似素材复用、整屏纯色遮罩等）、在 Unity 执行导入并运行项目校验、按项目写法接入面板、渲染预览与设计稿对比、汇报。

以下情况会先问你：首次在项目里加入 Auto UI 包和档案；拿不准的近似素材；改动项目公共代码或配置（图集定义、资源路径映射、Shared 资源）；替换已有、正在使用的界面；删除项目已有资产；提交。

项目自己的规范不写进 skill，写在各项目的档案里（`integration` 部分给 AI 读接业务的写法）。skill 保持通用。

### 安装与更新

- 使用发布版：运行发布目录里的 `install-skill.ps1`，会安装同目录的 skill，复制 `cli\AutoUICli` 进 skill，并指向同目录的 `AutoUI.exe`。两者版本不一致时安装失败。
- 修改 skill 后：改仓库里的源文件，然后用仓库脚本重新安装，不必重新打包（改了 Python 代码则要重新打包，精简版 CLI 才会更新）：

  ```powershell
  powershell -ExecutionPolicy Bypass -File tools/install_skill.ps1 -Exe dist/v0.8.0/AutoUI/AutoUI.exe
  ```

- 工具或 Unity 包有改动时要升版本号（`pyproject.toml`、`src/auto_ui/__init__.py`、`unity/com.rickit.autoui/package.json`），并发布 Unity 包。skill 比较项目 manifest 里的包版本和 `tool.json` 的版本来提醒升级。
- 安装脚本必须保存为带 BOM 的 UTF-8：Windows PowerShell 5.1 会把不带 BOM 的中文脚本按本地编码读取而解析失败。

## Unity 包：com.rickit.autoui

Unity 端的工具是一个**只含编辑器代码**的包，从 OpenUPM 安装，源码在本仓库 `unity/com.rickit.autoui/`。生成的 Prefab 只含 uGUI 组件，不依赖这个包，游戏包里没有 Auto UI 的代码。

```json
"scopedRegistries": [
  { "name": "package.openupm.com", "url": "https://package.openupm.com", "scopes": ["com.rickit.autoui"] }
],
"dependencies": { "com.rickit.autoui": "0.6.0" }
```

项目第一次接入时，AI 会按 skill 提出这两处改动并请你确认；包版本与 `AutoUI.exe` 一致，工具升级后 AI 会提醒改版本号。

| 工具 | 作用 |
| --- | --- |
| `AutoUiPlanImporter`（命令行，或菜单 **Tools → Auto UI → 执行导入计划…**） | 执行导入计划：核对输入哈希，写入、复用、改名、删除素材，生成或更新视觉 Prefab，更新页面登记表，运行项目工具与校验 |
| `AutoUiPrefabDump` | 把现有预制体的层级、画布坐标、锚点与尺寸、布局参数、图片、文字和脚本引用导出成 JSON，换皮时对照 |
| `AutoUiPreview` | 在不透明背景上渲染 Prefab，与设计稿对比 |

视觉 Prefab 的节点与对象对应关系记在页面登记表的 `nodes`（节点 ID → 对象路径）。重新导入按它找回原对象：fileID 和其他预制体对它的引用不变，改名的节点原地改名。业务脚本放在外层面板，用序列化字段引用节点，不需要运行时查找。

0.5 及以前的版本以 `Packages/com.autoui.pipeline` 嵌入项目，并在 Prefab 上挂 `AutoUiView`。迁移方法见包的 [CHANGELOG](unity/com.rickit.autoui/CHANGELOG.md)。

### 发布

源码在本仓库维护；公开仓库 [rickytheoldtree/com.rickit.autoui](https://github.com/rickytheoldtree/com.rickit.autoui) 按 RicKit 包的惯例，包放在 `Assets/RicKit/AutoUI/`。OpenUPM 会自己在这个子目录里找到 `package.json`，并把每个 semver tag 发布成一个版本，不需要单独的发布分支。发布步骤：

1. 升版本号（`pyproject.toml`、`src/auto_ui/__init__.py`、`unity/com.rickit.autoui/package.json` 三处一致），写 CHANGELOG。
2. 运行 `tools/sync_unity_package.ps1 -Repo <公开仓库路径>`，把包同步到公开仓库的 `Assets/RicKit/AutoUI/`。
3. 在公开仓库提交并推送 `main`，再打与版本号相同的 tag 并推送（例如 `git tag 0.6.0` 后 `git push origin 0.6.0`）。工作流 `Check release tag` 会核对 tag 和 `package.json`，不一致时失败。

## 验证记录

- Python：23 项关键验证通过，覆盖智能对象命名空间、嵌套坐标、缩放裁切、精确资源去重、原生结果回填，以及无源 PSD 组装、背景保留策略、点击边界和输出保护。
- Unity 2022.3.62f2 隔离项目：实际编译、生成 Prefab、坐标转换、九宫格边距转换、Button、Sprite GUID 和 Prefab local file ID 稳定性、待检查结果拦截和路径检查通过。
- Unity GPU 实际渲染与切图重组结果比较：测试页逐像素一致；真实 UI 页无像素超过 3/255 容差，最大通道差 1/255。
- EXE CLI 已独立执行导出。桌面窗口的自动视觉检查因 Computer Use 辅助进程启动失败而未完成。
- 七日签到：Unity 实际生成 105 节点、47 张纹理、3 个按钮；GraphicRaycaster 命中各自按钮，触发 3 个独立回调；产品预览入口在横向 GameView 下仍能显示三个按钮。Unity GPU 结果与组装预览的最大通道差为 1/255，无像素超过 3/255。源切图与 PSD 参考图仍有约 19.43% 像素超过 3/255，原稿效果待验收；没有接入游戏签到业务。
- 项目火山 PSB：6 张切图，重组差异在容差内。
- 用户提供的“最终版-背景-顶部高960.psd”：约 769 MB、1920×1920；v0.2 展开智能对象后导出 88 个资源、144 节点。**约 5.00% 像素超过 3/255 容差，仍受第三方特效/调整层/变换渲染限制，未通过原稿视觉验收。** 已成功生成 Unity 视觉 Prefab；Unity 渲染与切图重组一致。
- 该 PSD 外层没有独立文字层，但三个 HUD 智能对象内存在独立文字和组件。现已读取内部结构，保留原始文字元数据，并默认导出为图片。

## 开发与构建

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-build.txt
$env:PYTHONPATH = "$PWD\src"
.venv\Scripts\python -m unittest discover -s tests -v
.venv\Scripts\python -m auto_ui gui
powershell -ExecutionPolicy Bypass -File tools/build.ps1 -SkipInstall -DistPath dist/v0.8.0
powershell -ExecutionPolicy Bypass -File tools/install_skill.ps1 -Exe dist/v0.8.0/AutoUI/AutoUI.exe
.venv\Scripts\python tools/validate_unity.py <任一 Unity 2022.3 项目的 Library/PackageCache>
```

最后一行是 Unity 回归：在临时 Unity 工程里按计划导入、重新导入、改名、跨页面复用并渲染，检查 fileID、GUID、九宫格和渲染结果。

最后一行把仓库里的 skill 安装到当前用户，见 [AI skill：auto-ui-import](#ai-skillauto-ui-import)。

打包采用目录分发，避免科学计算依赖每次启动解压。构建依赖固定在 requirements-build.txt，当前完整环境记录在 requirements-lock.txt。原始 PSD、测试生成物、EXE、Unity 验证工程均不提交 Git。没有配置远程仓库或上传源文件。

协议详见 [docs/FORMAT.md](docs/FORMAT.md)。库能力边界可查 [psd-tools 官方文档](https://psd-tools.readthedocs.io/en/latest/)。
