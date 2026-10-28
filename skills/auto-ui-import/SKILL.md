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
- **工具能判断的交给工具。** 素材落位、复用、命名冲突、GUID 保持都由 `plan` 和 Unity 导入完成，不要手动复制 PNG 或手改 `.meta`。
- **只改该改的。** 动手前先看 `git status`，不要碰用户已有的未提交改动。工具只写入登记过的文件；你写的业务代码也只限于本页面。
- **需要用户拍板的停下来问**，其余直接做完：
  - 首次在项目里加入 Auto UI 包和档案；
  - 近似素材是否复用（你看过两张图仍拿不准时）；
  - 改动项目公共代码或配置（图集定义、资源路径映射、Shared 资源）；
  - 替换已有、正在使用的界面；
  - 提交。
- **如实汇报。** 区分“已验证”“已完成但未验证”“没做”。

## 0. 准备

1. 找到工具。读本 skill 目录下的 `tool.json`，取得 `exe`（AutoUI.exe）和 `unityPackage`（Unity 包目录）。环境变量 `AUTO_UI_EXE` 优先。运行 `"<exe>" --version` 确认可用；下文用 `AutoUI.exe` 代指它。
2. 确认导出包：`AutoUI.exe inspect <导出包> --nodes`。报错就停下来告诉用户。
3. 确认 Unity 项目根目录（包含 `Assets`、`ProjectSettings`）。读 `ProjectSettings/ProjectVersion.txt` 得到 Unity 版本，编辑器一般在 `C:\Program Files\Unity\Hub\Editor\<版本>\Editor\Unity.exe`。
4. 找档案：在 `Assets` 下搜索 `autoui.profile.json`。找 Unity 包：优先看嵌入包 `Packages/com.autoui.pipeline/package.json`，其次看 `Packages/manifest.json` 里的 `com.autoui.pipeline` 条目。
   - **两者都在**：比较项目里包的版本和 `tool.json` 的 `version`。项目里的更旧时，告诉用户并提议用 `unityPackage` 目录整体替换嵌入包（保留 `.meta`），确认后再替换。然后继续。
   - **缺任何一个**：这是首次接入。按 [reference/profile.md](reference/profile.md) 阅读项目的资源规范、图集与压缩工具、UI 框架，起草档案。Unity 包用嵌入方式：把 `unityPackage` 目录复制到 `Packages/com.autoui.pipeline`，随项目提交，团队成员不依赖本机路径（生成的 Prefab 挂有包里的组件，缺包会丢脚本）。把档案草稿和嵌入包的做法给用户看，确认后再写入项目。

## 1. 读懂界面

1. `inspect --nodes` 的结果是完整节点树：`id`、`parentId`、`sourceName`（美术图层名）、`kind`、`rect`、`assetId`。
2. 看图：读导出包里的 `reference.png`（PSD 合成图）。要看一批节点，用 `AutoUI.exe sheet <导出包> -o <临时目录>\sheet.png [--unnamed | --nodes id,id]` 生成带节点 ID 的拼图，一次读完；单张切图在 `sprites/` 下，按 `assetId` 对应。
3. 读 `report.json`：`reviewRequired` 和 `comparison`（或组装包的 `sourceComparison`）。用户已在窗口里确认过还原效果；差异明显大时仍要在汇报里提一句。
4. 找出：参考背景（游戏画面、底部菜单等不属于本界面的部分）、遮罩、可点击元素、重复结构（如 DAY 1–7）、文字图层（按钮文字、数字、标题）。
5. 确定模块名和页面名：指令给了就用；没给就按项目已有模块和命名习惯判断（例如签到 → 模块 `CheckIn`，页面 `UICheckIn`），并在汇报里说明。

## 2. 页面配置并组装

1. `AutoUI.exe recipe-template <导出包> -o <导出包>\ui.recipe.json`（已有就直接改）。格式见 [reference/recipe.md](reference/recipe.md)。
2. 先填结构：
   - `name`：页面名。
   - `excludeSubtrees`：参考背景；`retainSubtrees`：被排除子树里要保留的遮罩等。
   - `nodes`：主要分组和容器起名；按钮设 `kind: "button"` 和 `fit: true`；重复结构用 `role` 标出（如 `dayItem`）。名字用项目习惯（flappy_drop 是英文 PascalCase），同一页面内唯一。
