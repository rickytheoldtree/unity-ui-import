# flappy_drop 签到换皮实跑反馈：skill 与工具的改进建议

2026-10-29；Unity 2022.3.62f2；Auto UI 0.5.0 导入，随后迁移到 0.6.0。

## 范围

- 样本：七日签到合并新稿（导出包 `七日签到 切图_autoui`，documentId `c7acca6d…`）。
- 做法：按 `auto-ui-import` skill 的“换皮已有界面”，页面配置只保留 8 个静态节点，`plan --no-prefab --prune`，然后用临时编辑器脚本改 `CheckInDayItem` 及其变体、`UICheckIn`。
- 结果：卡框、今日、已领取、第 7 天卡与设计稿逐像素对比无差异；项目的图集构建、压缩设置、美术校验和签到运行时检查（62 项）通过。flappy_drop 提交为 `b1297201`（换皮）和 0.6.0 迁移提交。

以下是实跑中遇到、需要人工绕过或容易出错的地方，按建议优先级排列。每条注明属于工具（EXE / Unity 包）还是 skill。

## 1. 导出包换了 PSD 时，没有迁移已有页面的办法（工具 + skill）

**现象**：这个页面之前用另一份导出包（旧稿）导入过，登记表 `UICheckIn.json` 的 `documentId` 是旧稿的。新稿生成计划直接报 `MANIFEST_OTHER_DOCUMENT`（`project_plan.py` 172 行，error），没有覆盖参数，skill 的错误代码表里也没有这一项。

**绕过**：手工把旧登记表移出项目再生成计划。

**副作用**：旧登记表里沿用到新稿的素材（`HeaderBanner`、`HeaderRibbon_Left/Right`、`HeaderBowStar`、`ClaimedMark`）这次是 `reuse`，不再登记；从此 Auto UI 不再管理它们，`--prune` 也不会清理。

**建议**：
- 工具：`plan --adopt-manifest`（或类似参数）——确认是同一页面的新稿时，接管旧登记表：沿用的素材保留登记，旧稿独有、本次不用的素材按 `ORPHAN` / `--prune` 处理。
- skill：在第 3 步表格加 `MANIFEST_OTHER_DOCUMENT` 的处理：先确认页面名没写错；是同一页面的新稿时用上面的参数，并在汇报里列出登记变化。

## 2. 档案里的图集收集目录是手抄的，和项目实际不一致时没人发现（工具 + skill）

**现象**：
- 档案的 `collectedFolders` 列了 `UI/CheckIn/Sprites`，但项目的 `UIAtlasBuilder` 里根本没有签到图集；`CheckIn_Main` 是早期手工建的，不受 `BuildBatch` 和项目校验管理。
- 这个手工图集最大尺寸 1024，新稿的图放进去后已经**拆成两页**，计划、导入、项目校验都没有报。补进 `UIAtlasBuilder` 后才由项目校验发现，改为 2048（1024×2048 单页）。
- 签到和每日任务的图集收集整个 `Sprites`，而档案的大图目录 `single` 正是 `UI/{module}/Sprites`。这两个模块以后导入大图会进图集。`SINGLE_IN_ATLAS` 只有真有大图时才报，档案本身的冲突更早就存在。

**建议**：
- 工具：计划开始时做档案自检，`single` 落在任一 `collectedFolders` 内时直接报警告（不必等出现大图）。
- 工具 / 档案格式：允许 `collectedFolders` 改为调用项目方法获取（例如 `"collectedFoldersFrom": "FlappyDrop.Editor.UIAtlasBuilder.CollectedFolders"`，Unity 执行时比对），避免手抄漂移。至少在 Unity 执行时核对：计划认为“进图集”的素材，执行后确实被某个 SpriteAtlas 收集。
- skill：第 0 步读档案时，提示核对 `collectedFolders` 与项目图集定义一致；第 6 步验证时确认目标图集被项目校验覆盖，不在覆盖范围时检查是否单页。

## 3. 换皮时“复用已有字段、不改业务代码”不总成立（skill）

