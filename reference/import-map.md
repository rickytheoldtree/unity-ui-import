# The map file for import

`--map` takes a JSON file that says what to do with each image. The key is the image's ID (`id` in the `import` result), a node ID of the export, or a file name; `"*"` applies to all images. An image that is not listed gets the default: created in `--to`, named after its layer or original file.

```json
{
  "*": {"to": "Assets/Game/UI/Shop/Sprites"},
  "l_12": {"name": "ShopBanner", "to": "Assets/Game/UI/Shop/Large"},
  "l_30": {"replace": "Assets/Game/UI/Shop/Sprites/BuyButton.png"},
  "l_31": {"reuse": "Assets/Game/UI/Common/CloseButton.png"},
  "l_40": {"skip": true}
}
```

| Field | Effect |
| --- | --- |
| `name` | New file name, without `.png` |
| `to` | Target folder, overrides `--to` |
| `replace` | Overwrite this file in the project with the new image. GUID, references, import settings and 9-slice border are kept |
| `reuse` | Don't import; use this image from the project. `guid` in the result is that image's; `rects` is the space it should take when placed; `sliced: true` means it has to be Sliced |
| `new: true` | You looked at the duplicate and still want a new file |
| `skip: true` | Leave this image out |
| `size: [width, height]` / `scale: 0.5` | Scale the texture; the aspect ratio can't change |
| `trim: true` | Cut off transparent edges |
| `border: [left, top, right, bottom]` | 9-slice border in image pixels |
| `like` | The image to take import settings from; by default the most common settings in the target folder |

`"*"` accepts only `to`, `size`, `scale`, `trim`, `like`, `new` and `skip`. Use only one of `replace`, `reuse` and `skip`.

`--only id,id` handles just those images and works with the same map. Duplicates are searched in all of `Assets`; `--library <folder>` narrows that down.

## Problems to settle (in `problems`; nothing is written while one is left)

| Code | What to do |
| --- | --- |
| `NAME` | The layer name means nothing. Look at `sheet` and set `name` |
| `DUPLICATE` | The project already has this image (size and transparent edges may differ). Look at the `--sheet` comparison: the same, `reuse`; a new version of it, `replace`; different on purpose, `new: true`. Ask the user if unsure |
| `NAME_TAKEN` | A file with this name is already there. `replace` it if this is a new version, otherwise pick another name |
| `FOLDER` | No folder given; set `--to` or `to` |
| `BORDER` | The 9-slice border does not fit into the image; set `border` again |
| `REPLACE_INVALID` | The file to replace does not exist, is replaced by two images, or was cut into several sprites and the size changed |
| `REUSE_INVALID` | The image to reuse does not exist, is not a single sprite, or is being replaced in this run |

## Messages to keep an eye on (in `notes`; they don't block)

| Code | What to do |
| --- | --- |
| `SIMILAR` | There is a similar image. Look at the comparison: no visible difference, `reuse`; otherwise ignore it |
| `SHARED` | The image to replace is used in several places (`usedBy`). Make sure all of them should change, and ask the user if the scope is unclear; to change only one place, create a new image and change the reference there |
| `SIZE_CHANGED` | The size differs after replacing; check the node sizes in `usedBy` one by one |
| `SAME_NAME` | A file with the same name exists elsewhere; maybe this should be a `replace` |
| `REUSE_FIT` | The reused image would be stretched, or blurry when enlarged. Use another one or create a new one |
| `TEXTURE_LIMIT` | The image is larger than the maximum size in its import settings, so Unity would shrink it. Scale it down with `scale`, or take the settings of a large image with `like` |
| `SAME_IN_BATCH` / `ALREADY_THERE` | Merged or skipped automatically; nothing to do |

`atlas` in the result is the atlas the image will go into. If a large image lands in an atlas, or one that belongs in an atlas does not, choose another folder.
