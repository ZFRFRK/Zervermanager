import { test } from 'node:test';
import assert from 'node:assert/strict';
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import net from 'node:net';
import { spawn, spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(__dirname, '..');
const WEB = path.join(ROOT, 'web_config');

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

function findChrome() {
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

const CHROME = findChrome();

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

function startMockServer() {
  const requests = [];
  const sendJson = (res, body) => {
    res.writeHead(200, { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' });
    res.end(JSON.stringify(body));
  };
  const sendStream = (res) => {
    res.writeHead(200, { 'Content-Type': 'text/plain; charset=utf-8', 'Cache-Control': 'no-store' });
    res.end('\n===RESULT===\n{"success":true}\n');
  };

  const server = http.createServer((req, res) => {
    const url = new URL(req.url, 'http://127.0.0.1');
    const chunks = [];
    req.on('data', (chunk) => chunks.push(chunk));
    req.on('end', () => {
      const rawBody = Buffer.concat(chunks).toString('utf8');
      const pathname = url.pathname;
      requests.push({ method: req.method, path: pathname, query: url.search, body: rawBody });

      if (pathname.startsWith('/api/')) {
        if (pathname === '/api/status') {
          return sendJson(res, {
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
          });
        }
        if (pathname === '/api/sites') return sendJson(res, []);
        if (pathname === '/api/docker_containers') return sendJson(res, []);
        if (pathname === '/api/manage/mail') {
          return sendJson(res, { domain: '', installed: false, users: [] });
        }
        if (pathname === '/api/manage/site_action') {
          return sendJson(res, { success: true, message: '# mock vhost\nserver_name example.com;' });
        }
        if (pathname === '/api/access') {
          return sendJson(res, {
            hosts: [{ ip: '192.0.2.10', iface: 'eth0', kind: 'lan', url: `http://127.0.0.1:${server.address().port}`, note: '' }],
            port: server.address().port,
            magic_dns: '',
          });
        }
        if (pathname === '/api/manage/docker' || pathname.startsWith('/api/uninstall/') || pathname === '/api/manage/reload') {
          return sendStream(res);
        }
        return sendJson(res, { ok: true });
      }

      let rel = decodeURIComponent(pathname).replace(/^\/+/, '');
      if (!rel) rel = 'index.html';
      const file = path.resolve(WEB, rel);
      if (!file.startsWith(WEB + path.sep) && file !== path.join(WEB, 'index.html')) {
        res.writeHead(403);
        return res.end('forbidden');
      }
      if (!fs.existsSync(file) || fs.statSync(file).isDirectory()) {
        res.writeHead(404);
        return res.end('not found');
      }
      res.writeHead(200, {
        'Content-Type': MIME[path.extname(file).toLowerCase()] || 'application/octet-stream',
        'Cache-Control': 'no-store',
      });
      fs.createReadStream(file).pipe(res);
    });
  });

  return new Promise((resolve, reject) => {
    server.once('error', reject);
    server.listen(0, '127.0.0.1', () => {
      resolve({
        server,
        port: server.address().port,
        requests,
        close: () => new Promise((done) => server.close(done)),
      });
    });
  });
}

function getFreePort() {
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

class CDP {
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

async function launchChrome() {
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
    '--window-size=1280,900',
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
  await cdp.send('Emulation.setDeviceMetricsOverride', {
    width: 1280,
    height: 900,
    deviceScaleFactor: 1,
    mobile: false,
  });
  await cdp.send('Emulation.setEmulatedMedia', {
    features: [{ name: 'prefers-reduced-motion', value: 'reduce' }],
  });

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

  return { proc, cdp, close, port };
}

const KEYS = {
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

test('frontend safety behaviors (headless Chrome)', { timeout: 90000 }, async (t) => {
  if (!CHROME) {
    t.skip('Chrome/Chromium executable not found; set CHROME_PATH to run browser tests');
    return;
  }

  const mock = await startMockServer();
  const chrome = await launchChrome();
  const { cdp } = chrome;
  const { requests } = mock;
  const pageUrl = `http://127.0.0.1:${mock.port}/index.html`;
  const pageErrors = [];
  cdp.on('Runtime.exceptionThrown', ({ exceptionDetails }) => {
    const desc = exceptionDetails && exceptionDetails.exception && exceptionDetails.exception.description
      ? exceptionDetails.exception.description
      : (exceptionDetails && exceptionDetails.text) || 'unknown exception';
    pageErrors.push(desc);
  });

  const evaluate = async (expression) => {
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
  };

  const waitUntil = async (expression, timeout = 5000, label = expression) => {
    const end = Date.now() + timeout;
    while (Date.now() < end) {
      if (await evaluate(`!!(${expression})`)) return;
      await sleep(20);
    }
    throw new Error('Timed out waiting for: ' + label);
  };

  const resetPage = async () => {
    const loaded = cdp.waitEvent('Page.loadEventFired', 10000);
    await cdp.send('Page.navigate', { url: pageUrl });
    await loaded;
    await waitUntil(
      "document.readyState === 'complete' && typeof window.uninstallService === 'function' && typeof window.zmOpenModal === 'function'",
      8000,
      'page scripts ready',
    );
    await evaluate(`
      document.querySelectorAll('#zx-splash, #startup-splash').forEach(el => el.remove());
      true;
    `);
    await sleep(60);
    requests.length = 0;
  };

  const pressKey = async (name, { shift = false, ctrl = false, alt = false } = {}) => {
    const key = KEYS[name];
    if (!key) throw new Error('Unknown key: ' + name);
    const modifiers = (shift || key.shift ? 8 : 0) | (ctrl ? 2 : 0) | (alt ? 1 : 0);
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
  };

  const posts = (pathname) => requests.filter((r) => r.method === 'POST' && r.path === pathname);

  const clickStored = async (finderExpression) => {
    await evaluate(`(() => {
      const el = (${finderExpression});
      if (!el) throw new Error('Element not found for click');
      window.__triggerEl = el;
      el.focus();
      el.click();
      return true;
    })()`);
  };

  const dialogOpen = () => waitUntil(
    "document.getElementById('dialog-overlay').classList.contains('open') && document.getElementById('dialog-box').getAttribute('aria-modal') === 'true'",
    3000,
    'confirm dialog open',
  );
  const dialogClosed = () => waitUntil(
    "!document.getElementById('dialog-overlay').classList.contains('open')",
    3000,
    'confirm dialog closed',
  );
  const discardCheckbox = async () => {
    const checked = await evaluate("document.getElementById('dialog-extra-check').checked");
    if (checked) await evaluate("document.getElementById('dialog-extra-check').click()");
  };

  await t.test('uninstall actions confirm, explain consequences, cancel safely, and submit an empty form', async () => {
    await resetPage();
    await evaluate("switchPage('services'); true");
    await waitUntil("document.getElementById('page-services').classList.contains('active')", 3000, 'services page active');

    const cases = [
      {
        label: 'Uninstall mail server',
        tab: 'mail',
        endpoint: '/api/uninstall/mail',
        words: ['postfix', 'dovecot', 'roundcube', 'kept', 'undone'],
      },
      {
        label: 'Uninstall FTP server',
        tab: 'ftp',
        endpoint: '/api/uninstall/ftp',
        words: ['vsftpd', '/etc/vsftpd.conf', 'configuration', 'undone'],
      },
      {
        label: 'Uninstall phpMyAdmin',
        tab: 'pma',
        endpoint: '/api/uninstall/pma',
        words: ['phpmyadmin', 'databases', 'undone'],
      },
      {
        label: 'Uninstall Samba server',
        tab: 'samba',
        endpoint: '/api/uninstall/samba',
        words: ['smbd', 'samba', 'configuration', 'undone'],
      },
    ];

    for (const item of cases) {
      requests.length = 0;
      await evaluate(`switchTab('services', ${JSON.stringify(item.tab)}); true`);
      await waitUntil(`document.getElementById('tab-services-${item.tab}').classList.contains('active')`, 3000, `${item.label} tab active`);
      await clickStored(`[...document.querySelectorAll('#page-services button')].find(b => b.textContent.trim() === ${JSON.stringify(item.label)})`);
      await dialogOpen();
      await waitUntil("document.activeElement === document.getElementById('dialog-cancel-btn')", 3000, 'cancel focused first');
      await discardCheckbox();

      const info = await evaluate(`({
        title: document.getElementById('dialog-title').textContent,
        msg: document.getElementById('dialog-msg').textContent,
        okLabel: document.getElementById('dialog-ok-btn').textContent,
        role: document.getElementById('dialog-box').getAttribute('role'),
        modal: document.getElementById('dialog-box').getAttribute('aria-modal'),
        labelledby: document.getElementById('dialog-box').getAttribute('aria-labelledby'),
        describedby: document.getElementById('dialog-box').getAttribute('aria-describedby'),
        cancelVisible: getComputedStyle(document.getElementById('dialog-cancel-btn')).display !== 'none',
      })`);
      assert.match(info.title, /Uninstall/i, `${item.label}: title`);
      assert.equal(info.role, 'alertdialog');
      assert.equal(info.modal, 'true');
      assert.equal(info.labelledby, 'dialog-title');
      assert.equal(info.describedby, 'dialog-msg');
      assert.equal(info.cancelVisible, true);
      assert.match(info.okLabel, /Uninstall/i);
      for (const word of item.words) {
        assert.ok(info.msg.toLowerCase().includes(word), `${item.label}: message should mention "${word}", got: ${info.msg}`);
      }
      assert.equal(posts(item.endpoint).length, 0, `${item.label}: must not submit before confirmation`);

      await evaluate("document.getElementById('dialog-cancel-btn').click(); true");
      await dialogClosed();
      assert.equal(posts(item.endpoint).length, 0, `${item.label}: Cancel must not submit`);
      assert.equal(await evaluate('document.activeElement === window.__triggerEl'), true, `${item.label}: focus returns to trigger after Cancel`);

      await evaluate("document.getElementById('dialog-overlay').classList.remove('open'); true");
      requests.length = 0;
      await clickStored(`[...document.querySelectorAll('#page-services button')].find(b => b.textContent.trim() === ${JSON.stringify(item.label)})`);
      await dialogOpen();
      await waitUntil("document.activeElement === document.getElementById('dialog-cancel-btn')", 3000, 'cancel focused on second open');
      await discardCheckbox();
      await evaluate("document.getElementById('dialog-ok-btn').click(); true");
      const deadline = Date.now() + 4000;
      while (Date.now() < deadline && posts(item.endpoint).length === 0) await sleep(25);
      const sent = posts(item.endpoint);
      assert.equal(sent.length, 1, `${item.label}: OK must submit exactly once`);
      assert.deepEqual(JSON.parse(sent[0].body), {}, `${item.label}: uninstall must send an empty form payload`);
      await waitUntil("!document.getElementById('dialog-overlay').classList.contains('open')", 3000, `${item.label}: dialog closes after OK`);
    }
  });

  await t.test('Docker prune requires confirmation and sends the prune action', async () => {
    await resetPage();
    await evaluate("switchPage('docker'); true");
    await waitUntil("document.getElementById('page-docker').classList.contains('active')", 3000, 'docker page active');
    await evaluate('loadDocker()');
    await waitUntil("getComputedStyle(document.getElementById('docker-main-content')).display !== 'none'", 4000, 'docker content visible');

    const pruneButton = `[...document.querySelectorAll('#page-docker button')].find(b => b.textContent.trim() === 'System prune')`;
    await clickStored(pruneButton);
    await dialogOpen();
    await waitUntil("document.activeElement === document.getElementById('dialog-cancel-btn')", 3000, 'cancel focused');

    const info = await evaluate(`({
      title: document.getElementById('dialog-title').textContent,
      msg: document.getElementById('dialog-msg').textContent,
    })`);
    assert.match(info.title, /Prune Docker/i);
    const lower = info.msg.toLowerCase();
    for (const word of ['stopped containers', 'dangling images', 'build cache', 'running containers', 'named volumes', 'undone']) {
      assert.ok(lower.includes(word), `prune message should mention "${word}", got: ${info.msg}`);
    }
    assert.equal(posts('/api/manage/docker').length, 0, 'prune must not submit before confirmation');

    await evaluate("document.getElementById('dialog-cancel-btn').click(); true");
    await dialogClosed();
    assert.equal(posts('/api/manage/docker').length, 0, 'Cancel must not run docker prune');

    await evaluate("document.getElementById('dialog-overlay').classList.remove('open'); true");
    requests.length = 0;
    await clickStored(pruneButton);
    await dialogOpen();
    await waitUntil("document.activeElement === document.getElementById('dialog-cancel-btn')", 3000, 'cancel focused second open');
    await discardCheckbox();
    await evaluate("document.getElementById('dialog-ok-btn').click(); true");
    const deadline = Date.now() + 4000;
    while (Date.now() < deadline && posts('/api/manage/docker').length === 0) await sleep(25);
    const sent = posts('/api/manage/docker');
    assert.equal(sent.length, 1, 'OK must submit prune exactly once');
    assert.deepEqual(JSON.parse(sent[0].body), { action: 'prune' });
  });

  await t.test('dialog Enter respects the focused button, Escape cancels, and Tab is trapped', async () => {
    await resetPage();
    await evaluate("switchPage('services'); true");
    await waitUntil("document.getElementById('page-services').classList.contains('active')", 3000, 'services page active');
    const mailButton = `[...document.querySelectorAll('#page-services button')].find(b => b.textContent.trim() === 'Uninstall mail server')`;

    // Enter while Cancel is focused must cancel, not confirm.
    requests.length = 0;
    await clickStored(mailButton);
    await dialogOpen();
    await waitUntil("document.activeElement === document.getElementById('dialog-cancel-btn')", 3000, 'cancel focused');
    await pressKey('Enter');
    await dialogClosed();
    assert.equal(posts('/api/uninstall/mail').length, 0, 'Enter on Cancel must not submit');
    assert.equal(await evaluate('document.activeElement === window.__triggerEl'), true, 'focus restored after Enter on Cancel');

    await evaluate("document.getElementById('dialog-overlay').classList.remove('open'); true");
    requests.length = 0;
    await clickStored(mailButton);
    await dialogOpen();
    await waitUntil("document.activeElement === document.getElementById('dialog-cancel-btn')", 3000, 'cancel focused');
    await pressKey('Tab');
    assert.equal(await evaluate("document.activeElement === document.getElementById('dialog-ok-btn')"), true, 'Tab from Cancel moves to OK');
    await pressKey('Tab');
    assert.equal(await evaluate("document.activeElement === document.getElementById('dialog-cancel-btn')"), true, 'Tab from OK wraps to Cancel');
    await pressKey('Tab', { shift: true });
    assert.equal(await evaluate("document.activeElement === document.getElementById('dialog-ok-btn')"), true, 'Shift+Tab from Cancel wraps to OK');
    await pressKey('Tab', { shift: true });
    assert.equal(await evaluate("document.activeElement === document.getElementById('dialog-cancel-btn')"), true, 'Shift+Tab from OK moves back to Cancel');

    await pressKey('Escape');
    await dialogClosed();
    assert.equal(posts('/api/uninstall/mail').length, 0, 'Escape must cancel');
    assert.equal(await evaluate('document.activeElement === window.__triggerEl'), true, 'focus restored after Escape');

    await evaluate("document.getElementById('dialog-overlay').classList.remove('open'); true");
    requests.length = 0;
    await clickStored(mailButton);
    await dialogOpen();
    await waitUntil("document.activeElement === document.getElementById('dialog-cancel-btn')", 3000, 'cancel focused');
    await pressKey('Tab');
    assert.equal(await evaluate("document.activeElement === document.getElementById('dialog-ok-btn')"), true);
    await pressKey('Enter');
    const deadline = Date.now() + 4000;
    while (Date.now() < deadline && posts('/api/uninstall/mail').length === 0) await sleep(25);
    assert.equal(posts('/api/uninstall/mail').length, 1, 'Enter on focused OK confirms');
    await dialogClosed();
  });

  await t.test('modify site dialog: semantics, Tab trap, Escape close, focus recovery', async () => {
    await resetPage();
    await clickStored("document.getElementById('tb-reload-btn')");
    await sleep(30);
    requests.length = 0;
    await evaluate("openModifyModal('apache2', 'example.com', 'lamp', '/var/www/html'); true");
    await waitUntil("document.getElementById('modify-site-modal').classList.contains('open')", 3000, 'modify modal open');
    await waitUntil("document.activeElement === document.querySelector('#modify-site-modal .modal-close')", 3000, 'modify close focused');

    const semantics = await evaluate(`(() => {
      const box = document.querySelector('#modify-site-modal .modal-box');
      const close = document.querySelector('#modify-site-modal .modal-close');
      return {
        role: box.getAttribute('role'),
        modal: box.getAttribute('aria-modal'),
        labelledby: box.getAttribute('aria-labelledby'),
        labelTarget: document.getElementById(box.getAttribute('aria-labelledby'))?.textContent || '',
        closeAria: close.getAttribute('aria-label'),
        closeType: close.getAttribute('type'),
      };
    })()`);
    assert.equal(semantics.role, 'dialog');
    assert.equal(semantics.modal, 'true');
    assert.equal(semantics.labelledby, 'modify-site-title');
    assert.match(semantics.labelTarget, /example\.com/);
    assert.match(semantics.closeAria, /Close/i);
    assert.equal(semantics.closeType, 'button');

    // Focus the last visible focusable (Doc root submit button) and Tab wraps to the close button.
    await evaluate("document.querySelector('#mod-tab-docroot button[type=submit]').focus(); true");
    await pressKey('Tab');
    assert.equal(await evaluate("document.activeElement === document.querySelector('#modify-site-modal .modal-close')"), true, 'Tab wraps inside modify modal');
    await pressKey('Tab', { shift: true });
    assert.equal(await evaluate("document.activeElement === document.querySelector('#mod-tab-docroot button[type=submit]')"), true, 'Shift+Tab wraps backwards inside modify modal');

    await pressKey('Escape');
    await waitUntil("!document.getElementById('modify-site-modal').classList.contains('open')", 3000, 'modify modal closed');
    assert.equal(await evaluate("document.activeElement === document.getElementById('tb-reload-btn')"), true, 'focus returns to trigger after modify modal closes');
  });

  await t.test('keyboard shortcuts overlay: dialog semantics, focus, Escape, and ? shortcut', async () => {
    await resetPage();
    await clickStored("document.getElementById('tb-reload-btn')");
    await sleep(20);
    await pressKey('?');
    await waitUntil("document.getElementById('kbd-overlay').classList.contains('open')", 3000, 'kbd overlay open');
    await waitUntil("document.activeElement === document.querySelector('#kbd-overlay .kbd-panel')", 3000, 'kbd panel focused');

    const kbd = await evaluate(`(() => {
      const panel = document.querySelector('#kbd-overlay .kbd-panel');
      return {
        role: panel.getAttribute('role'),
        modal: panel.getAttribute('aria-modal'),
        labelledby: panel.getAttribute('aria-labelledby'),
        title: document.getElementById(panel.getAttribute('aria-labelledby'))?.textContent || '',
        reloadRow: [...document.querySelectorAll('#kbd-overlay .kbd-row')].find(r => r.textContent.includes('Reload'))?.textContent || '',
      };
    })()`);
    assert.equal(kbd.role, 'dialog');
    assert.equal(kbd.modal, 'true');
    assert.equal(kbd.labelledby, 'kbd-panel-title');
    assert.match(kbd.title, /Keyboard Shortcuts/i);
    assert.match(kbd.reloadRow, /Reload all services/i);
    assert.doesNotMatch(kbd.reloadRow, /Reload data/i);

    await pressKey('Tab');
    assert.equal(await evaluate("document.activeElement === document.querySelector('#kbd-overlay .kbd-panel')"), true, 'Tab stays inside kbd overlay');
    await pressKey('Escape');
    await waitUntil("!document.getElementById('kbd-overlay').classList.contains('open')", 3000, 'kbd overlay closed');
    assert.equal(await evaluate("document.activeElement === document.getElementById('tb-reload-btn')"), true, 'focus returns after kbd overlay closes');
  });

  await t.test('phone overlay: dialog semantics, close label, focus, Escape', async () => {
    await resetPage();
    await clickStored("document.getElementById('phone-access-btn')");
    await waitUntil("document.getElementById('phone-overlay').classList.contains('open')", 3000, 'phone overlay open');
    await waitUntil("document.activeElement === document.querySelector('#phone-overlay .phone-close')", 3000, 'phone close focused');

    const phone = await evaluate(`(() => {
      const box = document.querySelector('#phone-overlay .phone-box');
      const close = document.querySelector('#phone-overlay .phone-close');
      return {
        role: box.getAttribute('role'),
        modal: box.getAttribute('aria-modal'),
        labelledby: box.getAttribute('aria-labelledby'),
        title: document.getElementById(box.getAttribute('aria-labelledby'))?.textContent || '',
        closeAria: close.getAttribute('aria-label'),
        closeType: close.getAttribute('type'),
      };
    })()`);
    assert.equal(phone.role, 'dialog');
    assert.equal(phone.modal, 'true');
    assert.equal(phone.labelledby, 'phone-title');
    assert.match(phone.title, /Connect from your phone/i);
    assert.match(phone.closeAria, /Close/i);
    assert.equal(phone.closeType, 'button');

    await pressKey('Escape');
    await waitUntil("!document.getElementById('phone-overlay').classList.contains('open')", 3000, 'phone overlay closed');
    assert.equal(await evaluate("document.activeElement === document.getElementById('phone-access-btn')"), true, 'focus returns to phone button');
  });

  await t.test('tutorial video overlay: dialog semantics, close label, focus, Escape', async () => {
    await resetPage();
    await evaluate("switchPage('help'); true");
    await waitUntil("document.getElementById('page-help').classList.contains('active')", 3000, 'help page active');
    const watchButton = `[...document.querySelectorAll('#page-help button')].find(b => /Watch tutorial/i.test(b.textContent))`;
    await clickStored(watchButton);
    await waitUntil("document.getElementById('video-overlay').classList.contains('open')", 3000, 'video overlay open');
    await waitUntil("document.activeElement === document.querySelector('#video-overlay .close-video-btn')", 3000, 'video close focused');

    const video = await evaluate(`(() => {
      const box = document.querySelector('#video-overlay .video-container');
      const close = document.querySelector('#video-overlay .close-video-btn');
      return {
        role: box.getAttribute('role'),
        modal: box.getAttribute('aria-modal'),
        label: box.getAttribute('aria-label'),
        closeAria: close.getAttribute('aria-label'),
        closeType: close.getAttribute('type'),
      };
    })()`);
    assert.equal(video.role, 'dialog');
    assert.equal(video.modal, 'true');
    assert.match(video.label, /Tutorial video/i);
    assert.match(video.closeAria, /Close/i);
    assert.equal(video.closeType, 'button');

    await pressKey('Escape');
    await waitUntil("!document.getElementById('video-overlay').classList.contains('open')", 3000, 'video overlay closed');
    assert.equal(await evaluate('document.activeElement === window.__triggerEl'), true, 'focus returns to Watch tutorial button');
  });

  await t.test('global shortcuts are gated behind overlays and editable targets', async () => {
    await resetPage();
    // Sanity check: r reloads when no overlay/editable is active.
    await pressKey('r');
    const reloadDeadline = Date.now() + 3000;
    while (Date.now() < reloadDeadline && posts('/api/manage/reload').length === 0) await sleep(25);
    assert.equal(posts('/api/manage/reload').length, 1, 'r triggers reload with no overlay');

    requests.length = 0;
    await evaluate("switchPage('services'); true");
    await waitUntil("document.getElementById('page-services').classList.contains('active')", 3000, 'services page active');
    const mailButton = `[...document.querySelectorAll('#page-services button')].find(b => b.textContent.trim() === 'Uninstall mail server')`;
    await clickStored(mailButton);
    await dialogOpen();
    await waitUntil("document.activeElement === document.getElementById('dialog-cancel-btn')", 3000, 'cancel focused');

    await pressKey('r');
    await pressKey('g');
    await pressKey('d');
    await pressKey('?');
    await pressKey('/', {});
    await pressKey('k', { ctrl: true });
    await sleep(200);
    assert.equal(posts('/api/manage/reload').length, 0, 'r must not reload while dialog is open');
    assert.equal(await evaluate("document.getElementById('page-services').classList.contains('active')"), true, 'g+d must not navigate while dialog is open');
    assert.equal(await evaluate("document.getElementById('kbd-overlay').classList.contains('open')"), false, '? must not open shortcuts while dialog is open');
    assert.equal(await evaluate("document.querySelectorAll('.fx-pal-overlay.open').length"), 0, 'palette shortcut must not open while dialog is open');
    await pressKey('Escape');
    await dialogClosed();

    // Editables: input, textarea, contenteditable all suppress global shortcuts.
    requests.length = 0;
    for (const setup of [
      `(() => { const el = [...document.querySelectorAll('#page-services input[name="domain"]')].find(x => x.getClientRects().length > 0); el.focus(); return document.activeElement === el; })()`,
      `(() => { const el = document.createElement('textarea'); el.id = '__zm_test_ta'; document.body.appendChild(el); el.focus(); return document.activeElement === el; })()`,
      `(() => { const el = document.createElement('div'); el.id = '__zm_test_ce'; el.contentEditable = 'true'; el.tabIndex = 0; el.textContent = 'editable'; document.body.appendChild(el); el.focus(); return document.activeElement === el; })()`,
    ]) {
      assert.equal(await evaluate(setup), true, 'editable element focused');
      await pressKey('r');
      await pressKey('?');
      await sleep(80);
      assert.equal(posts('/api/manage/reload').length, 0, 'r must be ignored in editable target');
      assert.equal(await evaluate("document.getElementById('kbd-overlay').classList.contains('open')"), false, '? must be ignored in editable target');
    }
    await evaluate("document.querySelectorAll('#__zm_test_ta, #__zm_test_ce').forEach(el => el.remove()); true");
  });

  await t.test('no uncaught page exceptions during the test run', async () => {
    assert.deepEqual(pageErrors, []);
  });

  await chrome.close();
  await mock.close();
});
