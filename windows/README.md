# Windows launcher · 0.2.22

Start Icon Studio.exe is a Windows Forms application compiled for AnyCPU. It embeds the application and its manual. The private runtime and the two Python packages are downloaded only during setup or repair. Setup never calls a system Python, package manager or script host.

## Rebuild from the source folder

With Python and a .NET Framework C# compiler on the build machine, run `python3 windows/build.py`. The script looks for csc or mcs. Set CSC to a compiler path if needed. Use .NET Framework reference assemblies including Windows Forms and System.IO.Compression.FileSystem. For a new build, increment the version in Setup.cs, Launcher.cs, studio.html, manual.html and the docs. Each released version uses its own application directory. Users keep a private copy of the launcher there for the shortcut.

## Prepare the two downloads

Update the version in the two README download links and the matching source link. Build the launcher, then run `python3 package_release.py` from the source root. This writes the Windows and Linux ZIPs to `dist/v<version>/`. The Linux package has its own first-run script and uses the same application files as the Windows launcher. Test both extracted packages.

For a release, tag the matching source commit as `v<version>` and attach both tested ZIPs to that GitHub release without renaming them. Include a short description of what changed and why. Check both download links and the source link after publication. The packaging script only creates local files.

## Updating the tools

Before each release, check upstream Python, NumPy and Pillow maintenance notes and security advisories against the pinned versions. Record the versions tested and any deferred updates in the release notes. Repeat the install, model, export and local session checks after changing a pin. Keep these checks in the release process so Studio can stay offline during normal use.

The release uses the full Windows Python archive (with Tk) and the matching 64-bit NumPy and Pillow wheels. The URLs and SHA-256 pins in Setup.cs come from the [Python release index](https://www.python.org/ftp/python/index-windows.json), [NumPy metadata](https://pypi.org/pypi/numpy/2.5.5/json) and [Pillow metadata](https://pypi.org/pypi/pillow/13.0.0/json). A changed package set needs a new runtime directory name and matching version checks in Launcher.cs. Keep the app-local installation independent of global Python settings.

Before updating pins, inspect each wheel’s layout. These wheels install directly into site-packages. Wheels requiring a .data relocation or install hooks need a different installer. Preserve all included licences. Confirm the release against both architectures and test a cold start, a failed or incomplete download, an offline restart, native pickers and closing the last browser tab.

## Lifecycle

The launcher starts one loopback-only server with a private input pipe and reads a private launch link from standard output. The URL fragment carries a session key that is separate from the script nonce. Keep the full link out of normal status text and logs. The server tracks each authenticated editor connection. It waits for a reconnect after the final connection breaks and lets accepted exports finish. Closing the launcher closes its pipe. The regular Python CLI retains its existing lifetime. Test the controller with `python3 -m unittest -v` from the source root.

## Change note

For a local preview, build the launcher and run `python3 package_release.py --local`. This bundles the matching source without requiring a published tag.

Version 0.2.19 includes the dark file browser for source and output selection. The private runtime is unchanged.

Version 0.2.18 adds NWN palette row references to the original dye swatches and saves colour lists under the selected output folder. The private runtime is unchanged.

Version 0.2.17 keeps the detailed model visible while the finished icon updates. The small preview identifies the output format and shows DDS compression when selected. The private runtime is unchanged.

Version 0.2.16 lets builders inspect model geometry when a texture is missing. Affected surfaces render in opaque white and Studio names the missing resources in the preview and export report. The private runtime is unchanged.

Version 0.2.15 adds texture name lookup and a shortcut to the file chooser so builders can find overrides in their scanned sources or add loose files. The private runtime is unchanged.

Version 0.2.14 shows numbered swatches from the active material palettes and shortens the icon refresh delay to one second. The private runtime is unchanged.

Version 0.2.13 separates the live model view from the finished icon. Zoom now reflects automatic fitting during rotation. Rebuild with the same private runtime as 0.2.12.

Version 0.2.12 adds screen-relative rotation and a shared pivot for locked frames. Rebuild the launcher to include the updated editor, renderer and guide. The private runtime is unchanged.

Version 0.2.11 updates the embedded editor and guide so **Open scene or queue** matches both save buttons. File names, formats and the private runtime are unchanged.

Version 0.2.10 stores the last applied source order and output folder under `%LOCALAPPDATA%\NWN Icon Studio\locations.json`, outside the version folder. Refresh reuses the running library. Since 0.2.22 a new session scans remembered paths automatically. Check refresh, restart and opting out when testing an upgrade.

Version 0.2.9 embeds the revised guide for a stock NWN:EE robe. Builders can use the same example with only the game’s base archives. The versioned application folder ensures that an existing installation opens the revised manual. The launcher uses the same runtime as 0.2.8.

Version 0.2.8 embeds the large-model warning, updated static reader and portable recipe format. This protects the local workflow from unexpectedly heavy loads, retains same-named meshes and keeps the creator’s directory paths out of new reports. The pinned runtime is unchanged from 0.2.7.
