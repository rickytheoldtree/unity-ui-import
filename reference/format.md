# Files in an export folder

All JSON is UTF-8. Coordinates are canvas pixels with the origin at the top left, x to the right, y down.

| File | PSD | H5 | Content |
| --- | --- | --- | --- |
| `layout.json` | ✓ | ✓ | Images and positions |
| `sprites/` | ✓ | ✓ | Slices, named by their pixel content |
| `report.json` | ✓ | ✓ | Check results |
| `report.html`, `reconstructed.png` | ✓ | | A report for people; the picture put back together from the slices |
| `reference.png`, `difference.png` | ✓ | | The composite stored in the PSD; the difference, amplified 4 times |
| `source-layers.json` | ✓ | | The original layers, including children that were merged |
| `frames/`, `motion.json`, `sequence/` | | ✓ | Reference frames, motion, optional image sequences |
| `.ui-import-state.json` | ✓ | ✓ | Which source file this folder belongs to. Keep it: exporting into the same folder again relies on it |

Exporting into the same folder again updates the files. Old slices no longer in use are not deleted; go by `layout.json`.

## layout.json (schemaVersion 1)

| Field | Meaning |
| --- | --- |
| `width`, `height` | Canvas size |
| `renderBackend` | `psd-tools`, `photoshop`, `hybrid` (Photoshop drew only the images with effects) or `browser` |
| `selection` | True when only some images were picked; together they don't make the whole page |
| `visibility` | Layers switched before the export: `{layer ID: shown or not}` |
| `nodes` | Nodes from back to front, parents before children |
| `assets` | Images: `id`, `file`, `width`, `height`, `nodeIds`. Images with equal pixels appear once |

Node fields:

| Field | Meaning |
| --- | --- |
| `id`, `parentId` | `l_530` comes from the PSD layer ID; inside a smart object it is `l_293__l_935`; H5 numbers from `p01`. Coordinates are always canvas coordinates, independent of the parent |
| `name`, `sourceName` | The name given in the config; the artist's name |
| `kind` | `group` or `image` |
| `asset`, `assetId` | Image path and ID; empty for groups |
| `rect` | Where the image appears and how large, without transparent edges. For H5, its bounds when it first appears |
| `layoutRect`, `trimOffset` | The layer's original rectangle, and the offset after removing transparent edges |
| `border` | 9-slice border in the order left, top, right, bottom |
| `text` | Content, font (PostScript name), size (canvas pixels, free transform scaling included), colour and alignment of a text layer. The text is exported as an image as well |
| `merged` | The whole group became one image |
| `combined` | The layers it was combined from (`--layers a+b`) |
| `nativeSize` | Exported at its original size, which differs from `rect` |
| `sourceVisible` | For images taken on their own: whether the layer is visible in the PSD |
| `nativeReasons` | Why only Photoshop can draw it exactly; an empty list means it is already exact |

Opacity is already drawn into the image; don't multiply it again.

`sourceLayerPath`, `sourceTransform`, `sourceClip`, `sourceCanvas`, `sourceClipLayerIds`, `hideEffectsOf` and `hideLayerIds` are for the Photoshop render job.

## motion.json

One record per line, so it is easy to search.

| Field | Meaning |
| --- | --- |
| `fps`, `frames` | 60, and the number of frames |
| `spaces` | Coordinate spaces. `page` is the page; names like `d0_c4` are canvases: `size` is the canvas size in pixels, `onPage` its `[x, y, width, height]` on the page. One without `onPage` is an intermediate canvas |
| `tracks` | The motion of each image |
| `particles` | Images whose number changes: `columns` names the columns, `perFrame` holds every instance in every frame |
| `meshes` | Images cut into many small deformed pieces; only the number of pieces is recorded |
| `cssAnimations` | The page's keyframe animations: `keyframes`, `timing`, start time `at` (milliseconds) |
| `texts` | Text drawn on canvases, with font and colour |

Fields of `tracks`:

| Field | Meaning |
| --- | --- |
| `part`, `name` | The node in `layout.json`. When another canvas is drawn it is `image` instead, with the name of that space |
| `space`, `z`, `copy` | The space it is in; the order, smaller is further back; a number when the same image appears several times at once |
| `x`, `y` | Centre of the image |
| `scaleX`, `scaleY` | Relative to the exported image size; negative means flipped |
| `rotation` | Degrees, clockwise positive, accumulated without jumps |
| `alpha` | 0–1 |
| `cells`, `cell` | Crop regions on the image `[x, y, width, height]`; which one is in use |
| `shownMs`, `loopMs` | When it appears and disappears; loop length |
| `blend`, `clipped`, `filtered`, `skewed` | Blend mode; whether it is clipped, has a filter or shadow, is skewed |

A channel that never changes is one number; one that changes has a number per frame, `null` where the image is not shown.
