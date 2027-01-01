using System;
using System.Collections.Generic;
using System.Drawing;
using System.IO;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;

internal sealed class PortableForm : Form
{
    private static readonly Color Ink = Color.FromArgb(25, 42, 65);
    private static readonly Color Muted = Color.FromArgb(75, 93, 116);
    private static readonly Color Accent = Color.FromArgb(24, 95, 176);
    private readonly TextBox folder = new TextBox();
    private readonly Button confirm = new Button();
    private readonly Button cancel = new Button();
    private readonly CheckBox desktop, programs, logon, launch;
    private readonly Label status;
    private readonly ProgressBar bar = new ProgressBar();
    private CancellationTokenSource pending;
    private bool busy;

    internal PortableForm(string root)
    {
        SuspendLayout();
        Text = Portable.Title + "  ·  便携版";
        Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        StartPosition = FormStartPosition.CenterScreen;
        FormBorderStyle = FormBorderStyle.FixedSingle;
        MaximizeBox = false;
        BackColor = Color.White;
        ForeColor = Ink;
        Font = new Font("Microsoft YaHei UI", 10f);
        AutoScaleDimensions = new SizeF(96, 96);
        AutoScaleMode = AutoScaleMode.Dpi;
        ClientSize = new Size(560, 434);

        var header = new Panel { BackColor = Ink, Bounds = new Rectangle(0, 0, 560, 86) };
        header.Controls.Add(new PictureBox { Image = Icon.ToBitmap(), SizeMode = PictureBoxSizeMode.Zoom,
            Bounds = new Rectangle(26, 20, 46, 46) });
        header.Controls.Add(new Label { Text = Portable.Title, Bounds = new Rectangle(87, 12, 315, 36),
            Font = new Font(Font.FontFamily, 16, FontStyle.Bold), ForeColor = Color.White });
        header.Controls.Add(new Label { Text = "Windows x64     /     便携版    v" + Bundle.Version,
            Bounds = new Rectangle(90, 49, 400, 26), ForeColor = Color.FromArgb(178, 211, 245) });
        Controls.Add(header);

        Caption("存放位置", 106, Ink).Font = new Font(Font, FontStyle.Bold);
        folder.AccessibleName = "存放位置";
        folder.Text = root;
        folder.SetBounds(28, 136, 405, 28);
        Controls.Add(folder);
#if SFX
        var browse = new Button { Text = "浏览…", Bounds = new Rectangle(443, 133, 89, 32) };
        browse.Click += ChooseFolder;
        Controls.Add(browse);
        Caption("可输入完整路径或浏览选择空文件夹。程序和数据保存在此目录。", 174, Muted);
        confirm.Text = "解压便携版";
#else
        folder.ReadOnly = true;
        folder.Width = 504;
        Caption("按住 Shift 双击刻度.exe 可再次打开此页。", 174, Muted);
        confirm.Text = "确定";
#endif
        desktop = Option("创建桌面快捷方式", 28, 213);
        programs = Option("添加到开始菜单", 287, 213);
        logon = Option("登录 Windows 时启动", 28, 248);
        launch = Option("完成后打开刻度", 287, 248);
        launch.Checked = true;
        Caption("未勾选的快捷方式和登录任务会保持原状。", 288, Muted);
        bar.SetBounds(28, 328, 504, 8);
        bar.Visible = false;
        Controls.Add(bar);
        status = Caption("可在设置中关闭自启。", 371, Muted);
        status.MaximumSize = new Size(265, 0);

        confirm.SetBounds(404, 361, 128, 43);
        confirm.FlatStyle = FlatStyle.Flat;
        confirm.FlatAppearance.BorderSize = 0;
        confirm.BackColor = Accent;
        confirm.ForeColor = Color.White;
        confirm.Click += Confirm;
        cancel.SetBounds(302, 361, 90, 43);
        cancel.Text = "取消";
        cancel.Click += delegate { Close(); };
        Controls.Add(cancel);
        Controls.Add(confirm);
        AcceptButton = confirm;
        CancelButton = cancel;
        FormClosing += delegate(object sender, FormClosingEventArgs e) {
            if (!busy) return;
            e.Cancel = true;
            if (pending != null) pending.Cancel();
        };
        ResumeLayout(true);
    }

