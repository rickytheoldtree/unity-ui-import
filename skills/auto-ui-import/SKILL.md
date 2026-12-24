---
name: auto-ui-import
description: 把 Auto UI 导出包（PSD 切图结果，含 layout.json）整理并导入 Unity 项目：起草页面配置、按项目档案生成导入计划、在 Unity 执行导入、接入业务面板并验证。用户粘贴以 /auto-ui-import 开头的指令，或提到“Auto UI 导出包”“切图包导入项目/Unity”时使用。
---

# Auto UI 导入

用户已经在 Auto UI 窗口里完成切图（必要时用 Photoshop 渲染）并确认还原效果。你负责剩下的全部工作：整理、导入、接入、验证、汇报。

指令格式（来自 Auto UI 窗口的“复制给 AI 的指令”）：

```
/auto-ui-import
导出包：<目录>
Unity 项目：<目录，可省略，默认当前工作目录>
模块：<例如 CheckIn，可省略，由你判断>
```

## 原则

- **项目规范以项目档案为准。** 档案是 Unity 项目内的 `autoui.profile.json`。不要凭印象套用其他项目的写法。
- **工具能判断的交给工具。** 素材落位、复用、替换旧图、命名冲突、GUID 保持都由 `plan` 和 Unity 导入完成，不要手动复制 PNG 或手改 `.meta`。换皮要覆盖旧图时用页面配置的 `replace`，不要写脚本直接覆盖：绕过 `plan` 就没有查重，也没有登记。
- **能少一张图就少一张。** 项目里已有同款就复用，前提是样式确实一样。
- **只改该改的。** 动手前先看 `git status`，不要碰用户已有的未提交改动。工具只写入登记过的文件；你写的业务代码也只限于本页面。
- **需要用户拍板的停下来问**，其余直接做完：
  - 首次在项目里加入 Auto UI 包和档案；
  - 近似素材是否复用（你看过对比图仍拿不准时）；
  - 改动项目公共代码或配置（图集定义、资源路径映射、Shared 资源）；
  - 替换已有、正在使用的界面；
  - 提交。
- **如实汇报。** 区分“已验证”“已完成但未验证”“没做”。

## 0. 准备

1. 找到工具。本 skill 目录下的 `bin\AutoUICli\AutoUICli.exe` 是随 skill 安装的精简版 CLI，处理已有导出包的命令（`inspect`、`sheet`、`recipe-template`、`compose`、`plan`）都用它；运行 `"<它>" --version` 确认可用，下文用 `AutoUICli.exe` 代指它。它不含 PSD 解析，切图和 Photoshop 渲染要用完整版：读本 skill 目录下的 `tool.json`，`exe` 是完整版 AutoUI.exe（环境变量 `AUTO_UI_EXE` 优先），下文用 `AutoUI.exe` 代指它；`unityPackage` 是 Unity 包目录，`version` 是工具版本。
2. 确认导出包：`AutoUICli.exe inspect <导出包> --nodes`。报错就停下来告诉用户。
3. 确认 Unity 项目根目录（包含 `Assets`、`ProjectSettings`）。读 `ProjectSettings/ProjectVersion.txt` 得到 Unity 版本，编辑器一般在 `C:\Program Files\Unity\Hub\Editor\<版本>\Editor\Unity.exe`。
4. 找档案：在 `Assets` 下搜索 `autoui.profile.json`。找 Unity 包：`Packages/manifest.json` 的 `dependencies` 里应有 `com.rickit.autoui`（从 OpenUPM 安装），`scopedRegistries` 里 `package.openupm.com` 的 `scopes` 应包含 `com.rickit.autoui`。包只含编辑器工具，生成的 Prefab 不依赖它。
   - **两者都在**：比较 manifest 里的版本和 `tool.json` 的 `version`。项目里的更旧时，告诉用户并提议改版本号，确认后再改。然后继续。
   - **项目里有旧的嵌入包 `Packages/com.autoui.pipeline`**：这是 0.5 及以前的做法。提议迁移：删除该目录，按下一条加 OpenUPM 依赖；如果有 Prefab 挂着旧的 `AutoUiView` 组件，先去掉它（否则会变成丢失的脚本），再把该页面重新导入一次，让登记表记下节点路径。确认后再做。
   - **缺任何一个**：这是首次接入。按 [reference/profile.md](reference/profile.md) 阅读项目的资源规范、图集与压缩工具、UI 框架，起草档案；在 manifest 里加 `"com.rickit.autoui": "<tool.json 的 version>"`，并在 `package.openupm.com` 的 scopes 里加 `com.rickit.autoui`（没有这个源就新建，格式见包的 README）。把档案草稿和 manifest 改动给用户看，确认后再写入项目。
   - 该版本还没在 OpenUPM 上（Unity 解析包失败）时，可以临时用 `"file:<tool.json 的 unityPackage>"` 测试，但这是本机路径，不能提交；测完改回版本号。
   - 改 manifest 只做最小改动：依赖里插入一行、scopes 末尾追加一项，不要重排已有条目。
