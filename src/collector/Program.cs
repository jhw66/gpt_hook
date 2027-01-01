using System.Diagnostics;
using System.Text;
using System.Text.Json;
using Microsoft.Diagnostics.Tracing;
using Microsoft.Diagnostics.Tracing.Parsers;
using Microsoft.Diagnostics.Tracing.Session;

if (args.Length != 4) return;
string output = Path.GetFullPath(args[0]);
string stopFile = Path.GetFullPath(args[1]);
int ownerId = int.Parse(args[2]);
string sessionId = args[3];
using var writer = new StreamWriter(output, false, new UTF8Encoding(false)) { AutoFlush = true };
void Write(object data) { lock (writer) writer.WriteLine(JsonSerializer.Serialize(data)); }
TraceEventSession? session = null;
long sent = 0, received = 0;
long trafficSequence = 0;
using var ownerIdentity = Process.GetProcessById(ownerId);
int ownerSession = ownerIdentity.SessionId;
var ledger = new ProcessLedger(ownerSession);
void Count(int id, int size, bool upload, DateTime timestamp)
{
    if (size <= 0 || !ledger.Count(id, size, upload, timestamp)) return;
    Write(new { type="traffic", seq=Interlocked.Increment(ref trafficSequence), time=new DateTimeOffset(timestamp.ToUniversalTime()).ToUnixTimeMilliseconds()/1000.0, pid=id, sent=upload ? size : 0, received=upload ? 0 : size });
    if (upload) Interlocked.Add(ref sent, size);
    else Interlocked.Add(ref received, size);
}
try
{
    using var owner = Process.GetProcessById(ownerId);
    session = new TraceEventSession("CodexUsageMonitor-" + sessionId);
    session.StopOnDispose = true;
    session.EnableKernelProvider(KernelTraceEventParser.Keywords.NetworkTCPIP);
    var kernel = session.Source.Kernel;
    kernel.TcpIpSend += e => Count(e.ProcessID, e.size, true, e.TimeStamp);
    kernel.TcpIpRecv += e => Count(e.ProcessID, e.size, false, e.TimeStamp);
    kernel.TcpIpSendIPV6 += e => Count(e.ProcessID, e.size, true, e.TimeStamp);
    kernel.TcpIpRecvIPV6 += e => Count(e.ProcessID, e.size, false, e.TimeStamp);
    kernel.UdpIpSend += e => Count(e.ProcessID, e.size, true, e.TimeStamp);
    kernel.UdpIpRecv += e => Count(e.ProcessID, e.size, false, e.TimeStamp);
    kernel.UdpIpSendIPV6 += e => Count(e.ProcessID, e.size, true, e.TimeStamp);
    kernel.UdpIpRecvIPV6 += e => Count(e.ProcessID, e.size, false, e.TimeStamp);
    Write(new { type="started", version=3, session=sessionId, pid=Environment.ProcessId, scope="codex-events-and-process-totals" });
    var trace = Task.Run(() => session.Source.Process());
    double previous = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds()/1000.0;
    int sequence = 0;
    while (!owner.HasExited && !File.Exists(stopFile) && !trace.IsCompleted)
    {
        await Task.Delay(1000);
        double now = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds()/1000.0;
        Write(new { type="sample", seq=sequence++, start=previous, end=now,
                    sent=Interlocked.Exchange(ref sent,0), received=Interlocked.Exchange(ref received,0),
                    lost=session.EventsLost });
        previous=now;
        if (sequence % 5 == 0) ledger.Flush(Write);
    }
    session.Dispose();
    await trace;
    ledger.Flush(Write);
    Write(new { type="stopped", time=DateTimeOffset.UtcNow.ToUnixTimeMilliseconds()/1000.0 });
}
catch (Exception exception)
{
    Write(new { type="error", message=exception.Message, accessDenied=exception is UnauthorizedAccessException || (exception.HResult & 0xFFFF)==5 });
}
finally { session?.Dispose(); ledger.Flush(Write); }