    private Label Caption(string text, int top, Color color)
    {
        // Fixed label bounds can be scaled repeatedly by WinForms on high-DPI screens.
        // Let captions fit their text so they never cover the path or Browse button.
        var label = new Label { AutoSize = true, Text = text, ForeColor = color, Location = new Point(26, top) };
        Controls.Add(label);
        return label;
    }

    private CheckBox Option(string text, int left, int top)
    {
        var option = new CheckBox { Text = text, Bounds = new Rectangle(left, top, 245, 28) };
        Controls.Add(option);
        return option;
    }

#if SFX
    private void ChooseFolder(object sender, EventArgs e)
    {
        using (var picker = new FolderBrowserDialog {
            Description = "选择存放刻度的空文件夹，或点击“新建文件夹”。",
            ShowNewFolderButton = true
        })
        {
            if (picker.ShowDialog(this) == DialogResult.OK)
                folder.Text = picker.SelectedPath;
        }
    }
#endif

    private void SetBusy(bool value)
    {
        busy = value;
        foreach (Control item in Controls)
            if (item is CheckBox || item is Button || item == folder) item.Enabled = !value;
        cancel.Enabled = true;
        bar.Visible = value;
    }

    private async void Confirm(object sender, EventArgs e)
    {
        if (busy) return;
        string root = folder.Text;
        SetBusy(true);
        var warnings = new List<string>();
        try
        {
#if SFX
            root = Payload.Destination(root);
            using (pending = new CancellationTokenSource())
            {
                status.Text = "正在校验并解压…";
                bar.Value = 0;
                var progress = new Progress<int>(n => {
                    bar.Value = n;
                    status.Text = "正在解压    " + n + "%";
                });
                await Task.Run(() => Payload.Extract(root, progress, pending.Token));
            }
            pending = null;
#endif
            cancel.Enabled = false;
            bar.Visible = false;
            status.Text = "正在应用所选选项…";
            if (!File.Exists(Path.Combine(root, Portable.MainExe)))
                throw new IOException("找不到主程序，请完整解压便携包。");
            // Finish first-run setup even if the user elects to launch later.
            // Only create an empty settings object. Existing preferences stay intact.
            var settings = Path.Combine(root, @"config\settings.json");
            if (!File.Exists(settings))
            {
                Directory.CreateDirectory(Path.GetDirectoryName(settings));
                using (var stream = new FileStream(settings, FileMode.CreateNew, FileAccess.Write))
                using (var writer = new StreamWriter(stream)) writer.Write("{}");
            }
            if (desktop.Checked) Link(Environment.SpecialFolder.DesktopDirectory, root, warnings);
            if (programs.Checked) Link(Environment.SpecialFolder.Programs, root, warnings);
            if (logon.Checked)
            {
                try { await Task.Run(() => Portable.StartMonitor(root, "--enable-logon")); }
                catch (Exception error) { warnings.Add(error.Message); }
            }
            if (launch.Checked)
            {
                try { Portable.StartMonitor(root, ""); }
                catch (Exception error) { warnings.Add(error.Message); }
            }
            if (warnings.Count > 0)
                MessageBox.Show(this, "便携程序已就绪，以下选项未完成：\n\n" + String.Join("\n", warnings),
                    Text, MessageBoxButtons.OK, MessageBoxIcon.Warning);
            else if (!launch.Checked)
                MessageBox.Show(this, "以后请双击此文件启动：\n" + Path.Combine(root, "刻度.exe"), Text);
            busy = false;
            Close();
        }
        catch (OperationCanceledException)
        {
            status.Text = "已取消解压。";
        }
        catch (Exception error)
        {
            status.Text = "请检查路径和写入权限后重试。";
            MessageBox.Show(this, error.Message, Text, MessageBoxButtons.OK, MessageBoxIcon.Warning);
        }
        finally
        {
            pending = null;
            if (!IsDisposed) SetBusy(false);
        }
    }

    private static void Link(Environment.SpecialFolder folder, string root, List<string> warnings)
    {
        try { Portable.CreateShortcut(Environment.GetFolderPath(folder), root); }
        catch (Exception error) { warnings.Add(error.Message); }
    }
}
