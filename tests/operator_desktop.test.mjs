import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  hasChrome,
  startMockServer,
  launchChrome,
  jsonResponse,
  streamResponse,
  sleep,
  evaluate,
  waitUntil,
  trackPageErrors,
} from './browser_harness.mjs';

test('mock harness supports configured JSON errors, delayed streams, and request capture', async () => {
  const mock = await startMockServer({
    routes: {
      '/api/test/denied': jsonResponse(
        { success: false, error: 'Network change acknowledgment is required.' },
        { status: 400 },
      ),
      '/api/test/delayed': streamResponse('\n===RESULT===\n{"success":true}\n', { delayMs: 200 }),
      '/api/test/echo': ({ json }) => jsonResponse({ received: json ?? null }),
    },
  });

  try {
    const base = `http://127.0.0.1:${mock.port}`;

    const denied = await fetch(`${base}/api/test/denied`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ action: 'dhcp' }),
    });
    assert.equal(denied.status, 400);
    assert.match(denied.headers.get('content-type') || '', /application\/json/i);
    assert.equal(denied.headers.get('cache-control'), 'no-store');
    assert.deepEqual(await denied.json(), {
      success: false,
      error: 'Network change acknowledgment is required.',
    });

    const started = Date.now();
    const delayed = await fetch(`${base}/api/test/delayed`, { method: 'POST', body: '{}' });
    const elapsed = Date.now() - started;
    assert.equal(delayed.status, 200);
    assert.match(delayed.headers.get('content-type') || '', /text\/plain/i);
    assert.ok(elapsed >= 150, `delayed response should wait for delayMs, elapsed ${elapsed}ms`);
    assert.match(await delayed.text(), /===RESULT===\n\{"success":true\}/);

    const echo = await fetch(`${base}/api/test/echo`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ action: 'static', iface: 'eth0' }),
    });
    assert.equal(echo.status, 200);
    assert.deepEqual(await echo.json(), { received: { action: 'static', iface: 'eth0' } });

    const deniedRequest = mock.requests.find((request) => request.path === '/api/test/denied');
    assert.ok(deniedRequest, 'request should be captured');
    assert.equal(deniedRequest.method, 'POST');
    assert.equal(deniedRequest.body, JSON.stringify({ action: 'dhcp' }));
    assert.equal(mock.requests.length, 3);

    mock.clearRequests();
    assert.equal(mock.requests.length, 0);
  } finally {
    await mock.close();
  }
});

test('browser harness loads the app without uncaught exceptions and supports viewport changes', { timeout: 90000 }, async (t) => {
  if (!hasChrome) {
    t.skip('Chrome/Chromium executable not found; set CHROME_PATH to run browser tests');
    return;
  }

  const mock = await startMockServer();
  const chrome = await launchChrome({ width: 1280, height: 900, reducedMotion: true });
  const { cdp } = chrome;
  const pageErrors = trackPageErrors(cdp);
  const pageUrl = `http://127.0.0.1:${mock.port}/index.html`;

  try {
    const loaded = cdp.waitEvent('Page.loadEventFired', 10000);
    await cdp.send('Page.navigate', { url: pageUrl });
    await loaded;
    await waitUntil(
      cdp,
      "document.readyState === 'complete' && typeof window.switchPage === 'function' && typeof window.zmOpenModal === 'function'",
      8000,
      'page scripts ready',
    );
    await evaluate(cdp, `
      document.querySelectorAll('#zx-splash, #startup-splash').forEach(el => el.remove());
      true;
    `);

    const page = await evaluate(cdp, `({
      title: document.title,
      navItems: document.querySelectorAll('.nav-item').length,
      width: window.innerWidth,
      scripts: [...document.scripts].map(s => s.getAttribute('src')).filter(Boolean),
    })`);
    assert.match(page.title, /Zervermanager/i);
    assert.ok(page.navItems > 0, 'navigation should be present');
    assert.equal(page.width, 1280);
    assert.ok(page.scripts.includes('app.js?v=23'), 'application script should be loaded');

    await evaluate(cdp, "switchPage('network'); true");
    await waitUntil(
      cdp,
      "document.getElementById('page-network').classList.contains('active')",
      3000,
      'network page active',
    );

    await chrome.setViewport(390, 844, { mobile: true });
    await sleep(80);
    assert.equal(await evaluate(cdp, 'window.innerWidth'), 390);

    await chrome.setViewport(1280, 900);
    await sleep(80);
    assert.equal(await evaluate(cdp, 'window.innerWidth'), 1280);
    assert.deepEqual(pageErrors, []);
  } finally {
    await chrome.close();
    await mock.close();
  }
});
