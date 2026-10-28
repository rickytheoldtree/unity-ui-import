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
    "l_1600": {"name": "DayCard_Purple"}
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
  - `reuse`：改用项目里已有的素材（`Assets/…png`），用于导入计划报告的近似素材。目标必须在档案的素材范围内、尺寸相同、是单张 Sprite。
- 名字从哪来：图层名有含义（如“光泽金币堆叠”“DAY 3”）时工具会直接用；只有 `inspect` 里 `sourceName` 是“图层 N”“组 N”“矩形 N 拷贝”这类默认名的节点需要起名。共用同一张图的多个节点，给第一个起名即可。
- 修改后重新运行 `compose` 到同一个输出目录。
