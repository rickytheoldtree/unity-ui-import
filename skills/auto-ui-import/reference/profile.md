# 项目档案 autoui.profile.json（首次接入时起草）

档案放在 Unity 项目里（建议在项目的 Editor 目录下建 `AutoUI/autoui.profile.json`），随项目提交。它告诉 Auto UI 这个项目的规矩；工具本身不包含任何项目规则。

## 起草前先读

- 项目的资源目录规范、美术或 UI 文档（README、ArtGuide、CLAUDE.md 等）。
- 图集怎么定义：SpriteAtlas 文件、按文件夹收集的工具代码（例如某个 AtlasBuilder）。
- 贴图压缩怎么设置：是否有项目自己的压缩工具。
- 已有 UI 模块的目录结构：素材、组件、面板预制体分别放在哪。
- UI 框架：面板基类、加载路径映射、按钮和文字的写法、本地化组件。
- 项目已有的编辑器校验入口（静态方法，失败时抛异常）。

## 格式

```json
{
  "schemaVersion": 1,
  "name": "flappy_drop",
  "canvas": [1080, 1920],
  "library": {
    "reuse": ["Assets/Game/Content/Shared", "Assets/Game/Content/UI/{module}"],
    "report": ["Assets/Game/Content/UI"]
  },
  "placement": {
    "atlas": "Assets/Game/Content/UI/{module}/Sprites/Main",
    "single": "Assets/Game/Content/UI/{module}/Sprites",
    "singleMinArea": 524288,
    "collectedFolders": ["…所有会被图集收集的文件夹…"]
  },
  "textureImport": {"pixelsPerUnit": 100},
  "prefab": "Assets/Game/Content/UI/{module}/Components/{page}_Visual.prefab",
  "manifest": "Assets/Game/Editor/AutoUI/Manifests/{page}.json",
  "postImport": ["Game.Editor.AtlasBuilder.BuildBatch"],
  "validators": ["Game.Editor.ArtVerification.Verify"],
  "integration": {
    "panelPrefab": "Assets/Game/Content/UI/{module}/Prefabs/{page}.prefab",
    "panelScript": "Assets/Game/Scripts/UI/{page}.cs",
    "notes": ["面板继承 …；按钮用 …；文字挂 … 本地化组件；新面板需在 … 增加路径映射"]
  }
}
```

| 字段 | 说明 |
| --- | --- |
| `canvas` | 设计分辨率；与导出画布不同时计划会提示 |
| `library.reuse` | 像素完全一致时直接复用的范围（通常是 Shared 和本模块） |
| `library.report` | 只报告、不复用的范围（其他模块），用于发现应移到 Shared 的重复素材 |
| `placement.atlas` / `single` | 小图和大图（面积 ≥ `singleMinArea`）的目标目录 |
| `placement.collectedFolders` | 会被图集收集的目录，用于检查新素材会不会进图集。从项目的图集定义逐个抄出，不要凭目录结构推测；`single` 不能落在其中 |
| `prefab` | 工具生成的视觉 Prefab 位置；不要和项目自己的面板预制体同名 |
| `manifest` | 页面登记表位置，记录工具生成的文件，放在不进运行包的 Editor 目录 |
| `postImport` / `validators` | 导入后依次调用的静态方法全名；`validators` 抛异常即视为失败 |
| `integration` | 只给 AI 读：面板预制体和脚本的位置、写法说明 |

路径都以 `Assets/` 开头、用正斜杠，可用 `{module}`、`{page}` 占位。

起草后先用 `AutoUICli.exe plan` 跑一次，确认目录和校验方法都对，再交给用户确认写入。
