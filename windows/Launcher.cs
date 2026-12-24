// NWN Icon Studio Windows launcher. Build with windows/build.py.
using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Net;
using System.Reflection;
using System.Runtime.InteropServices;
using IPersistFile=System.Runtime.InteropServices.ComTypes.IPersistFile;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;

[assembly: AssemblyTitle("NWN Icon Studio")]
[assembly: AssemblyProduct("NWN Icon Studio")]
[assembly: AssemblyVersion("0.2.11.0")]

namespace IconStudio {
    internal sealed class Launcher : Form {
        readonly Setup setup;
        readonly Label headline=new Label(), message=new Label();
        readonly CheckBox shortcut=new CheckBox();
        readonly ProgressBar bar=new ProgressBar();
        readonly Button action=new Button(), close=new Button();
        Process server;
        string url;
        bool busy, stopping, repair;

        [STAThread]
        static void Main() {
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            bool first;
            using(var instance=new Mutex(true,@"Local\NWNIconStudio-Desktop",out first)) {
                if (!first) {
                    MessageBox.Show("Studio is already open. Choose NWN Icon Studio on the taskbar to return to it.",Setup.Title);
                    return;
                }
                try {
                    string arch=Environment.GetEnvironmentVariable("PROCESSOR_ARCHITEW6432") ??
                                Environment.GetEnvironmentVariable("PROCESSOR_ARCHITECTURE");
                    string home=Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
                    Application.Run(new Launcher(new Setup(home,arch)));
                } catch(Exception e) {
                    MessageBox.Show(e.Message,Setup.Title,MessageBoxButtons.OK,MessageBoxIcon.Error);
                }
            }
        }

        Launcher(Setup install) {
            setup=install;
            Text=Setup.Title+"  "+Setup.Version;
            Icon=Icon.ExtractAssociatedIcon(Application.ExecutablePath);
            Font=new Font("Segoe UI",10);
            AutoScaleDimensions=new SizeF(96,96);
            AutoScaleMode=AutoScaleMode.Dpi;
            FormBorderStyle=FormBorderStyle.FixedSingle;
            MaximizeBox=false;
            StartPosition=FormStartPosition.CenterScreen;
            ClientSize=new Size(512,290);
            BackColor=Color.FromArgb(245,245,240);
            ForeColor=Color.FromArgb(25,55,57);
            headline.SetBounds(0,0,512,68);
            headline.Font=new Font("Segoe UI",16,FontStyle.Bold);
            headline.Padding=new Padding(20,0,0,0);
            headline.TextAlign=ContentAlignment.MiddleLeft;
            headline.Text="Set up NWN Icon Studio";
            headline.BackColor=Color.FromArgb(22,36,38);
            headline.ForeColor=Color.FromArgb(250,222,174);
            message.SetBounds(22,82,465,95);
            message.UseMnemonic=false;
            message.Text=setup.HasRuntime
                ? "Studio can use its existing tools on this PC. Choose Set up and open to start this version."
                : "Studio will download about 50 MB from Python.org and PyPI for this Windows account. It keeps its own Python and image tools. Other programs stay as they are.";
            shortcut.SetBounds(22,180,460,28);
            shortcut.Text="Create a desktop shortcut for NWN Icon Studio";
            shortcut.Checked=true;
            bar.SetBounds(22,186,467,12);
            bar.Style=ProgressBarStyle.Marquee;
            bar.Visible=false;
            close.SetBounds(217,230,106,39);
            close.Text="Cancel";
            close.Click+=(o,e)=>Close();
            action.SetBounds(333,230,156,39);
            action.BackColor=Color.FromArgb(10,98,86);
            action.ForeColor=Color.White;
            action.FlatStyle=FlatStyle.Flat;
            action.Text="Set up and open";
            action.Click+=async(o,e)=>{if(url!=null) OpenBrowser(); else await Start();};
            AcceptButton=action;
            Controls.AddRange(new Control[]{headline,message,shortcut,bar,close,action});
            Shown+=async(o,e)=> {
                if (setup.HasApp && setup.HasRuntime) {
                    shortcut.Checked=false;
                    shortcut.Visible=false;
                    await Start();
                }
            };
        }

