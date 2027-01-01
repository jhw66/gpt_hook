using System;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Reflection;
using System.Security.Cryptography;
using System.Text;
using System.Threading;

internal static class Payload
{
    internal static string Destination(string input)
    {
        string path = input.Trim().Replace('/', '\\');
        if (path.Length < 4 || path[1] != ':' || path[2] != '\\' || path.IndexOf(':', 2) >= 0)
            throw new IOException(@"请输入本地磁盘上的完整文件夹路径，例如 D:\软件\刻度。");
        string root = Path.GetFullPath(path).TrimEnd('\\');
        if (root.Length <= 2 || File.Exists(root))
            throw new IOException("请选择一个单独的文件夹。");
        if (Directory.Exists(root))
        {
            if ((File.GetAttributes(root) & FileAttributes.ReparsePoint) != 0)
                throw new IOException("请选择实际目录，不能使用目录链接。");
            if (Directory.EnumerateFileSystemEntries(root).Any())
                throw new IOException("目标文件夹已有内容，请选择新目录或空目录。升级前请备份 data 和 config。");
        }
        return root;
    }

    internal static string RelativeName(string name)
    {
        if (!name.StartsWith(Bundle.Prefix, StringComparison.Ordinal))
            throw new InvalidDataException("压缩包的根目录不匹配。");
        string relative = name.Substring(Bundle.Prefix.Length);
        foreach (string part in relative.Split('/'))
            if (part.Length == 0 || part.EndsWith(".") || part.EndsWith(" ") ||
                part.IndexOfAny(Path.GetInvalidFileNameChars()) >= 0)
                throw new InvalidDataException("压缩包内的文件名无效。");
        return relative.Replace('/', '\\');
    }

    internal static void Extract(string input, IProgress<int> progress, CancellationToken cancellation)
    {
        string root = Destination(input);
        using (Stream stream = Assembly.GetExecutingAssembly().GetManifestResourceStream("portable.zip"))
        {
            using (SHA256 hash = SHA256.Create())
            {
                string actual = BitConverter.ToString(hash.ComputeHash(stream)).Replace("-", "");
                if (!String.Equals(actual, Bundle.Sha256, StringComparison.OrdinalIgnoreCase))
                    throw new InvalidDataException("内置压缩包校验失败，请重新下载。");
            }
            stream.Position = 0;
            using (var zip = new ZipArchive(stream, ZipArchiveMode.Read, false, Encoding.UTF8))
            {
                long bytes = zip.Entries.Sum(entry => entry.Length);
                var drive = new DriveInfo(Path.GetPathRoot(root));
                if (drive.AvailableFreeSpace < bytes)
                    throw new IOException("目标磁盘可用空间不足。");
                // Stage inside the chosen folder. Do not touch an existing installation.
                string stage = Path.Combine(root, ".unpack-" + Guid.NewGuid().ToString("N").Substring(0, 12));
                foreach (var entry in zip.Entries)
                {
                    string dest = Path.Combine(stage, RelativeName(entry.FullName));
                    if (dest.Length >= 260 || Path.GetDirectoryName(dest).Length >= 248)
                        throw new PathTooLongException("目标路径过长，请选择较短的文件夹路径。");
                }
                cancellation.ThrowIfCancellationRequested();
                Directory.CreateDirectory(root);
                Directory.CreateDirectory(stage);
                try
                {
                    long written = 0;
                    int last = -1;
                    foreach (var entry in zip.Entries)
                    {
                        cancellation.ThrowIfCancellationRequested();
                        string dest = Path.Combine(stage, RelativeName(entry.FullName));
                        Directory.CreateDirectory(Path.GetDirectoryName(dest));
                        using (var source = entry.Open())
                        using (var output = new FileStream(dest, FileMode.CreateNew, FileAccess.Write))
                        {
                            source.CopyTo(output);
                            if (output.Length != entry.Length) throw new InvalidDataException("文件解压不完整。");
                        }
                        written += entry.Length;
                        int percent = (int)(written * 99 / bytes);
                        if (percent != last && progress != null) progress.Report(percent);
                        last = percent;
                    }
                    cancellation.ThrowIfCancellationRequested();
                    if (!File.Exists(Path.Combine(stage, Portable.MainExe)) ||
                        !File.Exists(Path.Combine(stage, "刻度.exe")))
                        throw new InvalidDataException("便携包缺少启动文件。");
                    if (Directory.EnumerateFileSystemEntries(root).Any(item => item != stage))
                        throw new IOException("解压期间目标文件夹发生变化，请选择新的空目录。");
                    // Move the launcher last. Neither File.Move nor Directory.Move overwrites a target.
                    foreach (var dir in Directory.GetDirectories(stage))
                        Directory.Move(dir, Path.Combine(root, Path.GetFileName(dir)));
                    File.Move(Path.Combine(stage, "README.md"), Path.Combine(root, "README.md"));
                    File.Move(Path.Combine(stage, "刻度.exe"), Path.Combine(root, "刻度.exe"));
                    if (progress != null) progress.Report(100);
                }
                finally
                {
                    var pending = new DirectoryInfo(stage);
                    if (pending.Exists && pending.Parent.FullName == root &&
                        (pending.Attributes & FileAttributes.ReparsePoint) == 0)
                        pending.Delete(true);
                }
            }
        }
    }
}
