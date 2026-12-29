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
| `effectsOn` | Used with `merge: false`: draw the group's own style (an outer glow, for example) only on these children, usually the card's base frame |
| `expand: true` | Expand this smart object. They stay whole by default: the artist made it a smart object because it should be one image |
| `ignore: true` | Don't export |
| `name`, `border` | Name and 9-slice border (left, top, right, bottom); `import` picks them up |

`show` and `hide` (lists of layer IDs) do the same as `--show` and `--hide` on the command line. Layers inside a smart object have IDs like `l_293__l_935`; list them with `inspect --smart-depth 1` and take them directly with `--layers`.

## Messages in the report

| Code | Meaning |
| --- | --- |
| `AUTO_MERGED` | The group has opacity, a mask, a style or clipped layers and would look different when split, so it became one image. If it really has to be split, set `merge: false` and add `--photoshop` |
| `BACKDROP_MERGED` | The lowest layers use blend modes and became one background, `…_base`; the layers above are not affected |
| `MERGE_DISABLED` | Split as configured. The group's opacity, mask and clipping are not kept; rebuild them in Unity |
| `SHOWN_BUT_COVERED` | A layer from `--show` lies under another one; `--hide` the state above it as well |
| `OUTSIDE_CANVAS` | The layer reaches beyond the canvas and its image is cut at the edge |
| `PARENT_STYLE` | A layer taken on its own sits in a group with opacity, a mask or a style, which is not in this image |
| `VISUAL_DIFFERENCE` | The slices put back together differ from the PSD's own composite. Try `--photoshop` first, then see in `difference.png` where |

If `differentFromPhotoshop` is still above 1% after `--photoshop`, open `difference.png` and make sure the difference is not in an image you need.

`--photoshop` redraws only the images with effects, usually in half a minute to a minute, and the Photoshop window may appear. The PSD must not have unsaved changes in Photoshop.
