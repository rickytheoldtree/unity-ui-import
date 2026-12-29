# 在 Unity 里搭界面和换皮

## UiProbe

把 `assets/UiProbe.cs` 拷到项目的 `Assets/Editor/`，做完后连同 `.meta` 删除。它不依赖任何包。编辑器路径按 `ProjectSettings/ProjectVersion.txt` 的版本找，一般在 `C:\Program Files\Unity\Hub\Editor\<版本>\Editor\Unity.exe`。

```
"<Unity>" -batchmode -projectPath "<项目>" -executeMethod UiProbe.Dump   -uiPrefab "<a.prefab;b.prefab>" -uiOut "<txt>" -uiCanvas 1080x1920 -logFile "<log>"
"<Unity>" -batchmode -projectPath "<项目>" -executeMethod UiProbe.Render -uiPrefab "<a.prefab>" -uiOut "<png>" -uiCanvas 1080x1920 -logFile "<log>"
```

- `Dump`：每个节点的画布坐标、锚点、图片、文字、布局参数和脚本引用。
- `Render`：把预制体渲染成图。预制体根节点有固定尺寸时不用写 `-uiCanvas`。
- `UiProbe.Place(node, frame, x, y, width, height)`：按稿子坐标摆放节点，保留它的锚点、轴心和缩放。`frame` 是参照框对应的节点，坐标从它的左上角算起。稿子与游戏比例不是 1 时，四个数先乘比例。摆放顺序是先父后子。
- `UiProbe.RenderPrefab(path, output, size, prepare)`：`prepare` 里填状态（图标、文字、显隐）再渲染。

退出码不是 0 时读日志，不要用上一次留下的输出文件。

**编辑器开着时 batchmode 打不开同一个项目**（有 `Temp/UnityLockfile` 且 Unity 进程在运行）。请用户关掉编辑器，或给临时脚本加 `[MenuItem]` 请用户点一下。

## 改预制体

在 `Assets/Editor` 写一个临时脚本，用 `PrefabUtility.LoadPrefabContents` 修改、`SaveAsPrefabAsset` 保存，做完删除。

- 布局组会覆盖子节点位置：改它的间距、单元尺寸、内边距，不要直接挪子节点。
- 嵌套预制体的结构改在组件预制体本身。变体里不能移动继承来的子节点，可以加组件（如 `LayoutElement.ignoreLayout`）。
- 删掉组件预制体里的节点后，清掉变体里失效的覆盖：
  ```csharp
  var mods = PrefabUtility.GetPropertyModifications(root);
  PrefabUtility.SetPropertyModifications(root, mods.Where(m => m.target != null).ToArray());
  ```
- 替换图片后尺寸变了，节点要跟着改；九宫格的图用 `Image.Type.Sliced`。
- 不需要点击的图片关掉 `raycastTarget`。
- 整屏纯色遮罩用纯色 Image，不要导入图片。

## 换皮

1. `Dump` 面板和它用到的组件预制体，再读组件脚本，弄清哪些由数据驱动。
2. 每张要换的图，从 `Dump` 里找到它现在用的文件路径，写进 map 的 `replace`。
3. 状态切换尽量用脚本已有的字段。新稿把状态做成换底图、而脚本只有显隐字段时，要加 Sprite 字段：这是业务代码改动，先说明再做。
4. 按真实配置填好各个状态，渲染或截图后对比。文案、数字、日期格式和稿子不同是数据决定的，单独列出来，不算错误。
