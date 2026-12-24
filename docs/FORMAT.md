# layout.json v1：引擎无关的 UI 中间格式

编码 UTF-8，schemaVersion=1。消费者必须拒绝未知主版本。

## 坐标、尺寸、顺序

- 所有 rect 均是 **文档画布绝对坐标**，原点左上，X 向右、Y 向下，单位像素。
- `width/height` 是文档尺寸；不隐含引擎 Canvas、像素密度或设备分辨率。
- `nodes` 按从后到前的深度优先顺序排列，父节点始终先于子节点。普通分组必须在原稿里连续堆叠；需要跨分组混合时导出器合并最小依赖容器。
- `rect` 是该节点实际布局/切图覆盖矩形；PNG 尺寸必须等于其宽高。
- `layoutRect` 是 PSD 源图层的原始逻辑矩形；`trimOffset = rect.xy - layoutRect.xy`，不能丢弃。
- 切图已烘焙图层透明度；当前 opacity 固定为 1，消费者不得再次叠乘 PSD 原始透明度。
- 空的 parentId 表示文档根，不代表坐标已经变成本地坐标。

## 文档字段

| 字段 | 含义 |
| --- | --- |
| documentId | 文档稳定身份，与图层名字无关 |
| sourceSha256 | 源文件内容摘要，用来判断原生渲染结果是否过期 |
| origin / units / colorSpace | 固定 topLeft / px / sRGB |
| drawOrder | 固定 backToFront |
| renderBackend | psd-tools、photoshop 或 hybrid（仅部分节点由 PS 重渲染），消费者无需分支 |
| reviewRequired / issues | 是否存在未验收效果；消费者默认应要求先检查报告 |
| nodes | 扁平节点列表，以 id、parentId 构成树 |

## 节点字段

`id` 是节点稳定身份。嵌入文档通过智能对象实例 ID 形成命名空间，例如 l_293__l_935；不是把嵌入文档的 layer ID 直接用作全局 ID。`name` 是可选语义别名，`sourceName`/`sourcePath` 保留美术命名。Unity 对象显示 name；节点 id 与对象的对应关系记在项目里的页面登记表（`nodes`：id → 视觉 Prefab 内的对象路径），重新导入据此找回原对象。

`assets` 是独立图片资源表，包含 id/file/width/height/contentSha256/nodeIds/usageCount。节点通过 `assetId` 和相对路径 `asset` 引用图片；多个节点可共用一个资源。资源身份根据尺寸及规范化 RGBA 字节计算，完全透明像素的 RGB 归零，其他像素不做近似合并。内容改变会产生新资源，不会改变节点 ID。v1 的 img_l_ID 路径仍可由 Unity 导入，但 v0.2 导出使用 img_r_SHA256。

`kind` 为 group/image/button/text。`asset` 是导出目录内相对 PNG 路径，禁止绝对路径、反斜杠与 `..`。图片允许携带原始 `text` 元数据，只有显式 kind=text 才转换为引擎文字。

`border` 为 [left, top, right, bottom]，单位切图像素。Unity Sprite.border 顺序为 left/bottom/right/top，适配器负责转换；Godot StyleBoxTexture、Cocos Sprite Sliced 也需要各自映射。

`anchor` 指定 topLeft/topRight/bottomLeft/bottomRight/center/stretch。描述参考画布下的定位意图，不包含列表、弹性布局、安全区或完整响应式约束。

`text` 包含 content/font/fontSize/color/alignment，可额外包含 runs、transform 等源元数据。字体用 PostScript 名称引用，由引擎映射实际字体资源；不能假定 Photoshop 字体与引擎字体完全相同。首版 Unity 消费基础单样式，其余信息供后续适配和人工校对。

`merged=true` 表示整个源分组已作为一张图导出，子层只存在于 source-layers.json，不应再次生成渲染节点。

`nativeReasons` 列出该切图需要 Photoshop 原生渲染的原因：effects/adjustment/blendMode/maskFeather/vectorFill/groupEffects（被拆开的上层分组的样式要作用到它）。`hideEffectsOf` 列出渲染该切图时要临时关掉样式的上层分组 layer ID，见切图配置的 `effectsOn`。空列表表示切图只用到 PSD 已存储的像素，psd-tools 结果与 PS 一致，PS 任务会跳过它。没有此字段的旧包全部交给 PS。

