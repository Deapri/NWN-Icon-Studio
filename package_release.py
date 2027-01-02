"""Prepare the two GitHub release downloads locally. Never upload or tag."""
import re
import argparse
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

from windows.build import LAUNCHER, ROOT, app_files

REPO = 'https://github.com/Deapri/NWN-Icon-Studio'


def check_paths(files):
    for name in files:
        data=(ROOT/name).read_bytes().lower().replace(b'\\',b'/')
        if re.search(rb'/(?:home|users)/+[^/\s]+/',data):
            raise ValueError(f'Personal folder path found in {name}.')


def package(local=False):
    setup = (ROOT/'windows/Setup.cs').read_text(encoding='utf8')
    version = re.search(r'const string Version="([0-9.]+)"', setup)[1]
    files = app_files()
    check_paths([*files,"linux/start.sh","windows/Launcher.cs","windows/Setup.cs"])
    if not LAUNCHER.is_file():
        raise SystemExit('Build the Windows launcher first with python3 windows/build.py.')
    binary = LAUNCHER.read_bytes()
    if (version.encode('utf-16le') not in binary or
            any((ROOT/name).read_bytes() not in binary for name in files)):
        raise SystemExit('The launcher is outdated. Rebuild with python3 windows/build.py.')

    tag = 'v'+version
    folder = ROOT/'dist'/(tag+'-local' if local else tag)
    stem = 'NWN-Icon-Studio-'+version
    windows = folder/(stem+'-Windows.zip')
    linux = folder/(stem+'-Linux.zip')
    page = (ROOT/'README.md').read_text(encoding='utf8')
    for path in (windows, linux):
        if not local and f'{REPO}/releases/download/{tag}/{path.name}' not in page:
            raise SystemExit(f'Check the download link for {path.name} in README.md.')

    folder.mkdir(parents=True, exist_ok=True)
    source = (f'\nNWN Icon Studio {version} is free software under GPLv3. See LICENSE.\n'
              f'Source code for this version\n{REPO}/tree/{tag}\n')
    if local:
        source='\nLocal preview · GPL-3.0-only. See LICENSE and Source.zip.\n'
        with ZipFile(folder/'Source.zip','w',ZIP_DEFLATED) as z:
            for name in files+['package_release.py','windows/build.py','windows/Launcher.cs','windows/Setup.cs',
                               'windows/studio.ico','windows/studio.svg','linux/start.sh','test_studio.py','LICENSE']:
                z.write(ROOT/name,name)
    with ZipFile(windows, 'w', ZIP_DEFLATED) as archive:
        if local:
            archive.write(folder/'Source.zip','Source.zip')
        for name in (LAUNCHER.name, 'manual.html', 'LICENSE'):
            archive.write(ROOT/name, name)
        archive.writestr('Read me.txt', 'Extract all files. Double-click Start Icon Studio.exe and choose Set up and open.\n'
                         'The first setup needs internet access. Open manual.html for the guide.\n'+source)

    prefix = stem+'/'
    with ZipFile(linux, 'w', ZIP_DEFLATED) as archive:
        if local:
            archive.write(folder/'Source.zip',prefix+'Source.zip')
        launcher = ZipInfo(prefix+'Start Icon Studio.sh')
        launcher.create_system = 3
        launcher.external_attr = 0o100755 << 16
        archive.writestr(launcher, (ROOT/'linux/start.sh').read_text(encoding='utf8'))
        archive.write(ROOT/'windows/studio.svg', prefix+'nwn-icon-studio.svg')
        for name in files:
            archive.write(ROOT/name, prefix+'app/'+name)
        archive.write(ROOT/'LICENSE', prefix+'LICENSE')
        archive.writestr(prefix+'Read me.txt', 'Use Python 3.11 or newer with venv and pip. Extract all files.\n'
                         'Open a terminal in this folder and run sh "Start Icon Studio.sh"\n'
                         'First launch needs internet access. Open app/manual.html for the guide.\n'
                         'For a desktop shortcut, choose nwn-icon-studio.svg beside the launcher as its icon.\n'+source)
    return windows, linux


if __name__ == '__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--local',action='store_true',help='Bundle local source without public release links')
    for artifact in package(parser.parse_args().local):
        print(artifact)
