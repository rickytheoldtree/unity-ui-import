# Build and reskin pages in Unity

## UiProbe

Copy `assets/UiProbe.cs` into the project's `Assets/Editor/` and delete it with its `.meta` when done. It needs no package. Find the editor by the version in `ProjectSettings/ProjectVersion.txt`, usually `C:\Program Files\Unity\Hub\Editor\<version>\Editor\Unity.exe`.

```
"<Unity>" -batchmode -projectPath "<project>" -executeMethod UiProbe.Dump   -uiPrefab "<a.prefab;b.prefab>" -uiOut "<txt>" -uiCanvas 1080x1920 -logFile "<log>"
"<Unity>" -batchmode -projectPath "<project>" -executeMethod UiProbe.Render -uiPrefab "<a.prefab>" -uiOut "<png>" -uiCanvas 1080x1920 -logFile "<log>"
```

- `Dump`: canvas coordinates, anchors, images, texts, layout parameters and script references of every node.
- `Render`: renders the prefab to an image. `-uiCanvas` is not needed when the prefab's root has a fixed size.
- `UiProbe.Place(node, frame, x, y, width, height)`: places a node by design coordinates and keeps its anchors, pivot and scale. `frame` is the node of the reference frame; coordinates count from its top left. If the design-to-game scale is not 1, multiply all four numbers by it first. Place parents before children.
- `UiProbe.RenderPrefab(path, output, size, prepare)`: fill in the state (icons, texts, visibility) in `prepare`, then it renders.

If the exit code is not 0, read the log; don't use an output file left over from an earlier run.

**Batch mode can't open a project that is open in the editor** (`Temp/UnityLockfile` exists and a Unity process is running). Ask the user to close the editor, or give the temporary script a `[MenuItem]` and ask them to click it.

## Change prefabs

Write a temporary script in `Assets/Editor` that edits with `PrefabUtility.LoadPrefabContents` and saves with `SaveAsPrefabAsset`; delete it when done.

- A layout group overrides the position of its children: change its spacing, cell size and padding instead of moving a child.
- Change the structure of a nested prefab in the component prefab itself. A variant can't move inherited children, but it can add components (such as `LayoutElement.ignoreLayout`).
- After deleting a node from a component prefab, clear the overrides in its variants that no longer apply:
  ```csharp
  var mods = PrefabUtility.GetPropertyModifications(root);
  PrefabUtility.SetPropertyModifications(root, mods.Where(m => m.target != null).ToArray());
  ```
- When a replaced image has a new size, the node has to follow; images with a 9-slice border use `Image.Type.Sliced`.
- Turn off `raycastTarget` on images that are not tapped.
- For a full-screen plain overlay use a plain Image; don't import a picture.

## Reskin

1. `Dump` the panel and the component prefabs it uses, then read the component scripts to learn what is driven by data.
2. For each image to swap, find the file path in use now in the `Dump` and put it into the map as `replace`.
3. Switch states with the fields the script already has. If the new design makes a state a different background image and the script can only show and hide, it needs a Sprite field: that changes game code, so say so before doing it.
4. Fill in every state from the real configuration, then render or take a screenshot and compare. Text, numbers and date formats that differ from the design come from data; list them separately, they are not errors.
