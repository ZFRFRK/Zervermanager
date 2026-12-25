import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import net from 'node:net';
import { spawn, spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
export const ROOT = path.resolve(__dirname, '..');
export const WEB = path.join(ROOT, 'web_config');

export const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

export function findChrome() {
  const candidates = [
    process.env.CHROME_PATH,
    'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe',
    'C:\\Program Files (x86)\\Google\\Chrome\\Application\\chrome.exe',
    process.env.LOCALAPPDATA
      ? path.join(process.env.LOCALAPPDATA, 'Google\\Chrome\\Application\\chrome.exe')
      : null,
    'C:\\Program Files\\Microsoft\\Edge\\Application\\msedge.exe',
    'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe',
    '/usr/bin/google-chrome',
    '/usr/bin/chromium',
    '/usr/bin/chromium-browser',
    '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
  ].filter(Boolean);
  return candidates.find((candidate) => fs.existsSync(candidate)) || null;
}

export const CHROME = findChrome();
export const hasChrome = Boolean(CHROME);

const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
  '.ico': 'image/x-icon',
  '.mp4': 'video/mp4',
  '.woff2': 'font/woff2',
};

export const STREAM_BODY = '\n===RESULT===\n{"success":true}\n';

export function jsonResponse(body, options = {}) {
  return { status: options.status ?? 200, json: body, headers: options.headers, delayMs: options.delayMs };
}

export function streamResponse(body = STREAM_BODY, options = {}) {
  return {
    status: options.status ?? 200,
    body,
    headers: { 'Content-Type': options.contentType ?? 'text/plain; charset=utf-8', ...(options.headers || {}) },
    delayMs: options.delayMs,
  };
}

const DEFAULT_ROUTES = {
  '/api/status': jsonResponse({
    apache2: 'active',
    nginx: 'inactive',
    bind9: 'active',
    mariadb: 'active',
    postfix: 'active',
    ufw: 'active',
    cpu: 12.5,
    ram: 34.2,
    uptime: '2d 04h',
    docker_installed: true,
  }),
  '/api/sites': jsonResponse([]),
  '/api/docker_containers': jsonResponse([]),
  '/api/manage/mail': jsonResponse({ domain: '', installed: false, users: [] }),
  '/api/manage/site_action': jsonResponse({ success: true, message: '# mock vhost\nserver_name example.com;' }),
  '/api/access': ({ port }) => jsonResponse({
    hosts: [{ ip: '192.0.2.10', iface: 'eth0', kind: 'lan', url: `http://127.0.0.1:${port}`, note: '' }],
    port,
    magic_dns: '',
  }),
  '/api/manage/docker': streamResponse(),
  '/api/uninstall/*': streamResponse(),
  '/api/manage/reload': streamResponse(),
};

function resolveRoute(routes, pathname) {
  if (Object.prototype.hasOwnProperty.call(routes, pathname)) return routes[pathname];
  for (const [key, value] of Object.entries(routes)) {
    if (key.endsWith('/*') && pathname.startsWith(key.slice(0, -1))) return value;
  }
  return undefined;
}

