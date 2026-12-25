"""Build the standalone AnyCPU Windows Forms launcher with csc or Mono mcs."""
import os
from pathlib import Path
import re
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
LAUNCHER = ROOT/'Start Icon Studio.exe'


def app_files():
    """The same Studio files go into the launcher and the Linux download."""
    code = (ROOT/'windows/Setup.cs').read_text(encoding='utf8')
    files = re.findall(r'"([^"]+)"',code.split('string[] Assets={',1)[1].split('};',1)[0])
    assert {'icon_studio.py','studio.html','manual.html'} <= set(files)
    return files


def build():
    compiler = os.environ.get('CSC') or shutil.which('csc') or shutil.which('mcs')
    if not compiler:
        raise SystemExit('Choose a .NET Framework C# compiler with CSC or put mcs on PATH.')
    files = app_files()
    libs = ['System','System.Core','System.Windows.Forms','System.Drawing',
            'System.IO.Compression','System.IO.Compression.FileSystem']
    cmd = [compiler,'-nologo','-target:winexe','-platform:anycpu','-optimize+',
           '-win32icon:windows/studio.ico','-out:'+LAUNCHER.name]
    cmd += ['-r:'+name+'.dll' for name in libs]
    cmd += ['-resource:'+name+','+name for name in files]
    subprocess.run(cmd+['windows/Setup.cs','windows/Launcher.cs'],cwd=ROOT,check=True)
    print(LAUNCHER)


if __name__ == '__main__':
    build()