5. 核对档案的 `placement.collectedFolders` 与项目实际的图集定义（图集构建工具、`.spriteatlas`）一致：档案是手抄的，项目改过图集后可能没跟着改。不一致时告诉用户并提议更新档案。

## 1. 读懂界面

1. `inspect --nodes` 的结果是完整节点树：`id`、`parentId`、`sourceName`（美术图层名）、`kind`、`rect`、`assetId`。
2. 看图：读导出包里的 `reference.png`（PSD 合成图）。要看一批节点，用 `AutoUICli.exe sheet <导出包> -o <临时目录>\sheet.png [--unnamed | --nodes id,id]` 生成带节点 ID 的拼图，一次读完；单张切图在 `sprites/` 下，按 `assetId` 对应。
3. 读 `report.json`：`reviewRequired` 和 `comparison`（或组装包的 `sourceComparison`）。用户已在窗口里确认过还原效果；差异明显大时仍要在汇报里提一句。这个比例针对整份 PSD，组装包排除了部分节点时，裁出保留节点的区域看源导出包的 `difference.png`，判断差异是否落在要用的图上。
4. 找出：参考背景（游戏画面、底部菜单等不属于本界面的部分）、遮罩、可点击元素、重复结构（如 DAY 1–7）、文字图层（按钮文字、数字、标题）。
5. **确定稿子与游戏的对应关系。** 美术切图不一定按游戏比例出，可能只切局部，也可能有自己的发挥。不要默认“稿子 1px = 游戏 1 单位、稿子画布 = 屏幕”：
   - **参照框**：稿子画布对应游戏里的哪个节点（整屏、某个面板、某个入口或卡片）。只切局部时 `CANVAS_MISMATCH` 属于正常；参照框外的内容（展示用底色、示意背景）排除。
   - **比例和原点**：新界面以档案的 `canvas` 为准。参照框是已有节点时，找一个稿子和游戏里都有的元素（横幅、按钮、边框、图标），算出 `比例 = 游戏里的尺寸 / 稿子里的尺寸`，再拿第二个元素复核位置和尺寸。两者对不上（相差超过约 3%），说明稿子不是等比切的或元素本身改了，问用户；没有可对照的元素时也问用户，不要按画布硬套。
   - 比例和贴图分辨率分开看：稿子按 2 倍等出图时，节点尺寸按比例换算；贴图要不要缩小导入单独判断，在汇报里写明。
   - 游戏里有、稿子里没有的节点（锁、红点、粒子、角标）默认保持原样，不要因为稿子里没有就删掉。
   - 把结论写下来，例如“256×256 = CheckIn/ImgBg 内部，1px = 1 单位，游戏中整体 ×0.8”。后面的坐标换算、预览对比和汇报都用它。