export function startMockServer(options = {}) {
  const requests = [];
  const routes = { ...DEFAULT_ROUTES, ...(options.routes || {}) };
  const webRoot = options.webRoot || WEB;
  let server;

  const writeResponse = async (res, spec, context) => {
    let response = typeof spec === 'function' ? await spec(context) : spec;
    response = await response;
    if (!response || typeof response !== 'object') throw new Error('Mock route must return a response object');
    if (response.delayMs) await sleep(response.delayMs);
    const status = response.status ?? 200;
    const headers = { 'Cache-Control': 'no-store', ...(response.headers || {}) };
    let payload = '';
    if (Object.prototype.hasOwnProperty.call(response, 'json')) {
      if (!headers['Content-Type']) headers['Content-Type'] = 'application/json; charset=utf-8';
      payload = JSON.stringify(response.json);
    } else if (Object.prototype.hasOwnProperty.call(response, 'body')) {
      if (!headers['Content-Type']) headers['Content-Type'] = 'text/plain; charset=utf-8';
      payload = response.body;
    }
    res.writeHead(status, headers);
    res.end(payload);
  };

  server = http.createServer((req, res) => {
    const url = new URL(req.url, 'http://127.0.0.1');
    const chunks = [];
    req.on('data', (chunk) => chunks.push(chunk));
    req.on('end', async () => {
      const rawBody = Buffer.concat(chunks).toString('utf8');
      const pathname = url.pathname;
      const request = { method: req.method, path: pathname, query: url.search, body: rawBody };
      requests.push(request);
      const context = {
        method: req.method,
        path: pathname,
        query: url.search,
        body: rawBody,
        req,
        port: server.address().port,
        server,
      };
      if (rawBody && (rawBody.startsWith('{') || rawBody.startsWith('['))) {
        try { context.json = JSON.parse(rawBody); } catch (_) { /* not JSON */ }
      }

      try {
        const route = resolveRoute(routes, pathname);
        if (route !== undefined) {
          await writeResponse(res, route, context);
          return;
        }
        if (pathname.startsWith('/api/')) {
          await writeResponse(res, jsonResponse({ ok: true }), context);
          return;
        }

        let rel = decodeURIComponent(pathname).replace(/^\/+/, '');
        if (!rel) rel = 'index.html';
        const file = path.resolve(webRoot, rel);
        if (!file.startsWith(webRoot + path.sep) && file !== path.join(webRoot, 'index.html')) {
          res.writeHead(403);
          res.end('forbidden');
          return;
        }
        if (!fs.existsSync(file) || fs.statSync(file).isDirectory()) {
          res.writeHead(404);
          res.end('not found');
          return;
        }
        res.writeHead(200, {
          'Content-Type': MIME[path.extname(file).toLowerCase()] || 'application/octet-stream',
          'Cache-Control': 'no-store',
        });
        fs.createReadStream(file).pipe(res);
      } catch (err) {
        res.writeHead(500, { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' });
        res.end(JSON.stringify({ ok: false, error: err.message }));
      }
    });
  });

  return new Promise((resolve, reject) => {
    server.once('error', reject);
    server.listen(0, '127.0.0.1', () => {
      resolve({
        server,
        port: server.address().port,
        requests,
        clearRequests: () => { requests.length = 0; },
        close: () => new Promise((done) => server.close(done)),
      });
    });
  });
}

export function getFreePort() {
  return new Promise((resolve, reject) => {
    const srv = net.createServer();
    srv.once('error', reject);
    srv.listen(0, '127.0.0.1', () => {
      const port = srv.address().port;
      srv.close(() => resolve(port));
    });
  });
}

async function decodeWsData(data) {
  if (typeof data === 'string') return data;
  if (data instanceof ArrayBuffer) return Buffer.from(data).toString('utf8');
  if (ArrayBuffer.isView(data)) return Buffer.from(data.buffer, data.byteOffset, data.byteLength).toString('utf8');
  if (data && typeof data.text === 'function') return data.text();
  return String(data);
}

export class CDP {
  constructor(wsUrl) {
    this.ws = new WebSocket(wsUrl);
    this.nextId = 1;
    this.pending = new Map();
    this.listeners = new Map();
    this.closed = false;
    this.ws.addEventListener('message', (event) => {
      this._onMessage(event).catch((err) => console.error('CDP message error:', err));
    });
  }

  open() {
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => reject(new Error('Timed out opening CDP WebSocket')), 8000);
      this.ws.addEventListener('open', () => {
        clearTimeout(timer);
        resolve();
      }, { once: true });
      this.ws.addEventListener('error', (event) => {
        clearTimeout(timer);
        reject(new Error('CDP WebSocket error: ' + (event.message || 'unknown')));
      }, { once: true });
    });
  }

  async _onMessage(event) {
    const text = await decodeWsData(event.data);
    const msg = JSON.parse(text);
    if (msg.id) {
      const pending = this.pending.get(msg.id);
      if (!pending) return;
      this.pending.delete(msg.id);
      if (msg.error) pending.reject(new Error(`${msg.error.message}${msg.error.data ? ': ' + msg.error.data : ''}`));
      else pending.resolve(msg.result);
      return;
    }
    if (msg.method) {
      const list = this.listeners.get(msg.method);
      if (list) list.slice().forEach((fn) => fn(msg.params));
    }
  }

  send(method, params = {}) {
    const id = this.nextId++;
    return new Promise((resolve, reject) => {
      if (this.closed) return reject(new Error('CDP connection closed'));
      this.pending.set(id, { resolve, reject });
      this.ws.send(JSON.stringify({ id, method, params }));
    });
  }

  on(method, fn) {
    if (!this.listeners.has(method)) this.listeners.set(method, []);
    this.listeners.get(method).push(fn);
    return () => {
      const list = this.listeners.get(method) || [];
      const idx = list.indexOf(fn);
      if (idx >= 0) list.splice(idx, 1);
    };
  }

  waitEvent(method, timeout = 8000) {
    return new Promise((resolve, reject) => {
      let timer = null;
      const off = this.on(method, (params) => {
        clearTimeout(timer);
        off();
        resolve(params);
      });
      timer = setTimeout(() => {
        off();
        reject(new Error('Timed out waiting for CDP event ' + method));
      }, timeout);
    });
  }

  close() {
    this.closed = true;
    try { this.ws.close(); } catch (_) { /* ignore */ }
  }
}

