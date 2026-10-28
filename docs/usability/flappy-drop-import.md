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
