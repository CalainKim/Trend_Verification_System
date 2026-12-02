// 설치된 크롬을 헤드리스로 띄워 opening.html 을 프레임마다 seek(t) 하고 찍는다.
// node render.mjs stills 0,2.5,5 <출력폴더>        특정 시점만
// node render.mjs frames <fps> <출력폴더> [끝초]     전체 프레임 (f00000.jpg ...)
import { spawn } from 'node:child_process';
import { mkdirSync, writeFileSync, mkdtempSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';

const [mode, arg, out, endArg] = process.argv.slice(2);
mkdirSync(out, { recursive: true });
const PORT = 9300 + Math.floor(Math.random() * 500);
const chrome = spawn('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', [
  '--headless=new', `--remote-debugging-port=${PORT}`, `--user-data-dir=${mkdtempSync(join(tmpdir(), 'op-'))}`,
  '--window-size=1920,1080', '--hide-scrollbars', '--force-device-scale-factor=1',
  '--allow-file-access-from-files', '--disable-background-timer-throttling', '--no-first-run', '--no-default-browser-check',
], { stdio: 'ignore' });

const sleep = ms => new Promise(r => setTimeout(r, ms));
let target;
for (let i = 0; i < 60 && !target; i++) {
  await sleep(250);
  try { target = (await (await fetch(`http://127.0.0.1:${PORT}/json/list`)).json()).find(t => t.type === 'page'); } catch {}
}
const ws = new WebSocket(target.webSocketDebuggerUrl);
await new Promise(r => ws.addEventListener('open', r, { once: true }));
let id = 0; const wait = new Map();
ws.addEventListener('message', e => { const m = JSON.parse(e.data); if (m.id && wait.has(m.id)) { wait.get(m.id)(m); wait.delete(m.id); } });
const send = (method, params = {}) => new Promise(r => { const i = ++id; wait.set(i, r); ws.send(JSON.stringify({ id: i, method, params })); });
const ev = async expr => { const r = await send('Runtime.evaluate', { expression: expr, awaitPromise: true, returnByValue: true }); if (r.result?.exceptionDetails) throw new Error(JSON.stringify(r.result.exceptionDetails)); return r.result?.result?.value; };

await send('Emulation.setDeviceMetricsOverride', { width: 1920, height: 1080, deviceScaleFactor: 1, mobile: false });
await send('Page.enable');
await send('Page.navigate', { url: 'file://' + resolve(process.env.PAGE || 'opening.html') });
await sleep(1500);
await ev('window.READY');

async function shot(t, file) {
  await ev(`(window.seek(${t}), new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r))))`);
  const r = await send('Page.captureScreenshot', { format: 'jpeg', quality: 93, clip: { x: 0, y: 0, width: 1920, height: 1080, scale: 1 } });
  writeFileSync(file, Buffer.from(r.result.data, 'base64'));
}

const t0 = Date.now();
if (mode === 'stills') {
  for (const t of arg.split(',').map(Number)) await shot(t, join(out, `t${t.toFixed(2)}.jpg`));
} else {
  const fps = Number(arg), end = Number(endArg || 14.5), n = Math.round(end * fps);
  for (let i = 0; i < n; i++) {
    await shot(i / fps, join(out, `f${String(i).padStart(5, '0')}.jpg`));
    if (i % 60 === 0) console.log(`${i}/${n} ${((Date.now() - t0) / 1000).toFixed(0)}s`);
  }
}
console.log('done', ((Date.now() - t0) / 1000).toFixed(1), 's');
ws.close(); chrome.kill();
process.exit(0);
