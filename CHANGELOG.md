# NWN Icon Studio changelog

[Back to NWN Icon Studio](README.md) · [Downloads](README.md#downloads)

## What changed in 0.2.22

Startup restores the output folder and scans remembered sources in order. The header shows progress. Missing locations appear inline so you can reconnect a drive and choose **Rescan**.

## What changed in 0.2.21

**Open image** in **Spells & icons** now accepts BMP, GIF, TIFF, ICO, PCX, QOI, JFIF and compatible Photoshop composites.

## What changed in 0.2.20

**Spells & icons** adds a pixel editor for creating and converting artwork. Look up spell and feat icons in your own sources, preview them at game size, and export a checked 24-bit or 32-bit TGA.

## What changed in 0.2.19

**Sources & output** now opens a dark file browser inside Icon Studio, so choosing assets and export folders keeps the same lighting as the editor. Jump to HAKs, Override and other available locations, filter files by name and select multiple files in priority order. Choosing an output folder keeps your place in the source browser. Existing saved paths and the search order are preserved.

## What changed in 0.2.18

Hover over an **Original dyes** swatch to find the corresponding NWN palette row. Studio labels the closest match when the preview tint falls between rows. **Save list** now writes a new CSV to `colour-lists` in your chosen output folder and shows the saved filename.

## What changed in 0.2.17

The large view keeps the model at 256 pixels on the longer side while you position it and after you let go. After a one-second pause, the small icon and colour samples update together. **New · actual size** names the format shown. PNG shows the finished render, DDS shows the pixels after compression, and PLT shows the dye slots with your preview colours. Imported flat icons keep their own dimensions.

## What changed in 0.2.16

Studio now draws a missing model texture in opaque white so you can inspect the shape under normal lighting. The preview names the missing texture. The notes above **Output** identify the affected parts and meshes. Intentionally untextured surfaces keep their diffuse colours. Studio still reports errors when a file is present but unreadable.

PNG and DDS exports include the white surface. Check the export summary and `report.json` for warnings. The fallback has no dye channels. Restore the texture before using a painted scene, colour variants, PLT output or NUI layers.

## What changed in 0.2.15

Under **Appearance → Texture override**, search by full or partial resource name, with or without an extension. Exact names appear first. The dropdown shows up to 100 matches, the active source and any duplicate count. Click a result or use the arrow keys and Enter to apply it to every mesh. **Esc** cancels the search. **Reset** restores the model’s own textures.

For a file outside the library, click **Add loose file…**. Check the source order, click **Apply & scan**, then look up the texture by name. Studio saves the chosen filename with the scene.

## What changed in 0.2.14

Click **Metal**, **Cloth** or **Leather** above the colour list to see swatches from your selected sources. The chart identifies the palette file, the available row numbers and the material slots visible on the current icon. Close it with **Close** or **Esc**. The finished icon and colour samples now update one second after your last slider adjustment.

## What changed in 0.2.13

The large view follows the model as you move a slider. The last finished icon and colour samples stay visible until you pause. Studio then refreshes them together. Wait for **New · actual size** before checking edges, painting, queueing or exporting the current pose.

**Zoom %** shows the scale relative to the starting view. Auto-fit can shrink a long item when you turn it across a narrow canvas. Adjust Zoom to fine-tune that fit or use **Lock framing** to keep the same scale through a turn. Recipes store the unrounded multiplier of the current fit, so reopening a scene preserves its framing.

## What changed in 0.2.12

**Turn**, **Tilt** and **Rotate** follow the screen axes, even with a diagonal weapon or an upside-down model. Each move starts from the pose you see. **Reset angles** returns to the selected view while keeping width, framing, dyes and lighting. A locked frame keeps the assembly’s centre in place as you turn it, even when the model origin is far away.

Older scenes open in their original pose. Use **Save scene** or **Save queue** to reproduce a new pose exactly. The order of the moves matters, so copying just the three numbers can give a different result. Use 0.2.12 or later for new camera moves and framing locks.

## What changed in 0.2.11

**Open scene or queue** now matches the names on **Save scene** and **Save queue**. Both commands still download `icon-recipe.json`. Existing saves and export reports open as before.

## What changed in 0.2.10

**Sources & output** remembers your last successful **Apply & scan**. Refreshing the editor reconnects to the open library. Use **Rescan** to pick up file changes. After restarting Studio, check the prefilled paths and click **Apply & scan**. This lets you change a missing folder or reconnect a network drive before Studio reads it. Save the scene or queue separately if you want to keep your work.

The source list in priority order and the output folder are stored as plain text in your account. Clear **Remember these paths on this computer** and click **Apply & scan** to remove the saved paths. Once that scan succeeds, only your opt-out remains in the file. Invalid paths leave the previous settings intact. Command-line paths take precedence. Unattended exports still require explicit inputs.

| System | Settings file |
| --- | --- |
| Windows | `%LOCALAPPDATA%\NWN Icon Studio\locations.json` |
| Linux | `$XDG_CONFIG_HOME/nwn-icon-studio/locations.json` or `~/.config/nwn-icon-studio/locations.json` |
| macOS | `~/Library/Application Support/NWN Icon Studio/locations.json` |

## What changed in 0.2.9

The [first icon walkthrough](manual.html#first) uses the stock NWN:EE robe `pfh0_robe006` so builders can follow it with a clean game installation. Under **Sources & output**, use **Add files** to select only `data/nwn_base.key`. The guide follows the same robe through row 6 of `parts_robe.2da`, the original inventory icon, two dye slots and the exported files. Custom project archives are optional.

## What changed in 0.2.8

Large scenes now ask for approval. Studio checks the combined MDL size of the visible parts and their supporting body before reading the model files. It warns above 8 MiB. For smaller scenes it also checks geometry declarations before rendering and warns above 100,000 triangles or 300,000 vertices. Approval covers the listed selections for the current scan and stays out of recipes. Cancel restores the previous preview or cancels a batch before writing any jobs. Hard limits still apply, including 32 MiB per model, 150,000 triangles and 500,000 vertices per scene.

Studio keeps separate nodes with the same name, including a child named after its parent. It reports the repeated names and stops on unresolved parent links, truncated records or invalid vertex and texture indices. The reader checks the static data it uses. This does not certify animations, every engine feature or a model’s artistic quality.

New recipes and reports identify sources by number, archive and resource name. Each selected folder appears as **Folder**. Keep the original source order on another computer, especially when multiple folders contain the same assets. Source and destination directories stay local. File names and user-entered settings remain visible. Older files keep their original contents until you open and save a new copy.

## Resource controls introduced in 0.2.7

The editor used to retain every opened 2DA and draw every requested dye variation for a preview. It now releases older tables, validates the whole list and renders only the visible swatches. Export still renders every valid line. Studio uses Pillow for DXT5 on every platform to avoid starting a separate image converter. Compression can differ from older ImageMagick exports.

[limits.py](limits.py) defines the operating limits. The editor receives its values from the running server. These are per-operation budgets. Actual process memory also includes the source index, active scene, temporary arrays and review sheets.

- Each scan accepts up to 256 sources and 500,000 supported entries, counting lower-priority copies. The cache holds up to eight parsed tables within an estimated 64 MiB. A larger valid table can be read without keeping it in the cache.
- Each scene takes up to 32 parts, 150,000 triangles and 128 MiB of decoded model textures. Repeated uses of a texture share the same pixels. Rendering large triangles in strips limits temporary allocations.
- Searches show up to 500 models or 100 icon filenames. The editor drops superseded searches and previews. The local service allows a burst of 24 requests and replenishes 12 per second. Progress has its own allowance and Stop stays available during a render. A busy message means you can retry shortly.
- Export up to 500 jobs per queue. A single export request can carry up to 4 MiB of settings. If you have many painted variants, use smaller queues. Recipes and reports up to 16 MiB can be opened. Colour lists accept up to 256 combinations in 64 KiB.
- The native file chooser runs a single copy of Studio’s picker and closes after five minutes or when Studio shuts down. You can paste a path instead.
