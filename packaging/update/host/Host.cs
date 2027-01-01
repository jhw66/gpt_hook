using System;
using System.IO;
using System.Diagnostics;
using System.Drawing;
using System.Threading;
using System.Windows.Forms;
using System.Security.Cryptography;
using System.Web.Script.Serialization;
using System.Collections.Generic;
using System.Linq;

class Receipt {
    public string version {get;set;}
    public string schema {get;set;}
    public bool test {get;set;}
    public Dictionary<string, Item> files {get;set;}
}
class Item {
    public string sha256 {get;set;}
    public long size {get;set;}
}

static partial class Host {
    const string Installer = "app/UpdateEngine.exe";
    const string Core = @"app\MonitorCore.exe";
    const string ReceiptName = @"app\installed.json";
    const string Cache = @"cache\updates";
    const string Active = Cache + @"\active";
    const string Previous = Cache + @"\previous";
    const string Stage = Cache + @"\stage";
    const string Ready = Active + @"\ready";
    const string Trial = Active + @"\trial";
    const string Pending = Active + @"\pending";
    const string Title = "刻度 · 更新安装";
    static readonly string Home = Directory.GetParent(Application.StartupPath).FullName;
    static readonly string[] Parts = {Core, Installer, ReceiptName, ReceiptName+".sig", @"app\_internal",
        @"app\collector", "刻度.exe", "work-browser", "docs", "licenses", "README.md"};
    static Action<string,int> report = delegate {};
    static string Sha(byte[] data) {
        using(var sha = SHA256.Create())
            return BitConverter.ToString(sha.ComputeHash(data)).Replace("-", "").ToLowerInvariant();
    }
    static byte[] Verify(string file) {
        byte[] data = File.ReadAllBytes(file);
        using(var rsa = new RSACryptoServiceProvider()) {
            rsa.PersistKeyInCsp = false;
            rsa.FromXmlString(Pin.Key);
            if (!rsa.VerifyData(data, "SHA256", File.ReadAllBytes(file+".sig")))
                throw new InvalidDataException("更新签名不可信");
        }
        return data;
    }
    static Receipt Read(string dir) {
        var bytes = Verify(Path.Combine(dir, ReceiptName));
        var receipt = new JavaScriptSerializer { MaxJsonLength=4000000 }.Deserialize<Receipt>(
            System.Text.Encoding.UTF8.GetString(bytes));
#if TEST
        if (!receipt.test) throw new InvalidDataException("仅允许测试包");
#else
        if (receipt.test) throw new InvalidDataException("禁止测试包");
#endif
        return receipt;
    }
    static IEnumerable<string> Files(string path) {
        if ((File.GetAttributes(path) & FileAttributes.ReparsePoint)!=0)
            throw new IOException("不支持目录链接或文件链接");
        if (File.Exists(path)) yield return path;
        else foreach (string entry in Directory.EnumerateFileSystemEntries(path))
            foreach (var child in Files(entry)) yield return child;
    }
    static Receipt Validate(string dir) {
        var receipt = Read(dir);
        int count = 0;
        foreach(var part in Parts) {
            if(part.StartsWith(ReceiptName)) continue;
            foreach(string path in Files(Path.Combine(dir,part))) {
                string name = path.Substring(dir.Length+1).Replace('\\','/');
                Item item;
                if (!receipt.files.TryGetValue(name,out item) || item.size!=new FileInfo(path).Length ||
                    Sha(File.ReadAllBytes(path))!=item.sha256)
                    throw new InvalidDataException("文件校验失败 " + name);
                count++;
            }
        }
        if(count!=receipt.files.Count) throw new InvalidDataException("组件不完整");
        return receipt;
    }
    static int Start(string args, bool wait) {
        using(var child=Process.Start(new ProcessStartInfo(Path.GetFullPath(Core), args){
            UseShellExecute=false, WorkingDirectory=Home })) {
            if(wait) {
                if(!child.WaitForExit(60000)) throw new IOException("等待启动超时");
                return child.ExitCode;
            }
            return 0;
        }
    }
    // The entry point stays in place for recovery. Load the installed, signed
    // engine without locking its file so a release can replace it during install.
    public static int RunInstaller(int pid, bool rollback, bool defer, bool silent) {
        return Window(delegate { Install(pid,rollback,defer); },silent);
    }
    static int InstallWithEngine(string[] args, bool silent) {
        var expected=Read(".").files[Installer];
        var bytes=File.ReadAllBytes(Installer);
        if(Sha(bytes)!=expected.sha256) throw new InvalidDataException("安装器校验失败");
        var type=System.Reflection.Assembly.Load(bytes).GetType("Host",true);
        try {
            return (int)type.GetMethod("RunInstaller").Invoke(null,new object[]{
                int.Parse(args[1]),args[0]=="--rollback",args[2]=="exit",silent});
        } catch(System.Reflection.TargetInvocationException ex) {
            throw ex.InnerException;
        }
    }
    [STAThread]
    static int Main(string[] args) {
        Directory.SetCurrentDirectory(Home);
        Environment.SetEnvironmentVariable("PYINSTALLER_RESET_ENVIRONMENT","1");
        bool silent = args.Length>0 && args[0]=="--verify";
#if TEST
        silent |= Environment.GetEnvironmentVariable("KEDU_TEST")=="1";
#endif
        try {
            if(args.Length==3 && args[0]=="--verify")
                return Sha(Verify(args[1]))==args[2] ? 0 : 1;
            string id=Sha(System.Text.Encoding.UTF8.GetBytes(Home.ToUpperInvariant()));
            Process running = null;
            using(var mutex=new Mutex(false, @"Local\KeduUpdate-"+id)) {
                try { if(!mutex.WaitOne(0)) return 2; } catch(AbandonedMutexException) {}
                try {
                    Directory.CreateDirectory(Cache);
                    if(args.Length==3 && (args[0]=="--install" || args[0]=="--rollback")) {
                        return InstallWithEngine(args,silent);
                    }
                    if(Directory.Exists(Active))
                        return Window(delegate { Recover(args.Contains("--startup")); },silent);
                    if(args.Any(x=>!System.Text.RegularExpressions.Regex.IsMatch(x,@"^[-a-z0-9]+$"))) return 2;
                    if(args.Contains("--enable-logon")) return Start("--enable-logon",true);
                    running=Process.Start(new ProcessStartInfo(Path.GetFullPath(Core), string.Join(" ",args)){
                        UseShellExecute=false,WorkingDirectory=Home});
                } finally { mutex.ReleaseMutex(); }
            }
            using(running) {
                running.WaitForExit();
                return running.ExitCode;
            }
        } catch(Exception ex) {
            if(!silent) MessageBox.Show(ex.Message,Title,MessageBoxButtons.OK,MessageBoxIcon.Error);
            return 1;
        }
    }

