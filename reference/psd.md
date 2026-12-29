# PSD：控制怎么切

`export --config <json>` 改变整页导出的切法。改完导出到原来的目录，节点 ID 不变。

```json
{
  "schemaVersion": 1,
  "nodes": {
    "l_20": {"merge": true},
    "l_31": {"merge": false, "effectsOn": ["l_32"]},
    "l_40": {"expand": true},
    "l_50": {"ignore": true},
    "l_60": {"border": [20, 20, 20, 20], "name": "Panel"}
  }
}
```

| 字段 | 作用 |
| --- | --- |
| `merge: true` | 整个分组合成一张图 |
| `merge: false` | 把自动合并的分组拆开 |
| `effectsOn` | 和 `merge: false` 同用：分组自带的样式（如外发光）只画在这些子层上，通常是卡片底框 |
| `expand: true` | 展开这个智能对象。默认不展开：美术把内容并成智能对象，就是想要一张图 |
| `ignore: true` | 不导出 |
| `name`、`border` | 名字和九宫格（左、上、右、下），`import` 会沿用 |

`show`、`hide`（图层 ID 列表）和命令行的 `--show`、`--hide` 相同。智能对象里面的图层 ID 形如 `l_293__l_935`，用 `inspect --smart-depth 1` 查看；可以直接用 `--layers` 取。

## 报告里的提示

| 代码 | 含义 |
| --- | --- |
| `AUTO_MERGED` | 分组带透明度、蒙版、样式或剪贴层，拆开会变样，所以合成了一张。确实要拆就写 `merge: false`，再加 `--photoshop` |
| `BACKDROP_MERGED` | 底部几层之间有混合模式，合成一张背景 `…_base`；上面的图层不受影响 |
| `MERGE_DISABLED` | 按配置拆开了，分组的透明度、蒙版、剪贴层不会保留，接入时要自己补 |
| `SHOWN_BUT_COVERED` | `--show` 的图层被上面的挡住，把上面那个状态也 `--hide` |
| `OUTSIDE_CANVAS` | 图层超出画布，图在画布边缘被裁掉 |
| `PARENT_STYLE` | 单独取的图层，所在分组还有透明度、蒙版或样式，没算进这张图 |
| `VISUAL_DIFFERENCE` | 切图拼回去和 PSD 的合成图不一样。先试 `--photoshop`，再看 `difference.png` 是哪里 |

`differentFromPhotoshop` 在用过 `--photoshop` 后仍有 1% 以上时，看 `difference.png`，确认差异不在要用的图上。

`--photoshop` 只重画含效果的图，一般半分钟到一分钟，Photoshop 窗口可能出现。它要求这份 PSD 没有未保存的修改。