        static ProcessStartInfo Python(string file, string args, string dir) {
            return new ProcessStartInfo(file,args) {
                UseShellExecute=false,CreateNoWindow=true,WorkingDirectory=dir,
                RedirectStandardInput=true,RedirectStandardOutput=true,RedirectStandardError=true
            };
        }
        static void CheckRuntime(string exe) {
            string args="-I -B -c \"import sys, numpy, PIL, tkinter, PIL.Image, PIL.ImageDraw; "+
                "assert sys.version_info[:3]==(3,14,11) and numpy.__version__=='2.5.5' and PIL.__version__=='13.0.0'\"";
            using(var test=Process.Start(Python(exe,args,Path.GetDirectoryName(exe)))) {
                test.StandardError.ReadToEndAsync();
                test.StandardOutput.ReadToEndAsync();
                if(!test.WaitForExit(60000)) {
                    test.Kill();
                    throw new IOException("The image tools did not start within a minute.");
                }
                if(test.ExitCode!=0) throw new IOException("The image tools could not start. Check your Windows version and try again.");
            }
        }
        async Task Start() {
            if (busy) return;
            busy=true;
            action.Enabled=close.Enabled=false;
            bar.Visible=true;
            shortcut.Visible=false;
            headline.Text="Opening NWN Icon Studio";
            message.Text="Checking the files on this PC...";
            var progress=new Progress<string>(text=>message.Text=text);
            try {
                bool download=repair||!setup.HasRuntime;
                if(download) {
                    headline.Text="Preparing your first launch";
                    ServicePointManager.SecurityProtocol=SecurityProtocolType.Tls12;
                    await Task.Run(()=>setup.InstallRuntime(Setup.Download,CheckRuntime,((IProgress<string>)progress).Report));
                }
                if(!setup.HasApp||repair) setup.InstallApp();
                repair=false;
                message.Text="Starting the local editor...";
                server=Process.Start(Python(setup.Python,"-E -s -B -u icon_studio.py --launcher",setup.App));
                var errors=server.StandardError.ReadToEndAsync();
                var read=server.StandardOutput.ReadLineAsync();
                if(await Task.WhenAny(read,Task.Delay(60000))!=read)
                    throw new IOException("Studio took too long to open.");
                var line=await read;
                Uri local;
                if(!Uri.TryCreate(line,UriKind.Absolute,out local) || local.Scheme!="http" ||
                   local.Host!="127.0.0.1" || local.AbsolutePath!="/" || local.UserInfo!="" || local.Port<1 ||
                   local.Query!="" || !System.Text.RegularExpressions.Regex.IsMatch(local.Fragment,"^#[A-Za-z0-9_-]+$"))
                    throw new IOException("The local editor could not start.");
                url=local.AbsoluteUri;
                if(shortcut.Checked) {
                    try { MakeShortcut(); }
                    catch(Exception e) {
                        MessageBox.Show(this,"Studio is ready, but the shortcut could not be created. Keep the launcher for next time.\n\n"+e.Message,Setup.Title);
                    }
                    shortcut.Checked=false;
                }
                headline.Text="Studio is running";
                action.Text="Open browser";
                close.Text="Stop Studio";
                OpenBrowser();
                WatchServer(errors);
            } catch(Exception ex) {
                StopServer();
                headline.Text="Studio could not open";
                message.Text=ex is WebException ? "The download failed. Check your connection and try again." : ex.Message;
                repair=setup.HasRuntime;
                action.Text=repair ? "Repair and open" : "Try again";
                if(repair) message.Text+=" Repair downloads a fresh copy of the tools (about 50 MB).";
                close.Text="Close";
                shortcut.Visible=shortcut.Checked;
            } finally {
                busy=false;
                bar.Visible=false;
                action.Enabled=close.Enabled=true;
            }
        }