3. 组装：`AutoUI.exe compose <导出包> --recipe <导出包>\ui.recipe.json -o <导出包>_ui`。之后反复更新同一个目录。
4. 起名：`AutoUI.exe sheet <导出包>_ui --unnamed -o <临时目录>\unnamed.png`，读这张图，给每个图层名没有含义的节点起名（被排除的背景已不在组装包里）。共用同一张图的节点可以按位置加后缀，例如 `DayCardFrame_Day4`。写回配置后重新组装。

## 3. 导入计划

```
AutoUI.exe plan <组装包> --project <项目> --profile <档案> --module <模块>
```

读 `<组装包>\import-plan.json`（同名 `.html` 给人看），逐项处理后重新生成，直到只剩需要用户决定的事项：

| 代码 | 处理 |
| --- | --- |
| `NAME_UNCLEAR` | 回到页面配置给节点起名，重新组装和生成计划 |
| `NEAR_MATCH` | 把导出的图和项目素材并排读图比较。尺寸相同、肉眼看不出区别（只差渲染舍入）时，在页面配置给该节点加 `"reuse": "<项目素材路径>"` 并重新组装，计划会改为复用；内容不同就是误报，忽略。拿不准时问用户。在汇报里列出按配置复用了哪些 |
| `CROSS_SCOPE_DUPLICATE` | 其他模块已有同样的图。如实列出；移到 Shared 是项目改动，问用户 |
| `ATLAS_FOLDER_UNDEFINED` / `SINGLE_IN_ATLAS` | 图集规划问题。先看是不是整屏纯色遮罩这类图（读像素：只有一种颜色）：是就在配置里排除它，接入时用纯色 Image 代替；否则说明影响，改图集定义前问用户 |
| `BORDER_*` | 九宫格冲突，检查页面配置的 `border` |
| `REVIEW_REQUIRED` | 用户已确认过效果时可接受，导入时加 `-autoUiAcceptReview` |
| `ORPHAN` | 上次导入的素材本次不再使用；列给用户，不要自行删除 |
| `REUSE_INVALID` | `reuse` 指向的素材不存在、尺寸不同或不是单张 Sprite，改正配置 |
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
- **新界面**：按项目写法建面板预制体和脚本（基类、加载路径映射、按钮绑定、文字本地化），通过 `AutoUiView.Find(id 或唯一名字)` 找到节点。修改预制体用编辑器脚本（`PrefabUtility`）在 batchmode 下完成，不要手写 YAML。
- **模块已有、正在使用的界面**：先对比新旧结构，写出替换方案（哪些节点对应哪些已有组件、哪些文字要改成可本地化文字、需要改哪些脚本），交给用户确认后再动手。这类界面通常由数据驱动（奖励图标、数量、日期由组件按数据生成），新稿里对应的静态图不要照搬；接入通常是“换皮”：把现有预制体的图片换成导入的素材、按导入的位置调整布局，而不是整体嵌套视觉 Prefab。
- 被整组合并成一张图的节点（layout.json 里 `merged: true`，常因外发光、投影等效果）里含有图标和文字时，无法拆开复用，在方案里列出，请美术把效果层和内容拆开后重新切图。
- 文字目前仍是切图（工具尚未支持文字导出）。需要本地化的文字，按项目写法用文字组件替换对应图片节点，并在汇报里列出替换了哪些。

## 6. 验证并汇报

1. 让项目编译通过；运行档案 `validators` 以外、与本模块相关的项目检查（如果项目有）。
2. 渲染导入结果并对比。编辑器关着时运行：
   ```
   "<Unity.exe>" -batchmode -projectPath "<项目>" -executeMethod AutoUI.Editor.AutoUiPreview.RenderFromCommandLine -autoUiPrefab "<视觉或面板 Prefab>" -autoUiOut "<组装包>\unity-preview.png" -logFile "<组装包>\unity-preview.log"
   ```
   两张图背景相同，可以直接逐像素比较，也要读图确认没有错位、缺图、颜色异常。图集压缩会带来零散的单像素差异，属于正常；成片的差异要查原因。
3. 汇报：
   - 导入结果：新建、复用、重命名的素材数量，Prefab 路径；
   - 接入做了什么；
   - 需要用户决定或检查的事项；
   - 没做或没验证的部分。
4. 不要提交，除非用户要求。
