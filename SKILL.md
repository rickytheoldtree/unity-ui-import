---
name: unity-ui-import
description: Import art into a Unity project and turn it into UI - PSD/PSB files, H5 (HTML) motion demos, and slices (images, folders, zips). Shows what a file holds, hidden layers included, extracts images, checks for duplicates, writes them into the project, builds or reskins pages, recreates motion, and compares the result with the design. Use when the user hands over such a file and asks to build a page, swap art, import it, apply a revised design or recreate an animation, or when a message starts with /unity-ui-import.
license: MIT
---

# Import designs into Unity

The tool does the mechanical work: reading files, extracting images, finding duplicates, writing `.meta` files, comparing pictures. You make the decisions: which image goes where, what it is called, how the page is built.

The Unity project is the current working directory unless told otherwise. Work out from the project which module a page belongs to.

## Principles

- **Understand the file before touching anything.** Run `inspect` on every file first. Hidden layers are often another state (locked, not owned, pressed); don't miss them.
- **Don't write your own scripts to process PSDs, copy PNGs or make up `.meta` files.** If the tool can't do something, say what is missing.
- **The project's conventions win.** Take folders, naming, atlases and the way UI is built from similar pages and docs in the project, not from habits formed elsewhere.
- **One image fewer is better**, once you have looked at the comparison and they really are the same.
- **Change only what needs changing.** Check `git status` first and leave the user's uncommitted changes alone. Delete temporary scripts when done.
- **Ask the user first in these cases**, and otherwise just finish the job: it is unclear how the design maps to the game; a near-duplicate is still uncertain after looking at it; an image to replace is used elsewhere too and the scope is unclear; shared code, atlas definitions or shared assets have to change; something already in the project has to be deleted; PhotoCraft has to be downloaded; committing.
- **Report truthfully.** List what is verified, what is done but not verified, and what is not done separately.

## Tool

Commands run in the Python environment inside this skill's folder, written as `ui` below:

```
"<skill folder>/.venv/Scripts/python.exe" "<skill folder>/scripts/ui.py" <command>
```

On macOS and Linux the interpreter is `.venv/bin/python`. If `.venv` does not exist yet, create it with Python 3.12 or later. After an update of this skill, run the second line again:

```
python -m venv "<skill folder>/.venv"
"<skill folder>/.venv/Scripts/python.exe" -m pip install -r "<skill folder>/requirements.txt"
```

