const list = await (await fetch('http://127.0.0.1:9333/json')).json();
const ws = new WebSocket(list.find(t => t.type === 'page').webSocketDebuggerUrl);
await new Promise(r => ws.onopen = r);
let id = 0; const pend = {};
ws.onmessage = m => { const d = JSON.parse(m.data); if (pend[d.id]) { pend[d.id](d.result); delete pend[d.id]; } };
const cmd = (method, params = {}) => new Promise(r => { pend[++id] = r; ws.send(JSON.stringify({ id, method, params })); });
const ev = async e => (await cmd('Runtime.evaluate', { expression: e, returnByValue: true })).result.value;
const key = async k => { for (const type of ['keyDown', 'keyUp']) await cmd('Input.dispatchKeyEvent', { type, key: k, text: type === 'keyDown' ? k : undefined }); };
const sleep = ms => new Promise(r => setTimeout(r, ms));
await cmd('Page.navigate', { url: new URL('../bird-sim2.html?test=dart&wmin=0.2&wmax=0.3&rest=0.2&speed=4', import.meta.url).href });
await sleep(1000);
const shot = async f => { const r = await cmd('Page.captureScreenshot'); (await import('fs')).writeFileSync(f, Buffer.from(r.data, 'base64')); };
console.log(await ev(`JSON.stringify({seq: C.seq, block: C.block, ab: C.ab, rep, state, waiting})`));
await shot('blk_prompt.png');
// paths: rep r vs the paired block
console.log(await ev(`JSON.stringify([0,1,4,5,6,9,10,15,20,25].map(r => [r, setOf(r), pathRep(r)]))`));
console.log(await ev(`(() => { const a = buildPath(4, pathRep(2), 100, 100), b = buildPath(4, pathRep(7), 100, 100), c = buildPath(4, pathRep(12), 100, 100); return JSON.stringify([a.X.length === b.X.length && a.X.every((v,i)=>v===b.X[i]), a.X.length === c.X.length && a.X.every((v,i)=>v===c.X[i])]); })()`));
const seen = [];
for (let i = 0; i < 400 && seen.length < 12; i++) {
  const s = JSON.parse(await ev(`JSON.stringify({rep, state, waiting, sc})`));
  if (s.waiting && !seen.includes('w' + s.rep)) { seen.push('w' + s.rep); await key(' '); }
  else if (s.state === 'fly' && !seen.includes(s.rep)) seen.push(s.rep);
  await sleep(100);
}
console.log('sequence', seen.join(' '));
await ev(`paused = true`); console.log(await ev(`JSON.stringify({rep, waiting, sc})`)); await shot('blk_counter.png');
ws.close();