6. 确定模块名和页面名：指令给了就用；没给就按项目已有模块和命名习惯判断（例如签到 → 模块 `CheckIn`，页面 `UICheckIn`），并在汇报里说明。

## 2. 页面配置并组装

1. `AutoUICli.exe recipe-template <导出包> -o <导出包>\ui.recipe.json`（已有就直接改）。格式见 [reference/recipe.md](reference/recipe.md)。
2. 先填结构：
   - `name`：页面名。
   - `excludeSubtrees`：参考背景；`retainSubtrees`：被排除子树里要保留的遮罩等。
   - `nodes`：主要分组和容器起名；按钮设 `kind: "button"` 和 `fit: true`；重复结构用 `role` 标出（如 `dayItem`）。名字用项目习惯（flappy_drop 是英文 PascalCase），同一页面内唯一。
3. 组装：`AutoUICli.exe compose <导出包> --recipe <导出包>\ui.recipe.json -o <导出包>_ui`。之后反复更新同一个目录。
4. 起名：`AutoUICli.exe sheet <导出包>_ui --unnamed -o <临时目录>\unnamed.png`，读这张图，给每个图层名没有含义的节点起名（被排除的背景已不在组装包里）。共用同一张图的节点可以按位置加后缀，例如 `DayCardFrame_Day4`。写回配置后重新组装。

## 3. 导入计划

```
AutoUICli.exe plan <组装包> --project <项目> --profile <档案> --module <模块>
```

读 `<组装包>\import-plan.json`（同名 `.html` 给人看）。有近似、复用或替换的素材时还会生成 `import-plan.compare.png`：每行依次是新图、项目里的图、两者的差异，一次读完再做决定。逐项处理后重新生成，直到只剩需要用户决定的事项：

| 代码 | 处理 |
| --- | --- |
| `NAME_UNCLEAR` | 回到页面配置给节点起名，重新组装和生成计划 |
| `REUSE_DECISION` | 项目里已有同款（允许尺寸、透明边不同），必须决定。看对比图：确实一样就在页面配置给该节点加 `"reuse": "<项目素材路径>"`；有意不同（例如细节更新）就写 `"reuse": false` 新建，或用 `replace` 更新旧图。拿不准时问用户。在汇报里列出复用了哪些、哪些看过后仍新建 |
| `NEAR_MATCH` | 相近但有可见差别（描边、阴影、文字、状态）。看对比图，样式一样就写 `reuse`，否则忽略 |
| `CROSS_SCOPE_DUPLICATE` | 其他模块已有同样的图。如实列出；移到 Shared 是项目改动，问用户 |
| `REUSE_STRETCHED` / `REUSE_ENLARGED` | 复用的素材会变形或放大发虚。另选素材，或改回新建 |
| `REPLACE_SHARED` / `REPLACE_OTHER_PAGE` | 要替换的文件还被别处使用，替换后都会变。确认这些地方都该换；只想改本页面时去掉 `replace` 改为新建，再改本页面的引用。范围不明确时问用户 |
| `REPLACE_SIZE` | 新旧尺寸不同，接入时逐个核对引用它的节点（素材条目的 `usedBy`）的尺寸 |
| `REPLACE_BORDER` | 原九宫格放不进新图，在页面配置写新的 `border` |
| `REPLACE_DUPLICATE` | 项目里已有同款，改为引用那张、不替换，可以少一张图 |
| `REPLACE_INVALID` | `replace` 指向的文件不存在或不是单张 Sprite，或新旧图不是一对一，改正配置 |
| `ATLAS_FOLDER_UNDEFINED` / `SINGLE_IN_ATLAS` | 图集规划问题。`SINGLE_IN_ATLAS` 不带节点时是档案本身的冲突（大图目录在图集收集范围内），告诉用户，提议改档案或图集定义。带节点时先看是不是整屏纯色遮罩这类图（读像素：只有一种颜色）：是就在配置里排除它，接入时用纯色 Image 代替；否则说明影响，改图集定义前问用户 |
| `BORDER_*` | 九宫格冲突，检查页面配置的 `border`（可拉伸的底框、进度条在这里写九宫格，不用重新切图） |
| `REVIEW_REQUIRED` | 用户已确认过效果时可接受，导入时加 `-autoUiAcceptReview` |
| `ORPHAN` | 上次导入的素材本次不再使用；列给用户，不要自行删除 |
| `MANIFEST_OTHER_DOCUMENT` | 该页面的登记表来自另一份导出包。先确认页面名没写错；确认是同一页面的新稿（例如设计改版）后加 `--adopt-manifest`：像素相同的素材保持登记，旧稿独有的素材列为 `ORPHAN`，本次不会删除。汇报里列出登记的变化 |
| `ADOPT_PREFAB` | 旧视觉 Prefab 不能由新稿接管。换皮用 `--no-prefab`；要生成新的视觉 Prefab 就换页面名，问用户 |
| `REUSE_INVALID` | `reuse` 指向的素材不存在、不是单张 Sprite 或正要被替换，改正配置 |
| 任何 `error` | 必须解决，否则 Unity 会拒绝执行 |

