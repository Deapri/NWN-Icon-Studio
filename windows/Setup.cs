// First-run setup for the standalone launcher. Files stay under LocalAppData.
using System;
using System.IO;
using System.IO.Compression;
using System.Net;
using System.Reflection;
using System.Security.Cryptography;

namespace IconStudio {
    internal sealed class Package {
        internal readonly string Name, Url, Sha;
        internal Package(string name, string url, string sha) {
            Name=name; Url=url; Sha=sha;
        }
        internal void Verify(string file) {
            using (var h=SHA256.Create())
            using (var f=File.OpenRead(file)) {
                var digest=BitConverter.ToString(h.ComputeHash(f)).Replace("-","");
                if (!String.Equals(digest,Sha,StringComparison.OrdinalIgnoreCase))
                    throw new InvalidDataException(Name+" did not match the expected download. Nothing was installed. Try again.");
            }
        }
    }

    internal sealed class Setup {
        internal const string Version="0.2.18";
        internal const string Title="NWN Icon Studio";
        internal const string Launcher="Start Icon Studio.exe";
        internal readonly string Root, Runtime, App;
        internal string Python {get {return Path.Combine(Runtime,"python.exe");}}
        internal string Installed {get {return Path.Combine(App,Launcher);}}
        internal readonly Package[] Packages;
        internal static readonly string[] Assets={
            "studio.html","manual.html","layers.html","icon_studio.py","studio.py",
            "limits.py","resources.py","models.py","icon_dyes.py","painter.py","README.md","requirements.txt"
        };

        internal Setup(string root, string arch) {
            if (String.IsNullOrWhiteSpace(root)) throw new IOException("Your local application folder is unavailable.");
            bool arm=String.Equals(arch,"ARM64",StringComparison.OrdinalIgnoreCase);
            if (!arm && !String.Equals(arch,"AMD64",StringComparison.OrdinalIgnoreCase))
                throw new PlatformNotSupportedException("This edition needs 64-bit Windows on an Intel, AMD or ARM PC.");
            Root=Path.Combine(root,Title);
            App=Path.Combine(Root,Version);
            Runtime=Path.Combine(Root,"python-3.14.11-numpy-2.5.5-pillow-13.0.0-"+(arm?"arm64":"x64"));
            Packages=arm ? new [] {
                new Package("Python","https://www.python.org/ftp/python/3.14.11/python-3.14.11-arm64.zip",
                    "4aebca86f3c049fbea42fc3b22991b5e8db01e6f9ec705e9d7b1253c649039af"),
                new Package("NumPy","https://files.pythonhosted.org/packages/1b/e7/abe56b23f4dddf8277429d0efa442abac4c1940ec776c1b707c1e58435e8/numpy-2.5.5-cp314-cp314-win_arm64.whl",
                    "2abd39cfbb3d2af11e9bc8cc92b08cd089b0975fe9b1a30c8b7c740c67d397ce"),
                new Package("Pillow","https://files.pythonhosted.org/packages/41/9f/e5b51f2ce8ef4563215334035403ce61a244f93a2e65c24a940131618f87/pillow-13.0.0-cp314-cp314-win_arm64.whl",
                    "a6aaa7871aebca081eb5c45f83e845bbd9712ae99fa9286dbfdcee835e63f4b4")
            } : new [] {
                new Package("Python","https://www.python.org/ftp/python/3.14.11/python-3.14.11-amd64.zip",
                    "3cc72b5a42e613a1927f9fcf8c595760164fb488ec86db37bda4d6c6f0e75d6e"),
                new Package("NumPy","https://files.pythonhosted.org/packages/74/e2/494516771374b43060c1b778b371cba53d576abd3aee1275eecd73896e3b/numpy-2.5.5-cp314-cp314-win_amd64.whl",
                    "20145b11776d2f7570cd61351b156a51d3a341822282095baa819d87272bc710"),
                new Package("Pillow","https://files.pythonhosted.org/packages/50/e2/7ad17747517e4c813dca78257d6bb593466f8231baf1384bc98d92745edb/pillow-13.0.0-cp314-cp314-win_amd64.whl",
                    "f7cbb7a64e7ec664775195e4f81923bc8a93d9451b963f844e59118f63147a7a")
            };
        }

