# 导出目录的文件格式

所有 JSON 是 UTF-8。坐标统一为画布像素，原点左上角，x 向右，y 向下。

| 文件 | PSD | H5 | 内容 |
| --- | --- | --- | --- |
| `layout.json` | ✓ | ✓ | 图和位置 |
| `sprites/` | ✓ | ✓ | 切图，按像素内容命名 |
| `report.json` | ✓ | ✓ | 检查结果 |
| `report.html`、`reconstructed.png` | ✓ | | 给人看的报告；用切图拼回去的画面 |
| `reference.png`、`difference.png` | ✓ | | PSD 保存时的合成图；差异放大 4 倍 |
| `source-layers.json` | ✓ | | 原始图层，含被合并的子层 |
| `frames/`、`motion.json`、`sequence/` | | ✓ | 参考帧、动作、可选的序列帧 |
| `.ui-import-state.json` | ✓ | ✓ | 这个目录属于哪份源文件。请保留，重新导出到同一目录靠它 |

再次导出到同一目录会更新文件；不再使用的旧切图不会删除，以 `layout.json` 为准。

## layout.json（schemaVersion 1）

| 字段 | 含义 |
| --- | --- |
| `width`、`height` | 画布尺寸 |
| `renderBackend` | `psd-tools`、`photoshop`、`hybrid`（只有含效果的图由 PS 画）或 `browser` |
| `selection` | 为真时只是挑出来的几张图，拼起来不是整页 |
| `visibility` | 导出前切换过显隐的图层：`{图层 ID: 是否显示}` |
| `nodes` | 节点列表，从后到前，父节点在子节点之前 |
| `assets` | 图片列表：`id`、`file`、`width`、`height`、`nodeIds`。像素相同的只有一份 |

节点字段：

| 字段 | 含义 |
| --- | --- |
| `id`、`parentId` | `l_530` 来自 PSD 的图层 ID；智能对象内部是 `l_293__l_935`；H5 是 `p01` 起的编号。坐标都是画布坐标，与父节点无关 |
| `name`、`sourceName` | 配置里起的名字；美术原名 |
| `kind` | `group` 或 `image` |
| `asset`、`assetId` | 图片路径和 ID，分组为空 |
| `rect` | 图片显示的位置和尺寸，已去掉透明边。H5 是第一次出现时的外框 |
| `layoutRect`、`trimOffset` | 图层原来的矩形，以及去掉透明边后的偏移 |
| `border` | 九宫格，顺序是左、上、右、下 |
| `text` | 文字图层的内容、字体（PostScript 名）、字号（画布像素，已算上自由变换的缩放）、颜色、对齐。文字同时也导出成了图片 |
| `merged` | 整个分组合成了一张图 |
| `combined` | 由哪几个图层合成（`--layers a+b`） |
| `nativeSize` | 图片按原始尺寸导出，与 `rect` 的尺寸不同 |
| `sourceVisible` | 单独取图时，这个图层在 PSD 里是否可见 |
| `nativeReasons` | 需要 Photoshop 才能画准的原因；空列表表示已经准确 |

透明度已经画进图片，不要再乘一次。

`sourceLayerPath`、`sourceTransform`、`sourceClip`、`sourceCanvas`、`sourceClipLayerIds`、`hideEffectsOf`、`hideLayerIds` 供 Photoshop 渲染任务使用。

## motion.json

一行一条记录，方便搜索。

| 字段 | 含义 |
| --- | --- |
| `fps`、`frames` | 60，总帧数 |
| `spaces` | 坐标空间。`page` 是页面，`d0_c4` 这类是画布：`size` 是画布像素尺寸，`onPage` 是它在页面上的 `[x, y, 宽, 高]`，没有 `onPage` 的是中间画布 |
| `tracks` | 每张图的动作 |
| `particles` | 数量会变的图：`columns` 是列名，`perFrame` 是每帧的每个实例 |
| `meshes` | 被切成大量小块变形的图，只记录块数 |
| `cssAnimations` | 网页关键帧动画：`keyframes`、`timing`、开始时刻 `at`（毫秒） |
| `texts` | 画布上写过的文字、字体、颜色 |

`tracks` 的字段：

| 字段 | 含义 |
| --- | --- |
| `part`、`name` | 对应 `layout.json` 的节点。贴的是另一块画布时改为 `image`，值是空间名 |
| `space`、`z`、`copy` | 所在空间；前后顺序，小的在后；同一张图同时出现多次时的编号 |
| `x`、`y` | 图片中心 |
| `scaleX`、`scaleY` | 相对导出图片尺寸，负值为翻转 |
| `rotation` | 角度，顺时针为正，连续累加不跳变 |
| `alpha` | 0–1 |
| `cells`、`cell` | 图上的裁剪区域 `[x, y, 宽, 高]`；当前用第几个 |
| `shownMs`、`loopMs` | 出现的起止时间；循环周期 |
| `blend`、`clipped`、`filtered`、`skewed` | 混合模式；是否被裁切、带滤镜或阴影、带斜切 |

通道不变时是一个数，变化时是每帧一个数，没显示的帧为 `null`。
