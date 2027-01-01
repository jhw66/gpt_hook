using System.Diagnostics;
using System.Globalization;

// Only local process identity and byte counts leave the event callback.
// Never serialize paths, remote addresses, command lines, or payloads.
internal sealed class ProcessLedger(int ownerSession)
{
    internal record Identity(int pid, long started, string name, string app, bool codex);
    private record Cached(Identity Id, long Expires);
    private readonly Dictionary<int, Cached> cache = new();
    private readonly Dictionary<(DateOnly day, Identity id), (long down, long up)> pending = new();
    private long sequence;

    internal static Identity Group(int pid, long started, string name, string path, bool current)
    {
        bool bundled = path.Contains(@"\OpenAI.Codex_", StringComparison.OrdinalIgnoreCase);
        bool codex = current && (name.Equals("codex", StringComparison.OrdinalIgnoreCase) ||
            bundled && (name.Equals("ChatGPT", StringComparison.OrdinalIgnoreCase) ||
                         name.StartsWith("codex-", StringComparison.OrdinalIgnoreCase)));
        var app = name.ToLowerInvariant() switch
        {
            "chrome" => "Google Chrome",
            "msedge" => "Microsoft Edge",
            "firefox" => "Firefox",
            "code" => "Visual Studio Code",
            "msedgewebview2" => "Edge WebView2",
            "svchost" => "Windows 服务",
            "codexusagemonitor" or "codexnetworkcollector" => "用量监视器",
            _ => name
        };
        if (codex || bundled) app = "Codex";
        else
        {
            const string marker = @"\WindowsApps\";
            int pos = path.IndexOf(marker, StringComparison.OrdinalIgnoreCase);
            if (pos >= 0)
            {
                string folder = path[(pos+marker.Length)..].Split('\\')[0];
                int version = folder.IndexOf('_');
                if (version > 0) app = folder[..version];
            }
        }
        return new(pid, started, name, app, codex);
    }

    private Identity Resolve(int pid)
    {
        long now = Environment.TickCount64;
        if (cache.TryGetValue(pid, out var item) && now < item.Expires) return item.Id;
        string name = "未识别进程", path = "";
        long start = 0;
        bool current = false;
        try
        {
            using var process = Process.GetProcessById(pid);
            current = process.SessionId == ownerSession;
            if (current || process.SessionId == 0)
            {
                name = process.ProcessName;
                start = new DateTimeOffset(process.StartTime).ToUnixTimeMilliseconds();
                if (item != null && item.Id.started == start && start != 0)
                {
                    cache[pid] = item with { Expires = now+1000 };
                    return item.Id;
                }
                path = process.MainModule?.FileName ?? "";
            }
            else name = "其他登录会话";
        }
        catch (Exception ex) when (ex is ArgumentException or System.ComponentModel.Win32Exception
                                   or InvalidOperationException or NotSupportedException) { }
        var identity = Group(pid, start, name, path, current);
        cache[pid] = new(identity, now+1000);
        return identity;
    }

    public bool Count(int pid, int size, bool upload, DateTime at)
    {
        var id = Resolve(pid);
        Add(id, size, upload, at);
        return id.codex;
    }

    internal void Add(Identity id, int bytes, bool upload, DateTime at)
    {
        if (bytes <= 0) return;
        var key = (DateOnly.FromDateTime(at.ToLocalTime()), id);
        lock (pending)
        {
            pending.TryGetValue(key, out var amount);
            pending[key] = upload ? (amount.down, amount.up + bytes) : (amount.down + bytes, amount.up);
        }
    }

    public void Flush(Action<object> write)
    {
        lock (pending)
        {
            if (pending.Count == 0) return;
            var rows = pending.Select(e => new {
                day=e.Key.day.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture),
                e.Key.id.pid, e.Key.id.started, e.Key.id.name, e.Key.id.app,
                e.Value.down, e.Value.up
            }).ToArray();
            pending.Clear();
            write(new { type="process", seq=++sequence, rows });
        }
    }
}