工具只能识别 Photoshop 的默认图层名。计划干净后，还要逐个看一遍新建素材的目标文件名：取自图层名但含义不清（如“字”“上”“底座”）、带乱码或不符合项目命名习惯的，读图后在页面配置里起名再重新生成。

## 4. 在 Unity 执行

1. 检查该项目的 Unity 编辑器是否开着：项目里存在 `Temp/UnityLockfile` 且能看到 Unity 进程时视为开着。
   - **关着**：
     ```
     "<Unity.exe>" -batchmode -projectPath "<项目>" -executeMethod AutoUI.Editor.AutoUiPlanImporter.ApplyFromCommandLine -autoUiPlan "<计划路径>" [-autoUiAcceptReview] -logFile "<组装包>\unity-import.log"
     ```
     用后台方式运行，首次打开项目可能要几分钟。
   - **开着**：请用户在 Unity 菜单 **Tools → Auto UI → 执行导入计划…** 选择计划文件。
2. 读 `<计划同名>.result.json`：`ok` 和每个 `checks`（档案里的项目工具和校验）。失败时读日志中的异常，判断是导入问题还是项目原有问题。
3. 用 `git status` 核对新增文件只在计划列出的位置。

## 5. 接入业务

先读档案的 `integration` 部分和其中提到的项目文档，再看本模块已有的面板预制体和脚本。

- **生成的视觉 Prefab 属于工具，重新导入会更新它。** 业务部分放在外层面板里：外层面板嵌套视觉 Prefab，不要直接修改视觉 Prefab 内部（改动会在下次导入时被覆盖）。
- **新界面**：按项目写法建面板预制体和脚本（基类、加载路径映射、按钮绑定、文字本地化）。脚本用序列化字段引用节点：编辑器脚本按页面登记表的 `nodes`（节点 ID → 视觉 Prefab 里的对象路径）找到对象后赋值。修改预制体用编辑器脚本（`PrefabUtility`）在 batchmode 下完成，不要手写 YAML，也不要改动视觉 Prefab 的层级（重新导入靠这些路径找回对象）。
- **模块已有、正在使用的界面**：按下面的“换皮已有界面”做。这类界面通常由数据驱动（奖励图标、数量、日期由组件按数据生成），新稿里对应的静态图不要照搬；接入是把现有预制体的图片换成导入的素材、按设计稿调整布局，而不是整体嵌套视觉 Prefab。
- 被整组合并成一张图的节点（layout.json 里 `merged: true`，报告里有 `AUTO_MERGED`）通常是导出器为保住分组效果合并的，PSD 本身没有合并。要拆开时见下文“拆开被合并的分组”。