        internal bool HasRuntime {
            get {
                return File.Exists(Python) && File.Exists(Path.Combine(Runtime,"python314.dll"))
                    && File.Exists(Path.Combine(Runtime,"Lib","site-packages","numpy","__init__.py"))
                    && File.Exists(Path.Combine(Runtime,"Lib","site-packages","PIL","Image.py"));
            }
        }
        internal bool HasApp {
            get {
                return File.Exists(Installed) && Array.TrueForAll(Assets,f=>File.Exists(Path.Combine(App,f)));
            }
        }

        internal static void Download(Package part, string filename) {
            var req=(HttpWebRequest)WebRequest.Create(part.Url);
            req.UserAgent="NWN-Icon-Studio/"+Version;
            req.Timeout=45000;
            req.ReadWriteTimeout=45000;
            req.AllowAutoRedirect=false;
            using(var response=(HttpWebResponse)req.GetResponse()) {
                if (response.StatusCode!=HttpStatusCode.OK) throw new IOException("Could not download "+part.Name+".");
                using (var input=response.GetResponseStream())
                using (var output=new FileStream(filename,FileMode.CreateNew,FileAccess.Write)) {
                    var buffer=new byte[65536];
                    int n;
                    while((n=input.Read(buffer,0,buffer.Length))>0) {
                        if (output.Length+n>64*1024*1024) throw new InvalidDataException("Unexpected file size for "+part.Name+".");
                        output.Write(buffer,0,n);
                    }
                }
            }
        }

        internal void InstallRuntime(Action<Package,string> download, Action<string> verifyPython, Action<string> status) {
            // Unpack only the pinned archives. Both wheels store all package files
            // at their root and require no install scripts or .data relocation.
            string work=Path.Combine(Root,"setup-"+Guid.NewGuid().ToString("N"));
            string stage=Path.Combine(work,"python");
            Directory.CreateDirectory(work);
            try {
                for(int i=0;i<Packages.Length;i++) {
                    Package part=Packages[i];
                    status("Downloading "+part.Name+" ("+(i+1)+" of 3)...");
                    var file=Path.Combine(work,part.Name+".zip");
                    download(part,file);
                    status("Checking and unpacking "+part.Name+"...");
                    part.Verify(file);
                    ZipFile.ExtractToDirectory(file,i==0 ? stage : Path.Combine(stage,"Lib","site-packages"));
                    File.Delete(file);
                }
                status("Testing the image tools...");
                verifyPython(Path.Combine(stage,"python.exe"));
                var backup=Path.Combine(work,"previous");
                if (Directory.Exists(Runtime)) Directory.Move(Runtime,backup);
                try { Directory.Move(stage,Runtime); }
                catch {
                    if (Directory.Exists(backup) && !Directory.Exists(Runtime)) Directory.Move(backup,Runtime);
                    throw;
                }
            } finally {
                // Keep the earlier installation if restoring it failed.
                if (Directory.Exists(Runtime) || !Directory.Exists(Path.Combine(work,"previous"))) {
                    try { Directory.Delete(work,true); } catch(IOException) {} catch(UnauthorizedAccessException) {}
                }
            }
        }

        internal void InstallApp() {
            Directory.CreateDirectory(App);
            var assembly=Assembly.GetExecutingAssembly();
            foreach (string file in Assets) {
                using(var input=assembly.GetManifestResourceStream(file)) {
                    if(input==null) throw new InvalidDataException("This launcher is missing "+file+". Please download a fresh copy.");
                    using(var output=File.Create(Path.Combine(App,file))) input.CopyTo(output);
                }
            }
            if (!String.Equals(assembly.Location,Installed,StringComparison.OrdinalIgnoreCase))
                File.Copy(assembly.Location,Installed,true);
        }
    }
}
