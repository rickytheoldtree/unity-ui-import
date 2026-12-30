# unity-ui-import

English | [中文](README.zh-CN.md)

An AI skill that brings art into Unity: PSD files, H5 motion demos and slices. The AI makes the decisions and builds the pages; the Python tool in this repository reads the files, extracts images, finds duplicates, writes into the project and compares the result with the design.

Everything runs on your machine. No file is uploaded, and the Unity project needs no package.

## Install

With Node.js, for Claude Code, Codex, Cursor and other tools that read skills:

```
npx skills add rickytheoldtree/unity-ui-import -g
```

`-g` installs it for your user account instead of into the Unity project. Update with `npx skills update unity-ui-import -g`. An update replaces the whole folder, so the AI then sets up Python again and asks again before it downloads PhotoCraft.

Without Node.js, clone this repository into the skills folder of your AI tool, in a folder named `unity-ui-import`, or let the AI do it. Update with `git pull`, which keeps both:

> Install this skill: https://github.com/rickytheoldtree/unity-ui-import

It needs Python 3.12 or later. The AI prepares the Python environment on first use, as described in `SKILL.md`.

Photoshop is not needed. To draw layer effects the skill uses the command line program of [PhotoCraft](https://github.com/storytold/photocraft), a free image editor. The first time it is needed, the AI asks before it downloads just that program (about 90 MB) into the skill folder. The version is fixed, so updates of PhotoCraft change nothing here.

So far it has only been tested on Windows.

## Use

Open your AI tool in the Unity project folder, give it the path of a PSD, H5, image, folder or zip, and say what you want:

> Build a check-in page from D:\art\checkin.psd

> Replace the shop icons with D:\art\new_icons.zip

> Recreate the chest animation from D:\art\chest.html

The AI looks at the file first, then extracts images, checks for duplicates, puts them into the project, builds the page and compares the pictures. When something is unclear it stops and asks.

## What it can do

**PSD**

- Exports the picture as the artist saved it. Hidden content is listed and can be taken on its own, or you can switch layers and export another state.
- Smart objects and groups with effects become one image by default; they can also be split, merged or taken at their original size.
- Shadows, strokes, gradients and other effects are drawn by PhotoCraft, very close to Photoshop; the edges of stroked text can differ slightly. Without PhotoCraft they are approximate, and the report lists which images that affects.
- Compares a revised design with the old version, so only the changed layers need work. Small changes to colours, text sizes, strokes or shadows are given as old and new values.
- Needs RGB, 8 bit, at most 32 million pixels and 4 GB. Save with "Maximize Compatibility" on, otherwise there is no reference picture to compare with.

**H5**

- Records the page frame by frame in the installed Chrome or Edge (set `UI_IMPORT_BROWSER` if it is in an unusual place) and extracts images, position, scale, rotation and opacity per frame, and reference frames.
- Motion of glows drawn by code, WebGL and mesh deformation can't be extracted. The report lists it, to be rebuilt in Unity or exported as an image sequence.
- It outputs data only and does not create Unity animations.

**Into the Unity project**

- Writes PNG and `.meta` files directly, without opening Unity. It reports what it is going to do first and writes only after confirmation; if a write fails, everything is restored.
- Looks for duplicates in all of `Assets` before writing, and recognizes the same image at another size or with other transparent edges.
- Replacing an image keeps its GUID, references, import settings and 9-slice border, and lists the assets that use it.

## Folders

| Path | Content |
| --- | --- |
| `SKILL.md` | The workflow for the AI |
| `reference/` | Details the AI looks up when needed: PSD, H5, import decisions, building pages in Unity, export file format |
| `assets/UiProbe.cs` | A temporary editor script that reads prefab structure, renders prefabs and places nodes by design coordinates. Copied into the project when needed and deleted afterwards |
| `scripts/` | The Python tool; the entry point is `scripts/ui.py` |
| `tests/` | Tests |

## Development

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:PYTHONPATH = 'scripts'; .venv\Scripts\python.exe -m unittest discover -s tests
```

The H5 tests need Chrome or Edge and are skipped without them. So are the tests that draw with PhotoCraft; `scripts/ui.py get-photocraft` downloads it.

Only the downloaded program in `.photocraft/` is used, never an installed PhotoCraft; to try another version, set the environment variable `UI_IMPORT_PHOTOCRAFT` to the path of its `photocraft-cli`. The version and its checksums are in `scripts/unity_ui_import/photocraft_setup.py`. It comes from the PhotoCraft release, or from the copy in [this repository's releases](https://github.com/rickytheoldtree/unity-ui-import/releases) if that one is gone. For Linux there is no separate program to download, so get PhotoCraft in that version and set the variable.

## License

[MIT](LICENSE). PhotoCraft is a separate project under its own license (MIT or Apache-2.0).
