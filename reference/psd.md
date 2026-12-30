# PSD: compare two versions, control the slicing

## Compare two versions

`diff` pairs layers by Photoshop layer ID, then by name and content, and returns `added`, `removed` and `changed`. Fields of a `changed` entry:

| Field | Meaning |
| --- | --- |
| `changes` | What changed: `name`, `rect` (moved or resized), `visible`, `opacity`, `fillOpacity`, `blend` (blend mode), `text` (content), `pixels` (the picture), `style` (settings), `effects` (an effect detail that `style` does not cover) |
| `style` | The settings that changed, each as `[old, new]`: `text color`, `text font`, `text size`, `text alignment`; `fill color`, `shape stroke color`, `shape stroke width`; for layer effects the effect and its parameter, such as `drop shadow opacity`, `stroke size`, `color overlay color`. An effect that was added or removed is one entry with all its parameters, and `null` on the side where it does not exist. A text that mixes styles lists them separated by `/` |
| `rect`, `visible`, `opacity`, `text` and so on | `[old, new]` for that change |
| `oldName` | The previous name, when the layer was renamed |
| `visualDifference` | How different the pictures are, 0 to 1. `style` without it means a setting changed but the picture hardly did: a very faint shadow, or a colour hidden under an overlay effect |

- Data that only changed because the file was saved again is filtered out.
- `pixels` without `style`: the art was redrawn, or the change is inside a smart object. Look at the `--sheet` picture.
- One change often lands on many layers. Sum it up into a few points before you start.

## Control the slicing

`export --config <json>` changes how a whole-page export is cut. Export into the same folder again and node IDs stay the same.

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

| Field | Effect |
| --- | --- |
| `merge: true` | Turn the whole group into one image |
| `merge: false` | Split a group that was merged automatically |
| `effectsOn` | Used with `merge: false`: draw the group's own style (an outer glow, for example), opacity and mask only on these children, usually the card's base frame |
| `expand: true` | Expand this smart object. They stay whole by default: the artist made it a smart object because it should be one image |
| `ignore: true` | Don't export |
| `name`, `border` | Name and 9-slice border (left, top, right, bottom); `import` picks them up |

`show` and `hide` (lists of layer IDs) do the same as `--show` and `--hide` on the command line. Layers inside a smart object have IDs like `l_293__l_935`; list them with `inspect --smart-depth 1` and take them directly with `--layers`.

## Messages in the report

| Code | Meaning |
| --- | --- |
| `AUTO_MERGED` | The group has opacity, a mask, a style or clipped layers and would look different when split, so it became one image. If it really has to be split, set `merge: false` |
| `BACKDROP_MERGED` | The lowest layers use blend modes and became one background, `…_base`; the layers above are not affected |
| `MERGE_DISABLED` | Split as configured. PhotoCraft draws the group's opacity, mask and style into every child (or only into those in `effectsOn`), so don't apply them again in Unity; without PhotoCraft they are missing. Children that overlap or were blended with each other can look different |
| `SHOWN_BUT_COVERED` | A layer from `--show` lies under another one; `--hide` the state above it as well |
| `OUTSIDE_CANVAS` | The layer reaches beyond the canvas and its image is cut at the edge |
| `PARENT_STYLE` | A layer taken on its own sits in a group with opacity, a mask or a style, which is not in this image |
| `VISUAL_DIFFERENCE` | The slices put back together differ from the PSD's own composite. See in `difference.png` where |

If `differentFromPhotoshop` is above 1%, open `difference.png` and make sure the difference is not in an image you need. Usual causes: glows and other blend modes, which look different once they are separate images (merge that group if it matters), and images listed under `approximated`.

## How effects are drawn

The stored pixels of a layer are taken as they are. Only layers with effects, blend modes, adjustments, feathered masks or fills without pixels go to PhotoCraft, which runs without a window. Against Photoshop the colours are off by a few levels at most; the edges of stroked text can differ a little more.

Images under `approximated` were drawn by psd-tools instead, because PhotoCraft is missing, failed, or drew nothing for them. Expect wrong strokes, glows and shadows there. Look at them with `sheet` next to `reference.png` before you use them.
