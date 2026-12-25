# NWN Icon Studio · 0.2.18 preview

A local tool for making inventory artwork from Neverwinter Nights models. Pick source archives and loose files, find models through a 2DA or by resource name, then render, compare and export. The browser provides controls. The renderer runs on the CPU. The editor works offline once setup is complete.

## Downloads

Choose your system and extract the ZIP before starting Studio.

| Download | How to start |
| --- | --- |
| **[Download for Windows](https://github.com/Deapri/NWN-Icon-Studio/releases/download/v0.2.18/NWN-Icon-Studio-0.2.18-Windows.zip)** | Double-click **Start Icon Studio.exe**. [Windows setup](#start-on-windows) |
| **[Download for Linux](https://github.com/Deapri/NWN-Icon-Studio/releases/download/v0.2.18/NWN-Icon-Studio-0.2.18-Linux.zip)** | Run `sh "Start Icon Studio.sh"` in the extracted folder. [Linux setup](#start-on-linux) |

[Release notes and older versions](https://github.com/Deapri/NWN-Icon-Studio/releases) · [Source code](https://github.com/Deapri/NWN-Icon-Studio/tree/v0.2.18) · [macOS and setup from source](#run-from-source) · [License](#license)

**Making your first icon?** Open **Manual** in Studio. The walkthrough uses a robe from NWN:EE and shows how to export three colours. You supply the game files.

## Start on Windows

1. Right-click the Windows ZIP, choose **Extract All** and open the extracted folder.
2. Double-click **Start Icon Studio.exe**. Look for the gold box icon if Windows hides the file extension.
3. Leave **Create a desktop shortcut** ticked if you want one, then click **Set up and open**. Studio opens in your browser.

<details>
<summary>Windows requirements, updates and removal</summary>

- Target systems are 64-bit Windows 10/11 (Intel, AMD or ARM64) with .NET Framework 4.8. This preview is unsigned. Only use a build you trust and respect local security policies.
- First setup downloads about 50 MB from Python.org and PyPI. The launcher checks the three files against the packaged SHA-256 values before extraction. The private versions are Python 3.14.11, NumPy 2.5.5 and Pillow 13.0.0. No system Python, PATH or global packages are changed. Future launcher builds can select newer versions side by side. Subsequent launches use the installed files offline.
- Studio installs under `%LOCALAPPDATA%\NWN Icon Studio`. The optional desktop shortcut points to the installed launcher. To remove the Windows copy, stop Studio, remove the shortcut and remove that application folder. Keep source and output folders elsewhere.
- Minimise the launcher while working. **Stop Studio** ends the session. Closing the final editor tab or losing the browser starts a roughly 20-second grace period, then Studio exits when active exports finish. A manual tab does not count as an editor. If no editor connects, the launcher times out after two minutes. Save recipes before closing the editor.
- To update, download and extract the new Windows ZIP and open the new launcher. It can reuse the installed tools when the versions match.

</details>

## Start on Linux

Use Python 3.11 or newer with `venv` and `pip`. Extract the Linux ZIP into a folder you can write to. Open a terminal beside **Start Icon Studio.sh** and run the same command every time.

```sh
sh "Start Icon Studio.sh"
```

The first launch installs NumPy and Pillow in a private environment inside the extracted folder. Keep the terminal open while using Studio. Later launches work offline. Press **Ctrl+C** in the terminal to stop the server. If the browser stays closed, open the full link printed in the terminal.

## Run from source

On Linux or macOS, extract the GitHub source ZIP or clone the repository. From the folder containing `icon_studio.py`, use Python 3.11 or newer.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python icon_studio.py
```

Next time, run `sh "Start Icon Studio.sh"`. Tkinter enables native file dialogs. You can also type full paths. To build the Windows launcher from source, follow the [Windows build notes](windows/README.md).

## All platforms

Use one editor tab. Open Studio from the launcher or use the full terminal link. The link contains a private key for this run. Keep it out of screenshots and shared messages. Studio removes the key from the address bar and uses tab storage to support refresh. If the browser blocks storage, reopen from the launcher.

The editor listens only on 127.0.0.1 and checks the origin and launch key. It runs with your account’s file permissions. Use trusted sources and recipes, and review older recipes for private paths before sharing them. It reads the sources you select, including companion BIFs for an explicit KEY, and exports beneath the folder you applied. New recipes use the selected source list in priority order. The editor asks for missing sources and keeps your chosen destination. Your browser downloads scenes and queues. Studio saves colour lists inside your output folder. For an offline workflow choose folders stored on this computer.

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

For development checks, run `python3 -m unittest -q` and `python3 check_session.py` in the source directory. The second check briefly opens a private loopback session and closes it again.

## First icon

1. In **Sources & output**, add asset folders or individual HAK, ERF, MOD and loose files. Include materials, textures and tables as well as models. For base game resources, add the game's data/nwn_base.key file explicitly at the bottom. Its V1 BIF files need to be in the same directory. A directory scan will not open arbitrary KEY files.
2. Arrange one path per line. First source wins for the same filename and type. Within a folder, loose files precede archives, followed by alphabetical path order. Put individual archives on separate lines when order matters. Check **Resolved files & conflicts**. A selected table can override table priority. This is a user-defined stack, independent of a running module.
3. Choose a separate existing output folder. Click **Apply & scan**. The tool never edits source assets or 2DAs. Each export uses a fresh icon-run directory with one numbered folder per job. Rescan after editing sources.
4. Search for a model or select a **Source 2DA**. For baseitems.2da, choose a row by label or item class. For parts_robe.2da, choose a row and specify a body prefix such as pfh0 or pmh0. A grey missing entry indicates that the model isn't in the selected sources. It does not establish a game defect.
5. Click a model. Position it in the large view and switch backdrops to judge transparency. **Smooth large view** only changes how the browser enlarges that view. Compare the original `ipf_robe006.plt` with the new icon at actual size to check the finished edges.
6. Set view, framing, light and exposure. Click a number beside any camera, pose or surface slider to type a whole number. Hover for its limits. Enter or Tab accepts the value. Escape restores the previous value. Blank, fractional or out-of-range entries revert when you leave the field. Use **Match existing framing** for one item with an existing icon on the same canvas. It fits the new silhouette inside the existing nontransparent bounding box while preserving aspect ratio. **Lock framing** keeps the scale and rotation centre of the assembly for subsequent models. An off-canvas warning blocks export until you adjust the view.
7. Pick format and optional output name. Export one scene or queue several. Review the sheet and each relevant part before trying them in game.

## Selecting valid 2DA rows

**Body prefix** lists the raw codes with matching models for the current part and row. It keeps the current code when available. For custom mappings use the `{prefix}` placeholder to enable the dropdown. The field is disabled for mappings that do not use a body prefix. To reach a row exclusive to another body, check **Show unavailable rows** and select an entry marked **other bodies**. The picker selects a supported prefix and updates the available range. Click the model name to load it into the assembly.

The **Row** dropdown and both **Queue a row range** selectors use the exact source table, body prefix and model mapping. A row appears by default if it contains data and resolves to at least one MDL in the source stack. The tool keeps the original row IDs and skips gaps. A blank AC bonus alone does not exclude a row. For paired body parts one available side is enough. Model presence does not guarantee a visible mesh, complete textures or a usable in-game item.

**Show unavailable rows** includes missing matches and empty rows for diagnosis. The range selectors always use available numbered rows. Changing the 2DA resets custom mapping. If a table lacks automatic mapping, choose **Model column** or enter a pattern in **Mapping & row data**. Browsing the library leaves the current assembly intact until you click a model.

## Inventory dyes and colour lists

**Original dyes** lists the material channels found in visible PLT pixels before conversion or painting. Skin, hair and tattoos appear separately under **Body**. Hover over a swatch for its NWN row, palette filename and pixel count. Studio compares the tint with the midtone of each row in the active palette. A tie uses the first matching row. If a palette is unavailable, the tooltip says so. PLT artwork stores shading and slot assignments. Actual dye values come from the item. The swatches show the studio preview. Fixed-colour icons have no PLT slots. For multipart scenes use the **Original** dropdown to inspect each available source icon. The run report records the original files and slots separately from the rendered channels.

1. Choose a model or open **Use existing icon artwork** in the library. Supply a filename including its extension from the selected sources. Flat icons keep their dimensions and bypass the camera and lighting.
2. Existing PLT regions keep their channels. For fixed-colour art, choose the initial slot under **Icon dyes**. This takes brightness from the source RGB and cuts out pixels below the Alpha threshold. Colour information is lost in this conversion. The original stays in the library.
3. Finish framing. In **Paint slots**, choose the channel for a trim, strap or other detail and brush over the icon. The channel view shows the assigned regions. Uncheck it to see the approximate tint. Restore source removes assignments. You can undo up to 32 strokes. Apply the painting and save the scene. Painting moves existing pixels between channels while retaining brightness. If the underlying image changes, restore its settings or clear the painting. Paint the final assembly with separate part export switched off.
4. Choose **PLT + PNG** for editable artwork or use the current preview as a flat PNG. These exports affect only the icon. The tool never changes character models, worn textures or tables.
5. Optionally paste a **Colour list**, import a headerless CSV, TSV or text file, or save the current list for another scene. Click **Output folder** below the list to change the destination for both lists and exports. **Import list** restores the lines. Choose the target slot again. One line produces one additional flat icon. Use a number for a palette row or a hex colour such as `#698C99` for a simple tint. Set **Single colours apply to** to one slot or all armour slots. For independent colours, enter six values per line in this order.

| Metal 1 | Metal 2 | Cloth 1 | Cloth 2 | Leather 1 | Leather 2 |
| --- | --- | --- | --- | --- | --- |
| 50 | 0 | 110 | 120 | 50 | 30 |
| 80 | 60 | 150 | 20 | 70 | 40 |

```csv
50,0,110,120,50,30
80,60,150,20,70,40
,,#B13742,#E2BC7F,,
```

Leave a field blank to keep the preview colour. The last line requires a cloth region. Unused slots have no effect. The tool rejects a line that affects no visible armour channels. Up to 256 combinations are allowed per scene. The first twelve appear beside the list. Hover over a sample to see its active channels. A list applies to the assembled icon and stays with queued jobs. Clear the list before switching to unrelated work.

Numbered colours sample the selected pal_armor01.tga, pal_cloth01.tga and pal_leath01.tga files at the specified row and each pixel's brightness. Row numbering begins at 0 in the decoded image. Legacy translucent armour colours are approximated over grey. The highest valid row depends on the actual source. No fallback colour is silently substituted. The ten manual swatches and hex values are preview tints. They are independent of numbered palette rows.

Each numbered job's **colours** folder contains transparent TGA and PNG versions, review.png and colours.json mapping each name to its input line and applied slots. Stems longer than 12 characters are shortened with a hash to leave space for a four-character suffix. The main export format still controls the editable or primary icon. These variants are static artwork. Assigning the matching resource to an item is a separate integration step.

**Experimental NUI layers** creates a separate texture sheet per used armour channel, a fixed layer when needed, layout.json and a local review.html viewer. Keep the PNG copies next to the viewer. Each sheet has 16 columns by 16 rows, with only valid palette entries populated. A 64×128 icon needs 1024×2048 pixels per dye sheet, about 8 MiB per uncompressed layer. This experiment tests independent colour selection in the browser. Using it in-game requires a custom UI that selects an image region for each channel and draws the layers together. It does not add live dye behaviour to stock inventory controls or distinguish per-piece overrides after assembly.

## Clothing

For a coat with a shirt underneath, choose the robe, click **Add part**, find a chest piece with the same body prefix, and click it. Choose a dedicated robe visibility table when needed. Automatic mode uses the linked parts_robe row's table if selected, then the highest priority parts_robe.2da. Struck-through models are hidden. The comparison switch bypasses these flags.

The tool places pieces on named attachment nodes supplied by the robe or body model. Missing attachment nodes cause a diagnostic instead of guessed placement. It uses the matching part PLT when available. The palette swatches are approximate dye previews. For supported ASCII skin meshes, **Sleeves** rotates weighted arm vertices around the upper-arm pivots. Start at zero and inspect for clipping. A rigid model or compiled skin without readable weights keeps its resting pose.

A combined outfit is a reference for visible overlap. Separate renders in the shared frame keep each visible piece's geometry, including portions covered in the assembled view. An in-game 2D layer stack cannot reproduce every 3D overlap. Check alternative combinations, dye channels, and the existing family's exact size before replacing a resource.

## Weapons

The library hides recognized weapon effects by default. **Show weapon FX** reveals them with an FX label. Hover over a result for the reason. Automatic filtered queues and 2DA ranges skip those effects even when displayed. Explicit scene selections and saved recipes remain available.

The studio matches weapon names ending in `_fx` plus a registered ModelSuffix from the highest-priority iprp_visualfx.2da. It also checks unnumbered weapon helpers for emitter-only geometry or a motion-blur mesh using a known blur texture. A mesh can be an effect, and an ordinary item can have emitters. Unknown cases stay visible for manual inspection. These checks apply to weapon helpers. They do not remove archives, inventory icons or dye palettes.

Select one part, then **Weapon set** to look up b, m and t with that family and number. Mix numbers manually with **Add part**. Empty placeholder meshes stay empty. An entirely empty scene is reported and skipped. Use Long blade for thin weapons and Heavy weapon for bulkier silhouettes. These presets intentionally exaggerate width and adjust light for small displays. Set width to 100 for natural proportions.

Enable **Also render parts in the same frame** to get separately named components. First frame an assembled weapon. Lock the camera for cross-set alignment and inspect mixed combinations. A differently sized set may need a wider frame. The assembly image is a review aid, not a replacement for individual weapon resources. This tool does not create transparent stand-ins for intentional empty slots.

## Tables, recipes and repeatability

- Source 2DA supports V2.0 text. Use Model column for a field containing a model resref, or specify a pattern such as `{prefix}_robe{number}`. Use {row} for an unpadded row, {number} for three digits or {itemclass} for a lowercase field name. A pattern takes precedence over a column. Row ranges are inclusive. Check missing rows, filter, then queue up to 500 individual jobs.
- **Save scene** downloads the active settings. **Save queue** downloads all queued jobs. **Open scene or queue** loads either saved file and replaces the current queue. Opening a queued job copies it into the editor. To retain edits, add the updated scene to the queue and remove the superseded entry. Output location remains under your control.
- Each run writes report.json with model names, settings, selected mappings, resolved files, hashes, alternate sources, warnings and failures. Use **Open scene or queue** to reopen that report. To check the actual folders, open **Sources & output**. New recipe and report files omit the local source and destination paths.
- Stop a long batch after the current job. Completed jobs are retained. A failed write is marked incomplete. The review sheet is made by decoding the exported main files. Check split outputs individually.
- CLI example for a saved job list

```sh
python3 icon_studio.py --profile recipe.json --source /path/to/assets --run --output /path/to/existing/folder
```

For interactive startup, omit --run. Repeat `--source` for each source in recipe order. For an unattended run with large models, check the warnings first. Add `--allow-large-models` to approve them for that run. Run `python3 -m unittest -v` for synthetic tests.

## Formats and limits

- Static NWN ASCII and binary MDL triangles, first UV set, PLT, TGA, PNG and Pillow-readable DDS textures. Basic MTR texture0 lookup. The renderer approximates lighting, uses cutout alpha, and omits animations, particles, full shader effects, environment maps and live character deformation. It does not emulate every texture fallback. A global texture override intentionally replaces every visible mesh texture.
- **PNG** is transparent RGBA. **PLT** requires a dyeable 32×32, 64×64, 64×96 or 64×128 scene and preserves intensity and layer indices. It also writes a preview PNG. **BioWare DDS** requires 64×64 and writes a 20-byte BioWare header, DXT5 data with seven mip levels, a white 1×1 RLE TGA and a PNG. DDS-style export freezes any dye preview into pixels. The PNG is a working copy. Check naming and format conventions for your module.
- The default name is a suggestion. A blended scene uses assembly until you rename it. Check the engine's resource name and actual family dimensions before installation. Files are never installed or uploaded automatically.
- Development tests ran on Linux and the x64 Windows runtime under Wine. Native Windows, ARM64 execution, macOS and in-game results require local verification. The distribution contains no game, server or third-party artwork. Obtain permission for any assets or code you plan to redistribute.

## License

NWN Icon Studio is free software under the [GNU General Public License, version 3](LICENSE) (SPDX `GPL-3.0-only`). You can use, study, modify and share it. If you distribute a modified version, keep it under GPLv3 and make the corresponding source available to recipients. Studio comes without warranty.

The license covers Studio. Game assets you supply and third-party dependencies retain their own terms.
