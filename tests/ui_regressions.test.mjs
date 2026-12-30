import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import {
  WEB,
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

test('product UI contains no off-brand fiction content or facts ticker code', () => {
  const banned = /\b(?:arknights|endfield|fangyi|tianshi|hypergryph|gryphline|oripathy|originium|rhodes island|zx-fact|syncticker)\b/i;
  const files = fs.readdirSync(WEB).filter((name) => /\.(?:html|css|js)$/i.test(name));
  assert.ok(files.length >= 5, 'expected product UI files');
  for (const name of files) {
    const text = fs.readFileSync(path.join(WEB, name), 'utf8');
    assert.doesNotMatch(text, banned, `${name} must not contain off-brand ticker content or dead ticker code`);
  }
});

test('UI regressions: network safety, layout, and metric footer (headless Chrome)', { timeout: 120000 }, async (t) => {
  if (!hasChrome) {
    t.skip('Chrome/Chromium executable not found; set CHROME_PATH to run browser tests');
    return;
  }

  const mock = await startMockServer({
    routes: {
      '/api/manage/network': ({ json }) => {
        const data = json ?? {};
        if (data.action === 'show') {
          return streamResponse('current configuration\n\n===RESULT===\n{"success":true}\n');
        }
        const confirm = data.confirm === true || data.confirm === 'on';
        if (!confirm) {
          return jsonResponse(
            { success: false, error: 'Network change acknowledgment is required.' },
            { status: 400 },
          );
        }
        if (data.iface === 'badiface') {
          return jsonResponse(
            { success: false, error: 'Invalid interface name.' },
            { status: 400 },
          );
        }
        return streamResponse();
      },
    },
  });
  const chrome = await launchChrome({ width: 1280, height: 900, reducedMotion: true });
  const { cdp } = chrome;
  const pageErrors = trackPageErrors(cdp);
  const base = `http://127.0.0.1:${mock.port}`;
  const requests = mock.requests;

  const resetPage = async () => {
    const loaded = cdp.waitEvent('Page.loadEventFired', 10000);
    await cdp.send('Page.navigate', { url: `${base}/index.html` });
    await loaded;
    await waitUntil(
      cdp,
      "document.readyState === 'complete' && typeof window.switchPage === 'function' && typeof window.syncNetworkForm === 'function'",
      8000,
      'page scripts ready',
    );
    await evaluate(cdp, "document.querySelectorAll('#zx-splash, #startup-splash').forEach(el => el.remove()); true");
    await sleep(80);
    requests.length = 0;
  };

  const posts = (pathname) => requests.filter((r) => r.method === 'POST' && r.path === pathname);

  const setAction = async (action) => {
    await evaluate(cdp, `(() => {
      const select = document.getElementById('net-action');
      select.value = ${JSON.stringify(action)};
      select.dispatchEvent(new Event('change', { bubbles: true }));
      return select.value;
    })()`);
  };

  try {
    await t.test('network show is read-only and mutations require explicit acknowledgment', async () => {
      await resetPage();
      await evaluate(cdp, "switchPage('network'); true");
      await waitUntil(cdp, "document.getElementById('page-network').classList.contains('active')", 3000, 'network active');

      const structure = await evaluate(cdp, `(() => {
        const page = document.getElementById('page-network');
        const forms = [...page.querySelectorAll('form')];
        const show = forms.find(f => f.querySelector('[name="action"]')?.value === 'show');
        const change = document.getElementById('net-change-form');
        const showIface = show.querySelector('[name="iface"]');
        const showConfirm = show.querySelector('[name="confirm"]');
        const changeOptions = [...change.querySelector('[name="action"]').options].map(o => o.value);
        return {
          formCount: forms.length,
          showAction: show?.querySelector('[name="action"]')?.value,
          showIfaceRequired: showIface?.required,
          showConfirm: !!showConfirm,
          showButton: show?.querySelector('button[type="submit"]')?.textContent.trim(),
          changeConfirmRequired: change.querySelector('[name="confirm"]').required,
          changeOptions,
          staticVisible: !document.getElementById('net-static-fields').classList.contains('hidden'),
          ifaceDisabled: document.getElementById('net-iface').disabled,
          ipRequired: document.getElementById('net-ip').required,
          submitLabel: document.getElementById('net-submit-btn').textContent.trim(),
        };
      })()`);
      assert.equal(structure.formCount, 2, 'inspect and change are separate forms');
      assert.equal(structure.showAction, 'show');
      assert.equal(structure.showIfaceRequired, false, 'show interface is optional');
      assert.equal(structure.showConfirm, false, 'show must not ask for a change acknowledgment');
      assert.match(structure.showButton, /Show current IP configuration/i);
      assert.equal(structure.changeConfirmRequired, true, 'mutations require acknowledgment');
      assert.deepEqual(structure.changeOptions, ['static', 'dhcp', 'restore']);
      assert.equal(structure.staticVisible, true);
      assert.equal(structure.ipRequired, true);
      assert.equal(structure.submitLabel, 'Set static IP');

      await setAction('dhcp');
      let state = await evaluate(cdp, `({
        staticHidden: document.getElementById('net-static-fields').classList.contains('hidden'),
        ipDisabled: document.getElementById('net-ip').disabled,
        ipRequired: document.getElementById('net-ip').required,
        ifaceDisabled: document.getElementById('net-iface').disabled,
        ifaceRequired: document.getElementById('net-iface').required,
        label: document.getElementById('net-submit-btn').textContent.trim(),
      })`);
      assert.equal(state.staticHidden, true, 'DHCP hides static fields');
      assert.equal(state.ipDisabled, true, 'hidden static fields are disabled');
      assert.equal(state.ipRequired, false, 'hidden static fields are not required');
      assert.equal(state.ifaceDisabled, false);
      assert.equal(state.ifaceRequired, true);
      assert.equal(state.label, 'Set DHCP');

      await setAction('restore');
      state = await evaluate(cdp, `({
        ifaceHidden: document.getElementById('net-iface-group').classList.contains('hidden'),
        ifaceDisabled: document.getElementById('net-iface').disabled,
        ifaceRequired: document.getElementById('net-iface').required,
        label: document.getElementById('net-submit-btn').textContent.trim(),
      })`);
      assert.equal(state.ifaceHidden, true, 'restore does not need an interface');
      assert.equal(state.ifaceDisabled, true);
      assert.equal(state.ifaceRequired, false);
      assert.equal(state.label, 'Restore backup');
      await setAction('static');

      // Read-only show works without any acknowledgment and without an interface.
      requests.length = 0;
      await evaluate(cdp, "document.querySelector('#page-network form [name=\"action\"]').closest('form').querySelector('button[type=submit]').click(); true");
      const deadline = Date.now() + 4000;
      while (Date.now() < deadline && posts('/api/manage/network').length === 0) await sleep(25);
      const showPosts = posts('/api/manage/network');
      assert.equal(showPosts.length, 1, 'show submits once');
      const showPayload = JSON.parse(showPosts[0].body);
      assert.equal(showPayload.action, 'show');
      assert.equal(showPayload.confirm, undefined, 'show sends no confirmation');
      assert.ok(!showPayload.iface, 'show sends no interface when left blank');
      await waitUntil(cdp, "document.getElementById('network-term').textContent.includes('Task completed successfully')", 3000, 'show output');

      // Mutation without acknowledgment is blocked before any request.
      requests.length = 0;
      await evaluate(cdp, `(() => {
        const iface = document.getElementById('net-iface');
        iface.value = 'eth0';
        iface.dispatchEvent(new Event('input', { bubbles: true }));
        const form = document.getElementById('net-change-form');
        const confirm = form.querySelector('[name="confirm"]');
        confirm.checked = false;
        form.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }));
        return true;
      })()`);
      await sleep(80);
      assert.equal(posts('/api/manage/network').length, 0, 'missing acknowledgment must not POST');
      assert.equal(await evaluate(cdp, "document.querySelector('#net-confirm').closest('.form-group').classList.contains('field-error')"), true, 'acknowledgment error is shown');

      // Valid mutation sends action, interface and acknowledgment.
      requests.length = 0;
      await setAction('dhcp');
      await evaluate(cdp, `(() => {
        const iface = document.getElementById('net-iface');
        iface.value = 'eth0';
        iface.dispatchEvent(new Event('input', { bubbles: true }));
        const confirm = document.getElementById('net-confirm');
        confirm.checked = true;
        confirm.dispatchEvent(new Event('change', { bubbles: true }));
        document.querySelector('#net-change-form button[type=submit]').click();
        return true;
      })()`);
      const postDeadline = Date.now() + 4000;
      while (Date.now() < postDeadline && posts('/api/manage/network').length === 0) await sleep(25);
      const mutationPosts = posts('/api/manage/network');
      assert.equal(mutationPosts.length, 1, 'confirmed mutation submits once');
      assert.deepEqual(JSON.parse(mutationPosts[0].body), { action: 'dhcp', iface: 'eth0', confirm: 'on' });
      await waitUntil(cdp, "document.getElementById('network-term').textContent.includes('Task completed successfully')", 3000, 'mutation output');
      await waitUntil(cdp, "document.getElementById('net-confirm').checked === false", 3000, 'form resets on success');
      assert.equal(await evaluate(cdp, "document.getElementById('net-submit-btn').textContent.trim()"), 'Set static IP', 'form label resyncs after reset');
    });

    await t.test('non-OK JSON responses are surfaced as failures, not successes', async () => {
      await resetPage();
      await evaluate(cdp, "switchPage('network'); true");
      await waitUntil(cdp, "document.getElementById('page-network').classList.contains('active')", 3000, 'network active');

      requests.length = 0;
      await evaluate(cdp, `(() => {
        document.getElementById('net-iface').value = 'badiface';
        document.getElementById('net-ip').value = '192.168.1.50';
        const confirm = document.getElementById('net-confirm');
        confirm.checked = true;
        confirm.dispatchEvent(new Event('change', { bubbles: true }));
        document.querySelector('#net-change-form button[type=submit]').click();
        return true;
      })()`);
      const deadline = Date.now() + 4000;
      while (Date.now() < deadline && posts('/api/manage/network').length === 0) await sleep(25);
      assert.equal(posts('/api/manage/network').length, 1, 'request reached the server');
      await waitUntil(cdp, "document.getElementById('network-term').textContent.includes('Invalid interface name.')", 3000, 'JSON error shown');
      const result = await evaluate(cdp, `(() => {
        const term = document.getElementById('network-term');
        const form = document.getElementById('net-change-form');
        const btn = document.getElementById('net-submit-btn');
        return {
          text: term.textContent,
          visible: term.classList.contains('visible'),
          buttonDisabled: btn.disabled,
          buttonLabel: btn.textContent.trim(),
          iface: document.getElementById('net-iface').value,
          confirmChecked: document.getElementById('net-confirm').checked,
        };
      })()`);
      assert.match(result.text, /Invalid interface name\./);
      assert.doesNotMatch(result.text, /Task completed successfully/);
      assert.equal(result.visible, true);
      assert.equal(result.buttonDisabled, false, 'button recovers after an HTTP error');
      assert.equal(result.buttonLabel, 'Set static IP');
      assert.equal(result.iface, 'badiface', 'failed submission does not reset the form');
      assert.equal(result.confirmChecked, true, 'failed submission keeps user acknowledgment');
    });

    await t.test('mobile server control stacks in one column without horizontal overflow', async () => {
      await resetPage();
      await evaluate(cdp, "switchPage('server'); true");
      await waitUntil(cdp, "document.getElementById('page-server').classList.contains('active')", 3000, 'server active');
      await waitUntil(cdp, "document.querySelectorAll('.page-section.leaving').length === 0", 3000, 'page transition settled');

      await chrome.setViewport(390, 844, { mobile: true });
      await sleep(200);
      const mobile = await evaluate(cdp, `(() => {
        const split = document.querySelector('#page-server .card-split');
        const form = document.querySelector('#page-server .card-split-form');
        const term = document.querySelector('#page-server .card-split-terminal');
        const fr = form.getBoundingClientRect();
        const tr = term.getBoundingClientRect();
        const sr = split.getBoundingClientRect();
        return {
          width: window.innerWidth,
          columns: getComputedStyle(split).gridTemplateColumns.trim(),
          form: { left: fr.left, right: fr.right, top: fr.top, bottom: fr.bottom },
          term: { left: tr.left, right: tr.right, top: tr.top, bottom: tr.bottom },
          splitRight: sr.right,
          scrollWidth: document.documentElement.scrollWidth,
        };
      })()`);
      assert.equal(mobile.width, 390);
      assert.ok(!mobile.columns.includes(' '), `mobile split should be one column, got: ${mobile.columns}`);
      assert.ok(mobile.term.top >= mobile.form.bottom - 2, 'terminal stacks below the form');
      assert.ok(Math.abs(mobile.term.left - mobile.form.left) <= 2, 'form and terminal share the left edge');
      assert.ok(mobile.term.right <= mobile.width + 1, 'terminal stays inside the viewport');
      assert.ok(mobile.form.right <= mobile.width + 1, 'form stays inside the viewport');
      assert.ok(mobile.splitRight <= mobile.width + 1, 'split does not overflow the viewport');
      assert.ok(mobile.scrollWidth <= mobile.width + 1, 'page has no horizontal overflow');

      await chrome.setViewport(1280, 900, { mobile: false });
      await sleep(150);
      const desktop = await evaluate(cdp, `(() => {
        const form = document.querySelector('#page-server .card-split-form');
        const term = document.querySelector('#page-server .card-split-terminal');
        const fr = form.getBoundingClientRect();
        const tr = term.getBoundingClientRect();
        return { form: { left: fr.left, top: fr.top, bottom: fr.bottom }, term: { left: tr.left, top: tr.top, bottom: tr.bottom } };
      })()`);
      assert.ok(desktop.term.left >= desktop.form.left + 100, 'desktop keeps the terminal in the right column');
      assert.ok(desktop.term.top < desktop.form.bottom && desktop.term.bottom > desktop.form.top, 'desktop panes sit side by side');
    });

    await t.test('1024px dashboard metric footers wrap instead of clipping', async () => {
      await resetPage();
      await chrome.setViewport(1024, 800, { mobile: false });
      await evaluate(cdp, "switchPage('dashboard'); true");
      await waitUntil(cdp, "document.getElementById('page-dashboard').classList.contains('active')", 3000, 'dashboard active');
      await sleep(200);
      const metrics = await evaluate(cdp, `(() => {
        const spans = [...document.querySelectorAll('#page-dashboard .fx-metric-foot span')]
          .filter(el => (el.textContent || '').trim().length > 0);
        return {
          width: window.innerWidth,
          scrollWidth: document.documentElement.scrollWidth,
          footers: spans.map(el => {
            const r = el.getBoundingClientRect();
            const card = el.closest('.fx-metric').getBoundingClientRect();
            const cs = getComputedStyle(el);
            return {
              text: el.textContent.trim(),
              clientWidth: el.clientWidth,
              scrollWidth: el.scrollWidth,
              left: r.left,
              right: r.right,
              cardLeft: card.left,
              cardRight: card.right,
              overflow: cs.overflow,
              whiteSpace: cs.whiteSpace,
            };
          }),
        };
      })()`);
      assert.equal(metrics.width, 1024);
      assert.ok(metrics.scrollWidth <= metrics.width + 1, 'dashboard has no horizontal overflow at 1024');
      assert.ok(metrics.footers.some((f) => f.text === 'No sensor reported by this host'), 'expected metric footer text is rendered');
      for (const footer of metrics.footers) {
        assert.ok(footer.scrollWidth <= footer.clientWidth + 1, `footer should not be clipped: ${footer.text}`);
        assert.ok(footer.left >= footer.cardLeft - 1 && footer.right <= footer.cardRight + 1, `footer stays inside its card: ${footer.text}`);
        assert.notEqual(footer.whiteSpace, 'nowrap', `footer should be allowed to wrap: ${footer.text}`);
        assert.notEqual(footer.overflow, 'hidden', `footer should not hide overflow: ${footer.text}`);
      }
    });

    await t.test('no uncaught page exceptions', async () => {
      assert.deepEqual(pageErrors, []);
    });
  } finally {
    await chrome.close();
    await mock.close();
  }
});
