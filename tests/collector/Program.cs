using System.Diagnostics;
using System.Text.Json;

using var current = Process.GetCurrentProcess();
var ledger = new ProcessLedger(current.SessionId);
var d = new DateTime(2026,12,1,23,59,59,DateTimeKind.Local);
var child = ProcessLedger.Group(100,111,"ChatGPT",@"C:\WindowsApps\OpenAI.Codex_1.0\ChatGPT.exe",true);
if (!child.codex || child.app!="Codex") throw new Exception("Codex helper attribution");
var browser = ProcessLedger.Group(33,555,"chrome","",true);
if (browser.codex || browser.app!="Google Chrome") throw new Exception("App attribution");
var rows = new List<JsonElement>();
void Write(object data) => rows.Add(JsonSerializer.SerializeToElement(data));
ledger.Add(browser,3,true,d);
ledger.Add(browser,20,false,d);
ledger.Add(browser,26,false,d);
ledger.Add(browser,14,false,d.AddSeconds(2));
ledger.Add(child,9,false,d);
ledger.Flush(Write);
ledger.Flush(Write);
if (rows.Count!=1) throw new Exception("duplicate write");
var batch = rows[0].GetProperty("rows");
if (batch.GetArrayLength()!=3 || batch[0].GetProperty("down").GetInt32()!=46 ||
    batch[0].GetProperty("up").GetInt32()!=3 || batch[1].GetProperty("day").GetString()!="2026-12-02")
    throw new Exception("local day or direction");
ledger.Count(current.Id,100,false,DateTime.Now);
ledger.Flush(Write);
var actual = rows[1].GetProperty("rows")[0];
if (actual.GetProperty("pid").GetInt32()!=current.Id ||
    actual.GetProperty("name").GetString()!=current.ProcessName || actual.TryGetProperty("path",out _))
    throw new Exception("local process identity");
Console.WriteLine("PASS: real process lookup, app grouping, daily rollover, byte directions, flush");