Shadows, strokes, gradients and other PSD effects are drawn by the command line program of [PhotoCraft](https://github.com/storytold/photocraft), a free image editor; Photoshop is not needed. The skill uses its own copy in a fixed version, not an installed PhotoCraft. Until it is downloaded, `inspect` and `diff` work as usual, and `export` draws the effects approximately and says so under `approximated`. Then ask the user once whether you may download it: `ui get-photocraft` puts only that program (about 90 MB from GitHub, no installation, no admin rights) into the skill folder. If they decline, go on with the approximate images and say so in your report.

`ui <command> --help` lists every option. Results are JSON (`inspect` prints text for most sources), progress goes to stderr, and the exit code is 1 on an error or when problems are left to settle. Keep intermediate files in a temporary folder, never in the Unity project or the skill folder.

| Command | Purpose |
| --- | --- |
| `inspect <file>` | What is inside. PSD: every layer and hidden content; H5: embedded images and buttons; zip or folder: the images |
| `diff <old.psd> <new.psd> --sheet <png>` | What a revised design changed: layers added, removed, moved or redrawn, and colours, text sizes, strokes, shadows and so on as old and new values |
| `export <psd or h5> -o <folder>` | Extract images: slices, positions, reference picture; for H5 also motion data |
| `sheet <export> -o <png>` | All slices in one picture with their IDs |
| `import <export/image/folder/zip> --project <project>` | Check for duplicates and put images into the project; writes only with `--apply` |
| `compare <design> <game screenshot> -o <png>` | Where they differ and by how many pixels things are off |
| `get-photocraft` | Download the program that draws PSD effects; ask the user first |

## 1. Understand the file

1. `inspect`. In a PSD watch for three things: hidden content, text layers, and the original size of smart objects.
2. Look at the picture. PSD: `export`, then read `reference.png`. H5: read the reference frames in `frames/`.
3. For a revised design, when you have the old version, run `diff` first and handle only what really changed. `style` holds the settings before and after; where the game uses a text component or an effect, just change the number, no slice needed. Fields: [reference/psd.md](reference/psd.md).
4. Tell apart: content to use, content that only illustrates (game footage in the background, placeholder text, sample numbers and rewards), what can be tapped, what repeats, and several states in one place.

## 2. Settle how the design maps to the game

Don't assume "1 design pixel = 1 game unit, design canvas = whole screen".

- **Reference frame**: the game node the design canvas corresponds to (full screen, panel, entry, card).
- **Scale**: find an element present in both the design and the game, `scale = size in the game / size in the design`, then check it with a second element. If the two differ by more than 3%, or there is nothing to compare, ask the user. For a new full-screen page use the project's design resolution.
- Placement size and texture size are separate. For a design drawn at 2x, scale the nodes down, and decide separately whether to shrink the textures (`scale` and `size` in `import`).
- Things that exist in the game but not in the design (locks, red dots, particles) stay by default.

Write the conclusion down; placement, comparison and the report all use it.

## 3. Extract images

**PSD**: pick what you need. You can export several times into different folders:

- Whole page: `export page.psd -o out`.
- Another state: add `--show l_1,l_2 --hide l_3`. If the report shows `SHOWN_BUT_COVERED`, the original state still lies on top; `--hide` it too.
- Only a few images, or hidden ones: `--layers l_12,l_30+l_31` (`+` combines them into one), `--hidden` (all hidden content).
- High-resolution originals: also add `--native`; smart objects are taken at their embedded size.
- If the result has `approximated`, these images have effects that were only drawn approximately; `approximatedNote` says why. If PhotoCraft is missing, see "Tool" above and export again into the same folder.

If a group was merged into one image and you need it split, or you need to merge a group or expand a smart object, see [reference/psd.md](reference/psd.md).

**H5**: `export demo.html -o out --seconds 4`. For motion that only plays after a click add `--click "#start@500"`. `needsWork` in the report lists what the tool can't extract and has to be rebuilt. How to read the motion data and recreate it in Unity: [reference/h5.md](reference/h5.md).

**Images, folders and zips** need no export; go straight to the next step.

Then look over the slices with `sheet`. Every file and field in the export folder is explained in [reference/format.md](reference/format.md).

## 4. Put images into the project

1. Choose the folder: where similar pages keep their images, which folders go into an atlas, where large images live.
2. Do a run without `--apply` first, with `--sheet`:
   ```
   ui import <source> --project <project> --to Assets/…/Sprites --sheet <png>
   ```
3. Read the result and the comparison sheet, write your decisions into a map file (per image: name, replace, reuse, create, skip), and run again with `--map` until `blocked` is empty. The format and what to do about each message: [reference/import-map.md](reference/import-map.md). Follow the project's naming habits; if `sheet` shows what an image is, don't keep a vague layer name such as "text" or "base".
4. Write with `--apply`. Replacing an image keeps its GUID, references and import settings, so prefabs need no change; new images take the import settings of the others in the folder. The Unity editor imports them as soon as it gets focus; no package is needed.
5. Check with `git status` that only the expected places changed.

## 5. Build or reskin the page

First see how the prefabs and scripts of similar pages in the project are written, and follow them. Change prefabs with a temporary editor script; don't hand-write YAML. Use [assets/UiProbe.cs](assets/UiProbe.cs) to read a prefab's structure, place nodes by design coordinates and render a prefab: copy it into `Assets/Editor` for the time being and delete it with its `.meta` when done. Usage and pitfalls: [reference/unity.md](reference/unity.md).

- **New page**: place by the `rects` in the `import` result (design coordinates, already corrected for transparent edges and the size of reused images). Text that is localized or changes uses a text component, not a slice. Make repeated parts component prefabs.
- **Reskin**: read the existing structure first, then sort every difference between the design and the game into three groups: intended changes, follow them; illustrative content, ignore it; deviations from similar elements, list them for the user and stay consistent by default. Don't copy data-driven content (reward icons, amounts, dates) from the design as static images.
- **Motion**: use what the project already uses (DOTween, Animator, particles and so on).

## 6. Verify

1. The project compiles and its own asset checks pass. The new images did not push an atlas onto another page.
2. Set up the same state as the design and get a picture: preferably with a script in the project that opens the page and takes a screenshot, otherwise render the prefab with `UiProbe.RenderPrefab`.
3. `compare <design> <screenshot> -o cmp.png`; when only part of it corresponds, set the regions with `--design-area` and `--shot-area`. Read the output and the picture:
   - `shifted` means everything, or one part, is off by some pixels: fix the position.
   - A region without `shifted` has different content: decide for each whether an image is missing, wrong, or real data simply differs from the design.
4. Compare motion with the H5 reference frames at the same moments.
5. Look at every state, not only the default one.

## 7. Report

- Which images were created, replaced or reused, and which other pages a replacement affects.
- The reference frame and scale, and what they are based on.
- Where you departed from the design, and why.
- Verification: the comparison pictures and the remaining differences.
- What is not done, not verified, or needs the user's decision.

Don't commit unless the user asks.