`smartExpanded=true` 表示智能对象转换成布局容器，内部节点随后生成。`sourceLayerPath` 是逐个嵌入文档的智能对象 ID 链加最终层 ID；普通分组不用额外加入链。`sourceTransform` 为 [scaleX,scaleY,translateX,translateY]，将该源文档的坐标映射到主画布。`sourceCanvas` 是源文档尺寸，`sourceClip` 是主画布中的有效裁切区域。`sourceClipLayerIds` 记录原生渲染基底时须一起保留的直接剪贴层。引擎组装已使用烘焙后的全局 rect，不应再次应用 sourceTransform。

## Unity 映射

固定点锚点 a=(ax,ay)、中心 pivot 下，相对父矩形：

```text
left = child.x - parent.x
top = child.y - parent.y
anchoredX = left + child.width/2 - ax*parent.width
anchoredY = -top - child.height/2 + (1-ay)*parent.height
```

根父矩形为 [0,0,document.width,document.height]。伸展锚点由四边边距转换，不能直接设置固定 sizeDelta。默认 images 关闭 raycastTarget，仅 Button 的目标 Graphic 响应输入；组装配置可显式设置 `raycastTarget=true`，例如阻挡弹窗背后的点击。

Unity 以 PNG 内容摘要索引 SharedSprites 纹理。相同纹理和九宫格设置共用 Sprite；不同九宫格通过单独 Sprite .asset 引用同一 Texture，避免重复 PNG 与导入边距互相覆盖。

## 后续引擎适配

- Cocos Creator：遍历节点创建 UITransform 和 Sprite/Label/Button，减去父矩形后，再将左上原点转换为该版本的锚点坐标；资源身份基于 documentId+id。
- Godot：使用 Control/TextureRect/Label/Button，父子位置用两个全局矩形之差；NinePatchRect 映射 border；以 PackedScene 保存。
- 引擎适配器分别维护自己的资源索引、GUID/UID 和增量更新策略，不能把 Unity meta 信息写回通用 layout。
- 以上为适配契约，当前交付只包含 Unity 实现。新增适配器不要求美术重新导出 PSD。

## 组装配置 ui.recipe.json

此配置用于已有导出包，不重新读取 PSD。与第一步切图配置分开，便于快速整理组件和重复导入。

```json
{
  "schemaVersion": 1,
  "id": "checkin",
  "name": "UICheckIn",
  "sourceDocumentId": "当前导出包的documentId",
  "excludeSubtrees": ["l_background"],
  "retainSubtrees": ["l_dim"],
  "nodes": {
    "l_claim": {"name": "ClaimButton", "kind": "button", "fit": true},
    "l_dim": {"name": "Backdrop", "raycastTarget": true}
  }
}
```

- `id` 是同一源文档下的组装方案身份。衍生 documentId 由源 documentId 和配置 id 确定；只改组件名字或输出路径不会改变身份。
- `sourceDocumentId` 防止把某页配置误用到另一页。示例节点 ID 必须替换成当前包中的真实 ID。
- `excludeSubtrees` 排除节点及后代；`retainSubtrees` 让指定子树在被排除的祖先内仍保留，并挂回最近保留祖先。全局坐标不变，保留规则优先。
- `nodes` 支持 `name/kind/fit/visible/role/raycastTarget/border/reuse/replace`。`border` 覆盖切图配置里的九宫格。`reuse` 是项目内的 PNG 路径，导入计划会改为复用该素材（尺寸可以不同），`false` 表示看过同款后仍新建。`replace` 是项目内的 PNG 路径，导入计划会用新图覆盖它并保留 GUID 和导入设置。`role` 为 AI 或后续组件处理保留提示，当前不自动创建 DayItem 等业务组件。
- `fit=true` 用所有可见子图片的覆盖范围收紧容器，避免 PSD 分组的超大逻辑框变成点击区域。只支持没有自身图片的容器，不裁切 PNG。
- 修改后的节点名字需唯一。源 id、sourceName/sourcePath 保留；素材继续按精确像素去重。
- 必须输出到与源包没有父子关系的独立目录；只有带匹配 `.auto-ui-compose.json` 标记的既有输出才可更新。
- 输出仍是 layout.json v1，另带 ui.recipe.json、组装来源信息和 preview.png。原始 reference.png 仅供回查，report.comparison 为空，report.sourceComparison 保留源包误差；reviewRequired 不因排除背景而自动消失。
