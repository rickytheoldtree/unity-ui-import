# 页面配置 ui.recipe.json

```json
{
  "schemaVersion": 1,
  "id": "ui",
  "name": "UICheckIn",
  "sourceDocumentId": "<导出包 layout.json 的 documentId，recipe-template 会填好>",
  "excludeSubtrees": ["l_1349"],
  "retainSubtrees": ["l_1347"],
  "nodes": {
    "l_1347": {"name": "Backdrop", "raycastTarget": true},
    "l_1499": {"name": "Day01", "role": "dayItem"},
    "l_1465": {"name": "ClaimButton", "kind": "button", "fit": true},
    "l_1600": {"name": "DayCard_Purple", "border": [24, 24, 24, 24]},
    "l_1571": {"reuse": "Assets/Game/Content/Shared/UI/Header.png"},
    "l_1580": {"replace": "Assets/Game/Content/UI/CheckIn/Sprites/Main/Board.png"}
  }
}
```

- `id`：同一导出包下的组装方案身份，通常保持 `ui`。只改名字不会改变身份。
- `sourceDocumentId`：防止把配置用到别的导出包。
- `excludeSubtrees`：排除节点及其后代；`retainSubtrees`：在被排除的祖先内仍保留某个子树，挂回最近的保留祖先。坐标不变。
- `nodes.<id>` 可用字段：
  - `name`：语义名，页面内唯一。切图文件名也取自它。
  - `kind`：`group` / `image` / `button` / `text`。
  - `fit`：用可见子图片的覆盖范围收紧容器（按钮点击范围）。只用于没有自身图片的容器。
  - `visible`、`raycastTarget`。
  - `role`：给后续处理的提示（如 `dayItem`、`header`），工具不据此自动生成组件。
  - `reuse`：对同款素材的决定。写项目素材路径（`Assets/…png`）表示不导入新图、改用它；写 `false` 表示看过后仍然新建。目标必须在档案的素材范围内、是单张 Sprite。尺寸和透明边可以不同：计划会算出摆放矩形，让图形主体盖住设计稿上的位置；目标带九宫格且比例不同时按九宫格拉伸。
  - `replace`：用新图覆盖项目里的旧图（`Assets/…png`），保留 GUID、所有引用和导入设置，用于换皮。没写 `border` 时沿用旧图的九宫格。新图和旧图一对一；不能与 `reuse` 路径同时写。旧图会登记到本页面，但不会被 `--prune` 删除或改名。
  - `border`：九宫格 `[左, 上, 右, 下]`，单位是切图像素，用于可拉伸的底框和进度条。本页面以前导入的图改了 `border` 会原地更新。
- 名字从哪来：图层名有含义（如“光泽金币堆叠”“DAY 3”）时工具会直接用；只有 `inspect` 里 `sourceName` 是“图层 N”“组 N”“矩形 N 拷贝”这类默认名的节点需要起名。共用同一张图的多个节点，给第一个起名即可。
- 修改后重新运行 `compose` 到同一个输出目录。
