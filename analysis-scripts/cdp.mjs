const list = await (await fetch('http://127.0.0.1:9333/json')).json();
const ws = new WebSocket(list.find(t => t.type === 'page').webSocketDebuggerUrl);
await new Promise(r => ws.onopen = r);
let id = 0; const pend = {};
ws.onmessage = m => { const d = JSON.parse(m.data); if (pend[d.id]) { pend[d.id](d.result); delete pend[d.id]; } };
const cmd = (method, params = {}) => new Promise(r => { pend[++id] = r; ws.send(JSON.stringify({ id, method, params })); });
const ev = async e => (await cmd('Runtime.evaluate', { expression: e, returnByValue: true })).result.value;
const key = async k => { for (const type of ['keyDown', 'keyUp']) await cmd('Input.dispatchKeyEvent', { type, key: k, text: type === 'keyDown' ? k : undefined }); };
const sleep = ms => new Promise(r => setTimeout(r, ms));
const st = () => ev(`JSON.stringify({rep, sc, state, t: ((simT - tTake)/1000).toFixed(2), paused, simT: Math.round(simT)})`);
await cmd('Page.navigate', { url: 'file://' + process.argv[2] + '/bird-sim.html?wmin=0.5&wmax=0.5&rest=0.3' });
await sleep(800);
for (let i = 0; i < 6; i++) { console.log('run  ', await st()); await sleep(500); }
await key('p'); console.log('pause', await st()); await sleep(1500); console.log('+1.5s', await st());
await key('p'); await sleep(600); console.log('resumed+0.6', await st());
await key('r'); console.log('reset', await st()); await sleep(300); console.log('reset+0.3', await st());
await key('p'); await key('r'); console.log('paused+reset', await st()); await sleep(500); console.log('+0.5', await st());
ws.close();
