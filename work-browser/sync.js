let folder;
let session;
const statusLine = document.getElementById("status");
document.getElementById("pair").onclick = async () => {
  try {
    const selection = await showDirectoryPicker({mode:"readwrite"});
    if (selection.name !== "work-sync") throw Error("请选择项目中的 work-sync 文件夹");
    folder = selection;
    session = crypto.randomUUID();
    statusLine.textContent = "已连接，等待聊天网页更新";
  } catch (err) { statusLine.textContent = err.message; }
};
const count = text => text ? WorkTokenizer.encode(text,{disallowedSpecial:new Set()}).length : null;
async function save(message) {
  const file = await folder.getFileHandle("web-"+message.thread+".json",{create:true});
  const source = await (await file.getFile()).text();
  const turns = new Map();
  if (source) {
    const old = JSON.parse(source);
    for (const row of old.turns) turns.set(row.id,row);
  }
  for (const row of message.rows) {
    const prior = turns.get(row.id);
    turns.set(row.id,{id:row.id,start:row.start ?? prior?.start ?? null,
      end:row.end ?? prior?.end ?? null,input:count(row.q),output:count(row.a)});
  }
  const stream = await file.createWritable();
  await stream.write(JSON.stringify({source:"browser",thread:message.thread,turns:[...turns.values()]}));
  await stream.close();
  statusLine.textContent = "已同步 "+turns.size+" 条提问 · "+new Date().toLocaleTimeString();
}
let queue = Promise.resolve();
chrome.runtime.onMessage.addListener((msg,sender,reply) => {
  if (!folder || !sender.url?.startsWith("https://chatgpt.com/")) return;
  if (msg.kind==="ready") { reply(session); return; }
  if (msg.kind!=="snapshot" || !/^[a-f0-9-]{36}$/i.test(msg.thread)) return;
  queue=queue.then(()=>save(msg)).then(()=>reply(true)).catch(error=>{
    statusLine.textContent=error.message;
    reply(false);
  });
  return true;
});
