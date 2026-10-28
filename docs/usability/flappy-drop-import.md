# flappy_drop 导入试用：项目档案与导入计划（第 1 步）

2026-10-28；Unity 2022.3.62f2。对应 [项目适配设计](../ADAPTER_DESIGN.md) 第九节第 1 步。

## 范围

- 样本：七日签到，PS 原生渲染（只渲染需要 PS 的节点）后，用 `examples/checkin.recipe.json` 组装：105 节点、47 张素材。
- 项目：在 `.work/flappy_iso` 克隆 flappy_drop（提交 3ed2c0d2），复制 Library 缓存。flappy_drop 仓库本身没有修改。
- 档案：`examples/flappy_drop.profile.json`，复制到副本的 `Assets/FlappyDrop/Editor/AutoUI/autoui.profile.json`。

## 结果

| 步骤 | 结果 |
| --- | --- |
| 生成计划（`auto-ui plan`） | 2.4 秒，索引 Shared 与 UI 下 266 张 PNG。新建 46，复用 1（Shared 的 `BadgeAd.png`，像素完全一致）；错误 0 |
| 计划报告的问题 | 20 个无意义名称（如“组 1769”“圆角矩形 5 拷贝 3”），5 个近似素材（Shared 按钮的 TextFrame、TextGreen、IconRing，DailyQuest 的“选项1”），1 个大图进图集，1 个待检查效果 |
| Unity 执行计划 | Prefab 生成在 `UI/CheckIn/Components/UICheckIn_Visual.prefab`；47 个 Sprite 引用全部是本次登记的素材或 Shared 原资源，没有复制 BadgeAd |
| 项目自己的工具和校验 | `UIAtlasBuilder.BuildBatch`、`AndroidTextureCompression.ApplyBatch`、`ArtAssetVerification.Verify` 全部通过（收集 3315 项资源，无源图依赖） |
| 重复执行 | 新计划为保持 46、复用 1、新建 0；再次执行通过，Prefab GUID 不变 |
| 起名后重命名 | 页面配置给 3 个节点起名后，计划生成 3 个重命名；执行后文件改名，GUID 不变，登记表同步 |

## 计划发现的项目问题

- **全屏遮罩进了图集**：签到模块的旧图集 `CheckIn_Main` 收集整个 `Sprites` 目录，1080×1920 的半透明遮罩会被打进图集。计划报告为 `SINGLE_IN_ATLAS`。建议遮罩改用纯色 Image，在页面配置中排除这张图；或者在档案里为签到模块指定不被收集的单图目录。
- **现有签到素材没有精确匹配**：项目里 `UI/CheckIn/Sprites` 的旧图（内容框、勾、底等）与本次导出的像素都不一致，说明它们来自不同的导出方式。近似匹配也没有命中，需要人工判断是否替换。
- **名称**：20 张图的源图层名没有含义，先用 `UICheckIn_<节点ID>` 临时命名。页面配置起名后，下次导入会自动重命名并保留 GUID。

## 副本中的其他改动

Unity 打开克隆工程后，git 显示 56 个文件变化，逐项核对：

- 40 多个图集、Spine 资源只有换行符不同，内容一致。
- 3 个 Amazon `.unitypackage.meta` 被删除、`google-services-desktop.json.meta` 的 GUID 被重新生成：对应文件没有进 git，克隆里本来就缺，与导入无关。
- `Packages/manifest.json` 和 `packages-lock.json`：为试用加入 Auto UI 包。

导入实际新增的只有：签到 Sprites 下的素材、`Components` 下的视觉 Prefab、`Editor/AutoUI` 下的档案和登记表。

## 尚未完成

- 文字仍是图片（第 2 步），DAY 1–6 还没有做成组件（第 3 步）。
- 视觉 Prefab 还没有嵌入 `UICheckIn` 面板，也没有在 Unity 编辑器里人工查看。
- Unity 启动时提示 `.work is not a valid directory name`，不影响执行；后续可以把副本移到不以点开头的目录。
- 第 4 步的哈希校验已有基础（计划记录全部输入哈希，Unity 执行前逐项核对），但“输入变化后拒绝执行”还没有在 Unity 里实测。

## 按 skill 完整实跑（2026-10-28）

从原始导出包（七日签到，PS 渲染后）开始，严格按 `auto-ui-import` skill 操作，使用发布版 EXE 和安装到用户目录的 skill。隔离副本先恢复为干净状态，模拟首次接入。