    static int Window(Action work, bool silent) {
        if(silent) { work(); return 0; }
        Application.EnableVisualStyles();
        using(var form = new Form { Text=Title, ClientSize=new Size(460,164),
            Font=new Font("Microsoft YaHei UI",10), FormBorderStyle=FormBorderStyle.FixedDialog,
            StartPosition=FormStartPosition.CenterScreen, ControlBox=false,
            BackColor=Color.FromArgb(16,26,46), ForeColor=Color.White }) {
            var status=new Label { Left=26, Top=26, Width=410, Height=38, Text="准备更新…" };
            var bar=new ProgressBar { Left=26, Top=70, Width=408, Height=13 };
            form.Controls.AddRange(new Control[]{status,bar,new Label{Left=26,Top=103,Width=414,
                Text="请保持电脑开启。更新期间不会关闭 Codex。", ForeColor=Color.LightSteelBlue}});
            report=(text,progress)=>form.Invoke(new Action(delegate {status.Text=text;bar.Value=progress;}));
            Exception failure=null;
            form.Shown+=delegate {
                new Thread(delegate() {
                    try { work(); } catch(Exception ex) {failure=ex;}
                    finally {form.BeginInvoke(new Action(form.Close));}
                }).Start();
            };
            Application.Run(form);
            if(failure!=null) throw failure;
        }
        return 0;
    }
}
