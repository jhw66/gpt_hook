using System;
using System.Diagnostics;
using System.IO;
using System.Windows.Forms;

internal static class Portable
{
    public const string Title = "刻度 · Codex";
    public const string MainExe = @"app\CodexUsageMonitor.exe";

    [STAThread]
    private static int Main(string[] args)
    {
        try
        {
            string root = Path.GetDirectoryName(Application.ExecutablePath);
#if SFX
            // The non-interactive mode only unpacks. It cannot start programs or change Windows settings.
            if (args.Length == 2 && args[0] == "--extract")
            {
                Payload.Extract(args[1], null, System.Threading.CancellationToken.None);
                return 0;
            }
            if (args.Length != 0) return 2;
            root = Path.Combine(root, "刻度");
#else
            if (args.Length == 0 && File.Exists(Path.Combine(root, @"config\settings.json")) &&
                (Control.ModifierKeys & Keys.Shift) == 0)
            {
                StartMonitor(root, "");
                return 0;
            }
            if (args.Length != 0 && !(args.Length == 1 && args[0] == "--options")) return 2;
#endif
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            using (var form = new PortableForm(root)) Application.Run(form);
            return 0;
        }
        catch (Exception error)
        {
            if (args.Length == 0)
                MessageBox.Show(error.Message, Title, MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
    }

    internal static void StartMonitor(string root, string arguments)
    {
        string exe = Path.Combine(root, MainExe);
        if (!File.Exists(exe)) throw new FileNotFoundException("缺少主程序，请重新完整解压便携包。");
        using (var process = Process.Start(new ProcessStartInfo(exe, arguments) {
            WorkingDirectory = root, UseShellExecute = false
        }))
        {
            if (arguments == "--enable-logon" && (!process.WaitForExit(30000) || process.ExitCode != 0))
                throw new InvalidOperationException("登录启动未确认，请到侧栏设置中检查。");
        }
    }

    internal static void CreateShortcut(string folder, string root)
    {
        if (String.IsNullOrEmpty(folder)) throw new IOException("无法获取快捷方式目录。");
        string path = Path.Combine(folder, Title + ".lnk");
        string exe = Path.Combine(root, MainExe);
        dynamic shell = Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell", true));
        if (File.Exists(path))
        {
            dynamic existing = shell.CreateShortcut(path);
            if (String.Equals(existing.TargetPath, exe, StringComparison.OrdinalIgnoreCase) &&
                String.IsNullOrEmpty(existing.Arguments)) return;
            throw new IOException("已保留同名快捷方式，请先移走旧快捷方式再重试。\n" + path);
        }
        // Save a new link, never carry over arguments from a pre-existing shortcut.
        string temp = Path.Combine(folder, Guid.NewGuid().ToString("N") + ".lnk");
        try
        {
            dynamic link = shell.CreateShortcut(temp);
            link.TargetPath = exe;
            link.WorkingDirectory = root;
            link.IconLocation = exe + ",0";
            link.Description = Title;
            link.Save();
            File.Move(temp, path);
        }
        finally { if (File.Exists(temp)) File.Delete(temp); }
    }
}