        void OpenBrowser() {
            message.Text="Keep this window open while you work. Closing the last editor tab will stop Studio after about 20 seconds.";
            try { Process.Start(new ProcessStartInfo(url){UseShellExecute=true}); }
            catch { message.Text="Open this address in your browser. Keep this window open while you work.\n\n"+url; }
        }

        async void WatchServer(Task<string> errors) {
            await errors;
            if(stopping||IsDisposed||url==null) return;
            if(server.WaitForExit(1500) && server.ExitCode==0) {
                StopServer();
                Close();
                return;
            }
            StopServer();
            headline.Text="Studio has stopped";
            message.Text="Choose Open again to restart the editor.";
            action.Text="Open again";
            close.Text="Close";
        }

        // These slots follow IShellLinkW in the Windows SDK. The unused
        // members reserve their vtable positions. No script host is needed.
        [ComImport, Guid("00021401-0000-0000-C000-000000000046")]
        class ShellLink {}
        [ComImport, Guid("000214F9-0000-0000-C000-000000000046"),
         InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
        interface IShellLinkW {
            void GetPath(); void GetIDList(); void SetIDList(); void GetDescription();
            void SetDescription([MarshalAs(UnmanagedType.LPWStr)] string description);
            void GetWorkingDirectory();
            void SetWorkingDirectory([MarshalAs(UnmanagedType.LPWStr)] string directory);
            void GetArguments(); void SetArguments(); void GetHotkey(); void SetHotkey();
            void GetShowCmd(); void SetShowCmd(); void GetIconLocation();
            void SetIconLocation([MarshalAs(UnmanagedType.LPWStr)] string icon,int index);
            void SetRelativePath(); void Resolve();
            void SetPath([MarshalAs(UnmanagedType.LPWStr)] string path);
        }

        void MakeShortcut() {
            string desktop=Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory);
            if (String.IsNullOrEmpty(desktop)) throw new IOException("Windows could not locate the desktop.");
            string path=Path.Combine(desktop,Setup.Title+".lnk");
            if(File.Exists(path) && MessageBox.Show(this,
                "There is already a shortcut named NWN Icon Studio. Point it to this version?",
                Setup.Title,MessageBoxButtons.YesNo,MessageBoxIcon.Question,
                MessageBoxDefaultButton.Button2)!=DialogResult.Yes) return;
            var link=(IShellLinkW)new ShellLink();
            try {
                link.SetPath(setup.Installed);
                link.SetWorkingDirectory(setup.App);
                link.SetIconLocation(setup.Installed,0);
                link.SetDescription("Open NWN Icon Studio");
                ((IPersistFile)link).Save(path,true);
                if(!File.Exists(path)) throw new IOException("No file appeared on the desktop.");
            } finally {
                Marshal.FinalReleaseComObject(link);
            }
        }

        void StopServer() {
            url=null;
            if(server==null) return;
            using (var child=server) {
                server=null;
                try { child.StandardInput.Close(); } catch(IOException) {}
                if(!child.WaitForExit(3000)) {
                    try { child.Kill(); } catch(InvalidOperationException) {}
                }
            }
        }
        protected override void OnFormClosing(FormClosingEventArgs e) {
            if(e.CloseReason==CloseReason.UserClosing) {
                if(busy) {e.Cancel=true;return;}
                if(url!=null && MessageBox.Show(this,"Stop Studio? Finish any export and save any recipes you want to keep first.",
                    Setup.Title,MessageBoxButtons.YesNo,MessageBoxIcon.Question,MessageBoxDefaultButton.Button2)!=DialogResult.Yes) {
                    e.Cancel=true;return;
                }
            }
            stopping=true;
            StopServer();
            base.OnFormClosing(e);
        }
    }
}