| 步骤 | 做了什么 | 结果 |
| --- | --- | --- |
| 0 准备 | 读取 `tool.json`；项目里没有档案和 Auto UI 包 | 首次接入：写入档案和 manifest 条目（隔离副本，未经确认环节） |
| 1 读懂界面 | `inspect --nodes`、读参考图、按 sourceName 找结构 | 识别出游戏背景（排除）、遮罩、标题、三排日期格、两个按钮、关闭按钮、已领取勾 |
| 2 页面配置 | 先写结构并组装；`sheet --unnamed` 一张图看完 30 个无名节点并起名；再检查新建文件名，给“字”“上”“底座”等 10 个起名 | 新建素材全部是英文语义名 |
| 3 导入计划 | 5 个近似素材读图比较：4 个与 Shared 按钮图只差渲染舍入，用 `reuse` 复用；1 个误报。遮罩是整屏单色（黑 80%），排除，接入时用纯色 Image | 新建 41、复用 5、错误 0；只剩已确认的效果差异和 1 个误报 |
| 4 Unity 执行 | 命令行执行计划 | 项目的图集构建、压缩设置、美术目录校验全部通过 |
| 6 验证 | `AutoUiPreview` 渲染视觉 Prefab，与组装包 `preview.png` 对比 | 0.12% 像素差异超过 16 级，均为零散单像素（图集压缩），无错位缺图 |

实跑中发现并修复的问题：

- **复用的图集素材被渲染错**：复用的 Shared 按钮图带九宫格，导入器为“无九宫格”的节点建了 Sprite 变体，而变体按原图坐标去取已打包的图集纹理，取到别的图。修复：节点不切九宫格时直接用原 Sprite；需要变体时从源 PNG 纹理取图。
- **近似素材无法复用**：页面配置新增 `reuse` 字段。
- **预览渲染偏淡**：透明背景下 UI 混合会使 alpha 平方，外发光、投影变淡。预览改为渲染在与 `preview.png` 相同的不透明背景上。
- **工具只识别 PS 默认图层名**：skill 增加“计划干净后逐个检查新建文件名”的步骤。

### 第 5 步：接入方案（未执行，需确认）

签到已有正在使用的 `UICheckIn`。它由数据驱动：7 个 `CheckInDayItem`（第 7 天为多奖励变体），奖励图标和数量由 Shared 的 `RewardItem` 按 `RewardIcons` 生成，DAY 文字和按钮文字在运行时本地化。因此新稿不能整体嵌入，应按“换皮”处理：

| 新稿素材 | 对应现有部分 |
| --- | --- |
| `DayCardFrame`、`DayCardPanel` | `CheckInDayItem` 的 `imgBg`（spriteNormal）和内框 |
| `Day02`（今日高亮） | spriteToday 与 `goHalo`。但该节点因外发光被整组合并成一张图，含图标和文字，不能直接用；需要美术把发光和底框拆成独立图层，或改用底框加代码高亮 |
| `Day01Claimed`（灰色已领取卡） | 同样是整组合并图；已领取状态现用 `goCollected` 叠加 `ClaimedMark`，灰色底框需要美术单独提供 |
| `Day7CardFrame`、`Day7CardPanel` | `CheckInDayItem_MultiReward Variant` |
| 奖励图标、投影、数量（x500 等） | 不用：由 `RewardItem` 动态生成。若新稿图标比 `RewardIcons` 新，更新 Shared 图标属于项目改动 |
| DAY N、Claim、Claim 2x、Check-In 文字图 | 改为 TMP + `LocalizedText`（现有 key 如 `check_in_day`、`double_collect`、`collect_again`；缺的 key 需补进语言表），字体材质用 Shared/Fonts |
| 按钮底、面、高光，`BadgeAd` | `btnCollect`、`btnDouble` 的图片，其中 4 张已复用 Shared |
| 标题丝带、横幅、蝴蝶结 | 面板标题区静态图 |
| 关闭按钮 | 面板关闭按钮（`IconRing` 已复用 Shared） |
| 遮罩 | 纯色 Image，黑色 80% |

结论：对已有的数据驱动界面，导入的价值是按规范落位素材、复用 Shared、提供准确的位置和尺寸；接入是修改现有预制体的图片和布局，而不是嵌套整张视觉 Prefab。新界面可以按 skill 的“新界面”路径整体嵌套。