### 换皮已有界面

1. **读现有结构**：
   ```
   "<Unity.exe>" -batchmode -projectPath "<项目>" -executeMethod AutoUI.Editor.AutoUiPrefabDump.DumpFromCommandLine -autoUiPrefab "<面板.prefab>;<组件.prefab>" -autoUiOut "<目录>" -autoUiCanvas <设计宽>x<高> -logFile "<目录>\dump.log"
   ```
   每个节点给出画布坐标、锚点和尺寸设置、图片、文字、布局组件参数、嵌套预制体和脚本字段引用。再读组件脚本，弄清哪些由数据驱动。
2. **逐项对照新稿**，把差异列给用户确认后再动手，例如：去掉的底板、合并的状态图、文案与本地化 key 不同、数据格式与设计稿不同（如 `+500` 与 `x500`）、奖励数量与设计稿示意不同、要删除的旧效果（如旋转光）。能沿用的项目素材（Shared 按钮等）直接沿用，不必问。
   每处差异先归类，再决定怎么处理：
   - **有意改动**（换主体图、换配色、改结构）：照做。
   - **示意内容**（占位文字、示例数字和奖励、展示背景）：忽略，用真实数据和本地化。
   - **与同类元素的一致性冲突**（比同一排其他入口的横幅低几像素、与已有素材只差几像素、描边材质和同类元素不同）：列给用户，默认保持一致，汇报里写明没有照搬设计稿的地方。
3. **只导入要用的图，并决定每张怎么落地**：页面配置用 `excludeSubtrees: [<画板根>]` 加 `retainSubtrees: [<要用的节点>]`，只保留静态美术并命名；计划加 `--no-prefab`（不生成视觉 Prefab）和 `--prune`（删除本页面上次导入、本次不用的文件）。每张图三选一：
   - 界面上原来那张图整体换新样子：给节点写 `"replace": "<旧图路径>"`。旧图的路径从第 1 步的预制体结构里取。新图写进旧文件，GUID、引用、压缩设置和九宫格都保留，预制体不用改引用；尺寸变了才要调节点。
   - 项目里已有同款：写 `reuse`，接入时引用那张。素材条目的 `rects` 是考虑了它的尺寸和透明边之后、应在稿子里占的矩形，按它摆放；`sliced` 为 true 时用 Sliced。
   - 都不是：不写，新建。
   只替换用户要求改的部分。`plan` 报 `REPLACE_SHARED` 时说明旧图是公用的，先确认范围。
4. **改预制体**：在项目里写一个临时编辑器脚本（例如 `Assets/Editor/<Page>Reskin.cs`），用 `PrefabUtility.LoadPrefabContents` 修改并保存，batchmode 执行；完成后删除这个脚本，不要留在项目里。
   - 位置先按第 1 节的对应关系把稿子坐标换成参照框内的坐标（以参照框为原点、乘以比例），再保留元素原有的锚点和轴心换算：`sizeDelta = 目标尺寸/缩放 − (anchorMax−anchorMin)×父尺寸`，`anchoredPosition = 轴心在父节点里的位置 − 按轴心插值的锚点位置`。注意父节点和自身的 `localScale`。
   - 布局组会覆盖子节点位置：要么调它的参数（间距、单元尺寸、内边距），要么在确认不影响适配后停用。
   - 状态切换（今日、已领取等）尽量复用脚本已有的字段（如 `goHalo`、`goCollected`），避免改业务代码。但新稿把状态做成**换底图**（层级在奖励和文字之下）时，已有的显隐字段通常不够，要给组件加 Sprite 字段按状态切换：这是业务代码改动，在第 2 步的对照清单里列出，征得同意后再做，不要先说“不用改代码”。
   - 嵌套预制体：结构改动改在组件预制体本身；变体里不能移动继承来的子节点，可以加组件（如 `LayoutElement.ignoreLayout`）。
   - 删掉组件预制体里的节点后，检查变体里指向它们的失效覆盖并清掉。`PrefabUtility.RemoveUnusedOverrides` 在 Unity 2022.3 不存在，改用：
     ```csharp
     var mods = PrefabUtility.GetPropertyModifications(root);
     PrefabUtility.SetPropertyModifications(root, mods.Where(m => m.target != null).ToArray());
     ```
