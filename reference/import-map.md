# import 的 map 文件

`--map` 给一个 JSON，写每张图怎么处理。键是图的 ID（`import` 结果里的 `id`）、导出包的节点 ID 或文件名；`"*"` 对所有图生效。没写的图按默认：新建到 `--to`，文件名取图层名或原文件名。

```json
{
  "*": {"to": "Assets/Game/UI/Shop/Sprites"},
  "l_12": {"name": "ShopBanner", "to": "Assets/Game/UI/Shop/Large"},
  "l_30": {"replace": "Assets/Game/UI/Shop/Sprites/BuyButton.png"},
  "l_31": {"reuse": "Assets/Game/UI/Common/CloseButton.png"},
  "l_40": {"skip": true}
}
```

| 字段 | 作用 |
| --- | --- |
| `name` | 新文件名，不带 `.png` |
| `to` | 放到哪个目录，覆盖 `--to` |
| `replace` | 用新图覆盖项目里的这个文件。GUID、引用、导入设置、九宫格都保留 |
| `reuse` | 不导入，用项目里的这张。结果的 `guid` 是它的；`rects` 是用它摆放时该占的位置；`sliced: true` 表示要用 Sliced |
| `new: true` | 看过同款，仍然新建 |
| `skip: true` | 不处理这张 |
| `size: [宽, 高]` / `scale: 0.5` | 缩放贴图；宽高比不能变 |
| `trim: true` | 裁掉透明边 |
| `border: [左, 上, 右, 下]` | 九宫格，单位是图片像素 |
| `like` | 参照哪张图的导入设置，默认取目标目录里最常见的 |

`"*"` 只能写 `to`、`size`、`scale`、`trim`、`like`、`new`、`skip`。`replace`、`reuse`、`skip` 三选一。

`--only id,id` 只处理其中几张，可以继续用同一份 map。查重默认看整个 `Assets`，`--library <目录>` 可以缩小范围。

## 必须处理的问题（在 `problems` 里，有一个就不会写入）

| 代码 | 处理 |
| --- | --- |
| `NAME` | 图层名没有含义。看 `sheet` 后写 `name` |
| `DUPLICATE` | 项目里已有同款（允许尺寸、透明边不同）。看 `--sheet` 的对比图：一样就 `reuse`；新图是它的新版就 `replace`；有意不同就 `new: true`。拿不准问用户 |
| `NAME_TAKEN` | 目标位置已有同名文件。是新版本就 `replace`，否则换名字 |
| `FOLDER` | 没说放哪，写 `--to` 或 `to` |
| `BORDER` | 九宫格放不进图里，重写 `border` |
| `REPLACE_INVALID` | 要替换的文件不存在、被两张图同时替换，或原文件切成了多张 Sprite 而尺寸变了 |
| `REUSE_INVALID` | 要复用的图不存在、不是单张 Sprite，或这次正要被替换 |

## 需要留意的提示（在 `notes` 里，不拦截）

| 代码 | 处理 |
| --- | --- |
| `SIMILAR` | 有相近的图。看对比图：没有可见差别就 `reuse`，否则不管 |
| `SHARED` | 要替换的图有多处在用（`usedBy`）。确认这些地方都该换，范围不明问用户；只想改一处就新建，再改那一处的引用 |
| `SIZE_CHANGED` | 替换后尺寸变了，逐个核对 `usedBy` 里的节点尺寸 |
| `SAME_NAME` | 别处有同名文件，可能本该是 `replace` |
| `REUSE_FIT` | 复用的图会变形或放大发虚。换一张，或新建 |
| `TEXTURE_LIMIT` | 图比导入设置的最大尺寸大，Unity 会缩小。用 `scale` 缩小，或用 `like` 参照一张大图 |
| `SAME_IN_BATCH` / `ALREADY_THERE` | 已自动合并或跳过，不用处理 |

结果里的 `atlas` 是这张图会进入的图集。大图进了图集，或该进图集的没进，要换目录。