export async function launchChrome(options = {}) {
  if (!CHROME) throw new Error('Chrome/Chromium executable not found; set CHROME_PATH to run browser tests');
  const width = options.width ?? 1280;
  const height = options.height ?? 900;
  const reducedMotion = options.reducedMotion ?? true;
  const port = await getFreePort();
  const userDataDir = fs.mkdtempSync(path.join(os.tmpdir(), 'zm-chrome-'));
  const proc = spawn(CHROME, [
    '--headless=new',
    '--disable-gpu',
    '--no-sandbox',
    '--disable-dev-shm-usage',
    '--no-first-run',
    '--no-default-browser-check',
    '--disable-extensions',
    '--disable-background-networking',
    '--disable-component-update',
    '--disable-sync',
    '--metrics-recording-only',
    '--mute-audio',
    '--autoplay-policy=no-user-gesture-required',
    `--window-size=${width},${height}`,
    `--user-data-dir=${userDataDir}`,
    `--remote-debugging-port=${port}`,
    'about:blank',
  ], { stdio: 'ignore' });

  let version = null;
  const deadline = Date.now() + 15000;
  while (Date.now() < deadline) {
    try {
      const res = await fetch(`http://127.0.0.1:${port}/json/version`);
      if (res.ok) {
        version = await res.json();
        break;
      }
    } catch (_) { /* not up yet */ }
    await sleep(100);
  }
  if (!version) {
    try { proc.kill(); } catch (_) { /* ignore */ }
    throw new Error('Headless Chrome did not start on port ' + port);
  }

  let targets = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json();
  let page = targets.find((t) => t.type === 'page');
  if (!page) {
    const created = await fetch(`http://127.0.0.1:${port}/json/new?about:blank`, { method: 'PUT' });
    page = await created.json();
  }

  const cdp = new CDP(page.webSocketDebuggerUrl);
  await cdp.open();
  await cdp.send('Page.enable');
  await cdp.send('Runtime.enable');
  const setViewport = async (w, h, viewportOptions = {}) => {
    await cdp.send('Emulation.setDeviceMetricsOverride', {
      width: w,
      height: h,
      deviceScaleFactor: 1,
      mobile: Boolean(viewportOptions.mobile),
    });
  };
  await setViewport(width, height);
  if (reducedMotion !== null) {
    await cdp.send('Emulation.setEmulatedMedia', {
      features: [{ name: 'prefers-reduced-motion', value: reducedMotion ? 'reduce' : 'no-preference' }],
    });
  }

  const close = async () => {
    cdp.close();
    try {
      if (process.platform === 'win32') {
        spawnSync('taskkill', ['/PID', String(proc.pid), '/T', '/F'], { stdio: 'ignore' });
      } else {
        proc.kill('SIGKILL');
      }
    } catch (_) { /* ignore */ }
    await sleep(200);
    for (let attempt = 0; attempt < 5; attempt++) {
      try {
        fs.rmSync(userDataDir, { recursive: true, force: true });
        break;
      } catch (_) {
        await sleep(200);
      }
    }
  };

  return { proc, cdp, close, port, setViewport };
}