5. **预览**：在同一个临时脚本里实例化面板，按真实配置填入示例状态（奖励图标、今日、已领取），渲染成 PNG，与设计稿逐区域对比后再交给用户。局部稿用参照框尺寸作 `-autoUiCanvas`；参照框带缩放时，先把预览缩放回稿子比例再对比，可以在小范围内平移搜索，确认最佳偏移为 0。差异分两类汇报：导入问题（错位、缺图、颜色、层级）要修；数据与本地化差异（如 `Day` 与 `DAY`、`+100` 与 `x 500`、奖励数量）来自真实配置，是第 2 步已确认过的，单独列出。

### 拆开被合并的分组

智能对象默认整体导出：美术把想一起切的内容合并成智能对象来表达“这是一张图”，不要拆开。确实要拆开某个智能对象时，在切图配置给它写 `"expand": true`，同样导出到原目录。

1. 在 `report.json` 的 `AUTO_MERGED` 和 `source-layers.json` 里找出分组和触发原因（分组自身的样式、透明度、蒙版或剪贴层）。
2. 写切图配置 `{"schemaVersion": 1, "nodes": {"<分组 ID>": {"merge": false, "effectsOn": ["<承载分组轮廓的子层 ID>"]}}}`。分组样式（如外发光）在 Photoshop 里按“当前可见内容的轮廓”计算：`effectsOn` 列出的子层渲染时保留分组样式（例如卡片底框得到外发光），其余子层渲染时临时关掉，避免每个子层各自发光。
3. **导出到原来的导出目录**（导出包身份跟目录走，换目录会被当成另一个界面），再运行 `AutoUI.exe photoshop-render <导出包>`（需要本机 Photoshop）。
4. 用 `sheet --nodes` 读图确认拆出来的图正确。剪贴层（如整卡灰色叠加）不会保留，接入时用同形状加颜色重现。
- 文字目前仍是切图（工具尚未支持文字导出）。需要本地化的文字，按项目写法用文字组件替换对应图片节点，并在汇报里列出替换了哪些。

## 6. 验证并汇报

1. 让项目编译通过；运行档案 `validators` 以外、与本模块相关的项目检查（如果项目有）。确认素材所在的图集被项目的图集构建和校验覆盖；手工建的图集不受项目校验管理，要检查它没有因为新图超出最大尺寸而拆成多页。
2. 渲染导入结果并对比。编辑器关着时运行：
   ```
   "<Unity.exe>" -batchmode -projectPath "<项目>" -executeMethod AutoUI.Editor.AutoUiPreview.RenderFromCommandLine -autoUiPrefab "<视觉或面板 Prefab>" -autoUiOut "<组装包>\unity-preview.png" -logFile "<组装包>\unity-preview.log" [-autoUiCanvas 1080x1920]
   ```
   全屏拉伸的面板根节点没有固定尺寸，要用 `-autoUiCanvas` 指定设计画布。
   两张图背景相同，可以直接逐像素比较，也要读图确认没有错位、缺图、颜色异常。图集压缩会带来零散的单像素差异，属于正常；成片的差异要查原因。
3. 汇报：
   - 导入结果：新建、复用、重命名的素材数量，Prefab 路径；
   - 稿子与游戏的对应关系：参照框、比例，以及据哪些元素得出；
   - 接入做了什么，其中按一致性没有照搬设计稿的地方；
   - 需要用户决定或检查的事项；
   - 没做或没验证的部分。
4. 不要提交，除非用户要求。