**现象**：新稿把“已领取”做成一张整卡底图（在奖励和文字下面），而组件已有的 `goCollected` 是盖在上层的遮罩和勾。只能给 `CheckInDayItem` 加 `spriteCollected` 字段，按状态切换底图。一开始按 skill 的说法告诉用户“不用改业务代码”，后来才更正。

**建议**：skill 第 5 步“状态切换”补一句：状态是**换底图**（层级在内容之下）时，已有的显隐字段通常不够，需要给组件加 Sprite 字段；这属于业务代码改动，要在对照清单里列出、先征得同意。

## 4. Unity 2022.3 没有 `PrefabUtility.RemoveUnusedOverrides`（skill）

**现象**：删掉组件预制体里的旧节点（如 `Panel`）后，变体里指向它们的覆盖成了失效项（这次 9 条，其中 6 条在换皮前就已失效）。按习惯调用 `RemoveUnusedOverrides` 编译失败。

**建议**：skill 的“改预制体”给出 2022.3 可用的写法：
```csharp
var mods = PrefabUtility.GetPropertyModifications(root);
PrefabUtility.SetPropertyModifications(root, mods.Where(m => m.target != null).ToArray());
```
并提醒：结构改动后检查变体的失效覆盖。

## 5. 用户确认过的效果差异，每次都要重新确认（工具）

**现象**：导出包 `reviewRequired` 一直为真，每次生成计划都有 `REVIEW_REQUIRED`，每次执行都要加 `-autoUiAcceptReview`。

**建议**：用户在窗口或命令行确认一次后，把确认（含当时的对比结果哈希）写进导出包；导出包未变时不再报。

## 6. 组装报告的差异比例在换皮配置下不好解读（工具 / skill）

**现象**：只保留 8 个节点的组装包，报告 `VISUAL_DIFFERENCE`：“Photoshop 重组图仍有 1.64% 像素超过容差”。逐区域看，差异只在蝴蝶结和横幅边缘（最大 33/255），其他区域为 0。

**建议**：工具在报告里按节点给出差异最大的区域（节点 ID + 比例），或在排除子树后只对保留节点的区域统计；skill 说明换皮时怎么判断这个数字。

## 7. 预览不能按数据渲染状态（Unity 包）

**现象**：`AutoUiPreview` 只能渲染静态 Prefab。要看“今日 / 已领取 / 第 7 天两个奖励”等真实状态，只能写临时脚本实例化面板、填数据、渲染。

**建议**：`AutoUiPreview` 支持 `-autoUiSetup <静态方法全名>`，在渲染前调用项目提供的方法摆好示例状态（方法放在项目自己的 Editor 代码里）。

## 8. 0.6.0 迁移说明的细节（Unity 包 CHANGELOG + skill）

**现象**：迁移本身顺利（项目里没有挂 `AutoUiView` 的 Prefab；OpenUPM 上 0.6.0 可解析；`--no-prefab` 页面的登记表重新导入后只多了 `"nodes": {}`）。

**建议**：
- 说明里写明：不生成视觉 Prefab 的页面，“重新导入一次”只需重新生成并执行计划，没有其他变化。
- 写明要同时删除 `packages-lock.json` 里 `com.autoui.pipeline` 的嵌入包条目（Unity 会重写，但提交前最好手动去掉，避免中间状态）。
- skill 第 0 步可以给出 manifest 改动的最小 diff 示例：只在依赖里插入一行、在 OpenUPM scopes 末尾追加一项，不要重排已有条目。

## 9. 杂项

- 导入计划 JSON 是 UTF-8，Windows 控制台用 Python 直接打印中文时会乱码（`PYTHONIOENCODING=utf-8` 可解决）。不是工具问题，但 skill 里读计划的示例命令可以带上，避免 AI 误以为文件编码有问题。
- skill 的换皮流程里，“预览与设计稿逐区域对比”最好给出区分“导入问题”和“数据 / 本地化差异”（如 `Day` 与 `DAY`、`+100` 与 `x 500`、奖励数量）的判断方法，汇报时分开列。