export const KEYS = {
  Enter: { key: 'Enter', code: 'Enter', vk: 13, text: '\r' },
  Escape: { key: 'Escape', code: 'Escape', vk: 27 },
  Tab: { key: 'Tab', code: 'Tab', vk: 9 },
  r: { key: 'r', code: 'KeyR', vk: 82, text: 'r' },
  R: { key: 'R', code: 'KeyR', vk: 82, text: 'R', shift: true },
  g: { key: 'g', code: 'KeyG', vk: 71, text: 'g' },
  d: { key: 'd', code: 'KeyD', vk: 68, text: 'd' },
  '?': { key: '?', code: 'Slash', vk: 191, text: '?', shift: true },
  '/': { key: '/', code: 'Slash', vk: 191, text: '/' },
  k: { key: 'k', code: 'KeyK', vk: 75, text: 'k' },
};

export async function evaluate(cdp, expression) {
  const result = await cdp.send('Runtime.evaluate', {
    expression,
    awaitPromise: true,
    returnByValue: true,
    userGesture: true,
  });
  if (result.exceptionDetails) {
    const desc = result.exceptionDetails.exception && result.exceptionDetails.exception.description
      ? result.exceptionDetails.exception.description
      : result.exceptionDetails.text;
    throw new Error('Evaluation failed: ' + desc + '\nExpression: ' + expression);
  }
  return result.result ? result.result.value : undefined;
}

export async function waitUntil(cdp, expression, timeout = 5000, label = expression) {
  const end = Date.now() + timeout;
  while (Date.now() < end) {
    if (await evaluate(cdp, `!!(${expression})`)) return;
    await sleep(20);
  }
  throw new Error('Timed out waiting for: ' + label);
}

export async function pressKey(cdp, name, options = {}) {
  const key = KEYS[name];
  if (!key) throw new Error('Unknown key: ' + name);
  const modifiers = (options.shift || key.shift ? 8 : 0) | (options.ctrl ? 2 : 0) | (options.alt ? 1 : 0);
  const base = {
    key: key.key,
    code: key.code,
    windowsVirtualKeyCode: key.vk,
    nativeVirtualKeyCode: key.vk,
    modifiers,
  };
  await cdp.send('Input.dispatchKeyEvent', {
    type: 'rawKeyDown',
    ...base,
    ...(key.text ? { text: key.text, unmodifiedText: key.text } : {}),
  });
  if (key.text) {
    await cdp.send('Input.dispatchKeyEvent', {
      type: 'char',
      ...base,
      text: key.text,
      unmodifiedText: key.text,
    });
  }
  await cdp.send('Input.dispatchKeyEvent', { type: 'keyUp', ...base });
  await sleep(15);
}

export async function clickStored(cdp, finderExpression) {
  await evaluate(cdp, `(() => {
    const el = (${finderExpression});
    if (!el) throw new Error('Element not found for click');
    window.__triggerEl = el;
    el.focus();
    el.click();
    return true;
  })()`);
}

export function trackPageErrors(cdp) {
  const pageErrors = [];
  cdp.on('Runtime.exceptionThrown', ({ exceptionDetails }) => {
    const desc = exceptionDetails && exceptionDetails.exception && exceptionDetails.exception.description
      ? exceptionDetails.exception.description
      : (exceptionDetails && exceptionDetails.text) || 'unknown exception';
    pageErrors.push(desc);
  });
  return pageErrors;
}
