using System;
using System.IO;
using System.Linq;
using System.Threading;
using System.Diagnostics;

static partial class Host {
    static void Copy(string from, string to) {
        foreach(string file in Files(from)) {
            string dest=to+file.Substring(from.Length);
            Directory.CreateDirectory(Path.GetDirectoryName(dest));
            File.Copy(file,dest,true);
        }
    }
    static void Remove(string path) {
        if(Directory.Exists(path)) {
            Files(path).Count(); // refuse junctions before recursive removal
            Directory.Delete(path,true);
        } else if(File.Exists(path)) File.Delete(path);
    }
    static void Transfer(string from,string to,bool replace) {
        foreach(string part in Parts) {
            var dest=Path.Combine(to,part);
            // Keep the root launcher available even across an interrupted copy.
            if(replace && part=="刻度.exe" && File.Exists(dest)) {
                string next=Active+@"\launcher.new";
                Copy(Path.Combine(from,part),next);
                File.Replace(next,dest,null);
                continue;
            }
            if(replace) Remove(dest);
            Copy(Path.Combine(from,part),dest);
        }
    }
    static void Mark(string path) {
        using(var stream=File.Create(path)) {stream.WriteByte(1);stream.Flush(true);}
    }
    // Keep in sync with Sources.database and updates/health.py. Include the snapshot
    // when recovering so that deleting a database during a failed trial is reversible.
    static string[] UserFiles() {
        var databases = new[]{"monitor", "account", "network"}.ToList();
        foreach(var folder in new[]{"data", Active+@"\snapshot\data"}) {
            if(!Directory.Exists(folder)) continue;
            foreach(var path in Directory.GetFiles(folder, "monitor-*.sqlite3*")) {
                string name = Path.GetFileName(path);
                if(System.Text.RegularExpressions.Regex.IsMatch(name,
                    @"^monitor-[0-9a-fA-F]{20}\.sqlite3(?:-wal|-shm|-journal)?$"))
                    databases.Add(name.Split('.')[0]);
            }
        }
        return new[]{@"config\settings.json", @"config\sources.json"}
            .Concat(databases.Distinct(StringComparer.OrdinalIgnoreCase).SelectMany(name =>
                new[]{"","-wal","-shm","-journal"}.Select(ext => @"data\"+name+".sqlite3"+ext))).ToArray();
    }
    static void Snapshot() {
        foreach(string path in UserFiles())
            if(File.Exists(path)) Copy(path,Active+@"\snapshot\"+path);
        Mark(Trial);
    }
    static void Restore() {
        report("恢复上一版本",85);
        Validate(Active+@"\old");
        Transfer(Active+@"\old",".",true);
        Validate(".");
        if(File.Exists(Trial)) {
            foreach(string path in UserFiles()) {
                var backup=Active+@"\snapshot\"+path;
                if(File.Exists(backup)) Copy(backup,path);
                else if(File.Exists(path)) File.Delete(path);
            }
        }
        File.Delete(Pending);
        Remove(Active);
        File.WriteAllText(Cache+@"\result.txt","更新失败，已恢复原版本和数据");
    }
    static void Commit() {
        Remove(Previous);
        Directory.Move(Active,Previous);
        File.WriteAllText(Cache+@"\result.txt","安装成功 · "+Read(".").version);
        try {
            Remove(Stage);
            foreach(var partial in Directory.GetFiles(Cache,"*.part")) File.Delete(partial);
        } catch(IOException) {} catch(UnauthorizedAccessException) {}
        report("安装完成",100);
    }
    static void CheckStart(bool startup) {
        report("验证启动和本地数据",80);
        Validate(".");
        Snapshot();
        using(var child=Process.Start(new ProcessStartInfo(Path.GetFullPath(Core),
            "--update-trial"+(startup?" --startup":"")){UseShellExecute=false,WorkingDirectory=Home})) {
            for(int i=0;i<900;i++) {
                if(File.Exists(Ready)) {Commit();return;}
                if(child.WaitForExit(100)) break;
            }
            if(!child.HasExited) {
                child.Kill();
                child.WaitForExit();
            }
            if(File.Exists(Ready)) {Commit();return;}
            throw new IOException("启动验证失败");
        }
    }
    static void Recover(bool startup) {
        if(File.Exists(Ready)) Commit();
        else if(!File.Exists(Pending)) Remove(Active);
        else if(File.Exists(Active+@"\replaced") && !File.Exists(Trial)) {
            try { CheckStart(startup); return; }
            catch { if(File.Exists(Ready)) throw; Restore(); }
        } else Restore();
        Start(startup?"--startup":"",false);
    }
    static void Install(int pid,bool rollback,bool defer) {
        if(Directory.Exists(Active)) throw new IOException("请先重新启动刻度以恢复未完成的更新");
        report("等待刻度和网络采集器退出",8);
        try {
            using(var parent=Process.GetProcessById(pid))
                if(!parent.WaitForExit(60000)) throw new IOException("刻度仍在运行");
        } catch(ArgumentException) {}
        string src=rollback?Previous+@"\old":Stage;
        try {
            report("复核签名及组件",20);
            var current=Validate(".");
            var next=Validate(src);
            if(next.schema!=current.schema || !rollback && new Version(next.version)<=new Version(current.version))
                throw new IOException("版本或数据格式不兼容，已取消安装");
            if(rollback && new Version(next.version)>=new Version(current.version))
                throw new IOException("没有可回退的旧版本");
            var bytes=Parts.SelectMany(p=>Files(p)).Concat(UserFiles().Where(File.Exists))
                .Sum(p=>new FileInfo(p).Length);
            if(new DriveInfo(Path.GetPathRoot(Home)).AvailableFreeSpace<bytes+67108864)
                throw new IOException("空间不足，无法安全备份");
            report("备份当前版本",38);
            for(int attempt=0;;attempt++) {
                try {
                    using(var collector=File.Open(@"app\collector\CodexNetworkCollector.exe",
                        FileMode.Open,FileAccess.Read,FileShare.None)) {}
                    break;
                } catch(IOException) {
                    if(attempt>=40) throw new IOException("网络采集器仍在使用，已取消安装");
                    Thread.Sleep(250);
                }
            }
            Transfer(".",Active+@"\old",false);
            Validate(Active+@"\old");
            Mark(Pending);
            report("安装已验证的组件",60);
            Transfer(src,".",true);
            Validate(".");
            Mark(Active+@"\replaced");
            if(!defer) CheckStart(false);
            else report("已安装，下次启动时验证",100);
        } catch {
            if(!File.Exists(Ready)) {
                if(File.Exists(Pending)) Restore();
                else Remove(Active);
                if(!defer) Start("",false);
            }
            throw;
        }
    }
}
