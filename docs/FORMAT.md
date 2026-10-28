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
| renderBackend | psd-tools 或 photoshop，消费者无需分支 |
| reviewRequired / issues | 是否存在未验收效果；消费者默认应要求先检查报告 |
| nodes | 扁平节点列表，以 id、parentId 构成树 |

## 节点字段

`id` 是稳定身份。`name` 是可选语义别名，`sourceName`/`sourcePath` 保留美术命名；三者不能代替 id 做资源索引。

`kind` 为 group/image/button/text。`asset` 是导出目录内相对 PNG 路径，禁止绝对路径、反斜杠与 `..`。图片允许携带原始 `text` 元数据，只有显式 kind=text 才转换为引擎文字。

`border` 为 [left, top, right, bottom]，单位切图像素。Unity Sprite.border 顺序为 left/bottom/right/top，适配器负责转换；Godot StyleBoxTexture、Cocos Sprite Sliced 也需要各自映射。

`anchor` 指定 topLeft/topRight/bottomLeft/bottomRight/center/stretch。描述参考画布下的定位意图，不包含列表、弹性布局、安全区或完整响应式约束。

`text` 包含 content/font/fontSize/color/alignment，可额外包含 runs、transform 等源元数据。字体用 PostScript 名称引用，由引擎映射实际字体资源；不能假定 Photoshop 字体与引擎字体完全相同。首版 Unity 消费基础单样式，其余信息供后续适配和人工校对。

`merged=true` 表示整个源分组已作为一张图导出，子层只存在于 source-layers.json，不应再次生成渲染节点。

## Unity 映射

固定点锚点 a=(ax,ay)、中心 pivot 下，相对父矩形：

```text
left = child.x - parent.x
top = child.y - parent.y
anchoredX = left + child.width/2 - ax*parent.width
anchoredY = -top - child.height/2 + (1-ay)*parent.height
```

根父矩形为 [0,0,document.width,document.height]。伸展锚点由四边边距转换，不能直接设置固定 sizeDelta。默认 images 关闭 raycastTarget，仅 Button 的目标 Graphic 响应输入。

## 后续引擎适配

- Cocos Creator：遍历节点创建 UITransform 和 Sprite/Label/Button，减去父矩形后，再将左上原点转换为该版本的锚点坐标；资源身份基于 documentId+id。
- Godot：使用 Control/TextureRect/Label/Button，父子位置用两个全局矩形之差；NinePatchRect 映射 border；以 PackedScene 保存。
- 引擎适配器分别维护自己的资源索引、GUID/UID 和增量更新策略，不能把 Unity meta 信息写回通用 layout。
- 以上为适配契约，当前交付只包含 Unity 实现。新增适配器不要求美术重新导出 PSD。
