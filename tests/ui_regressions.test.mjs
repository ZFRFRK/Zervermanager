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


function parseCssColor(value) {
  const text = String(value || '').trim();
  const hex = text.match(/^#([0-9a-f]{3}|[0-9a-f]{6})$/i);
  if (hex) {
    const h = hex[1].length === 3 ? hex[1].split('').map((c) => c + c).join('') : hex[1];
    return [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16));
  }
  const rgb = text.match(/rgba?\(([^)]+)\)/i);
  if (rgb) return rgb[1].split(/[,\s/]+/).slice(0, 3).map((n) => Number.parseFloat(n));
  throw new Error('Unsupported CSS color: ' + text);
}

function relativeLuminance(rgb) {
  const channels = rgb.map((v) => {
    const c = v / 255;
    return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2];
}

function contrastRatio(a, b) {
  const l1 = relativeLuminance(parseCssColor(a));
  const l2 = relativeLuminance(parseCssColor(b));
  return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
}

// The site-creation trivia ticker is intentional. It must stay inside its own files.
test('trivia ticker content stays inside the site-creation ticker', () => {
  const trivia = /\b(?:arknights|endfield|fangyi|tianshi|hypergryph|gryphline|oripathy|originium|rhodes island|zx-fact|syncticker)\b/i;
  const owners = new Set(['makesite.js', 'style.css']);
  const files = fs.readdirSync(WEB).filter((name) => /\.(?:html|css|js)$/i.test(name));
  assert.ok(files.length >= 5, 'expected product UI files');
  for (const name of files.filter((file) => !owners.has(file))) {
    assert.doesNotMatch(fs.readFileSync(path.join(WEB, name), 'utf8'), trivia, `${name} must not contain ticker content`);
  }
});

test('accessibility baseline is present in source: no zoom, valid reduced motion, tabs and labels', () => {
  const html = fs.readFileSync(path.join(WEB, 'index.html'), 'utf8');
  const css = fs.readFileSync(path.join(WEB, 'style.css'), 'utf8');
  const app = fs.readFileSync(path.join(WEB, 'app.js'), 'utf8');
  assert.doesNotMatch(css, /--ui-zoom|zoom\s*:\s*var\(/i, 'global UI zoom must stay removed');
  assert.doesNotMatch(css, /--zm-os-guard/, 'invalid reduced-motion media queries must stay removed');
  assert.ok((css.match(/@media\s*\(prefers-reduced-motion:\s*reduce\)\s*\{/g) || []).length >= 13,
    'OS reduced-motion rules should be real, matching media queries');
  assert.match(html, /<a class="skip-link" href="#main-content">/);
  assert.match(html, /<main[^>]*id="main-content"[^>]*tabindex="-1"/);
  assert.equal((html.match(/role="tablist"/g) || []).length, 7, 'all seven tab groups expose tablists');
  assert.equal((html.match(/role="tab"/g) || []).length, 32, 'all content tabs expose tab roles');
  assert.equal((html.match(/role="tabpanel"/g) || []).length, 32, 'all tab panes expose tabpanel roles');
  assert.match(html, /id="toast-container"[^>]*aria-live="polite"/);
  assert.doesNotMatch(app, /toast\.innerHTML\s*=/, 'toasts must not inject raw HTML');
  assert.match(app, /msg\.textContent\s*=\s*String\(message/);
});

test('restored UI glyphs stay intact in source', () => {
  const app = fs.readFileSync(path.join(WEB, 'app.js'), 'utf8');
  const features = fs.readFileSync(path.join(WEB, 'features.js'), 'utf8');
  const motion = fs.readFileSync(path.join(WEB, 'motion.js'), 'utf8');

  assert.match(app, /success:\s*'✓'/);
  assert.match(app, /error:\s*'✕'/);
  assert.match(app, /info:\s*'ℹ'/);
  assert.match(app, /warning:\s*'⚠'/);
  assert.match(app, /dismiss\.textContent\s*=\s*'✕'/);
  for (const text of [
    'Loading sites…',
    'Loading DNS zones…',
    'Checking Docker status…',
    'Loading containers…',
  ]) {
    assert.ok(app.includes(`'${text}'`), `app.js must keep restored glyph text: ${text}`);
    assert.ok(!app.includes(text.replace('…', '?')), `app.js must not regress to ? in: ${text}`);
  }
  assert.match(app, /'✓ Uploaded successfully!'/);
  assert.ok(!app.includes('Â·'), 'app.js must not keep UTF-8 mojibake in the phone metadata separator');
  assert.ok(app.includes("h.iface + ' · ' : ''"), 'phone metadata uses the intended middle-dot separator');

  for (const text of [
    'Loading apps and backups…',
    'Loading servers…',
    'Loading images…',
    'Loading backup status…',
    'Loading network interfaces…',
    'Loading interfaces…',
  ]) {
    assert.ok(features.includes(text), `features.js must keep restored glyph text: ${text}`);
    assert.ok(!features.includes(text.replace('…', '?')), `features.js must not regress to ? in: ${text}`);
  }

  assert.ok(motion.includes("'Animations on — click to reduce motion'"));
  assert.ok(motion.includes("'Animations off — click to turn on'"));
  assert.ok(!motion.includes('Animations on ? click to reduce motion'));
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
        const confirm = data.confirm === 'on';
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

    await t.test('accessibility baseline: zoom removal, OS motion preference and toggle override, contrast', async () => {
      await resetPage();
      await chrome.setViewport(1280, 900, { mobile: false });
      await evaluate(cdp, "localStorage.removeItem('zm-motion'); true");
      await resetPage();

      const baseline = await evaluate(cdp, `(() => {
        const root = document.documentElement;
        const cs = getComputedStyle(root);
        const bodyCs = getComputedStyle(document.body);
        const page = document.querySelector('.page-section.active');
        const motion = document.getElementById('hy-motion-btn');
        const btn = document.querySelector('#page-makesite .btn-primary:not(.is-danger)');
        const bcs = getComputedStyle(btn);
        const labelColor = getComputedStyle(document.querySelector('label')).color;
        return {
          motion: root.dataset.motion,
          nosplash: root.classList.contains('zx-nosplash'),
          zoom: cs.zoom,
          uiZoom: cs.getPropertyValue('--ui-zoom').trim(),
          bodyFont: Number.parseFloat(bodyCs.fontSize),
          animName: page ? getComputedStyle(page).animationName : '',
          motionPressed: motion ? motion.getAttribute('aria-pressed') : null,
          stored: localStorage.getItem('zm-motion'),
          textDim: cs.getPropertyValue('--text-dim').trim(),
          labelColor,
          primaryColor: bcs.color,
          primaryBg: bcs.backgroundColor,
          accentHover: getComputedStyle(root).getPropertyValue('--accent-hover').trim(),
        };
      })()`);
      assert.equal(baseline.motion, 'reduce', 'OS reduced motion is respected by default');
      assert.equal(baseline.nosplash, true, 'OS reduced motion skips the boot splash');
      assert.equal(baseline.zoom, '1', 'global UI zoom must be removed');
      assert.equal(baseline.uiZoom, '', '--ui-zoom must not be defined');
      assert.ok(baseline.bodyFont >= 14, `body text should stay readable, got ${baseline.bodyFont}px`);
      assert.equal(baseline.animName, 'none', 'reduced motion disables page entrance animation');
      assert.equal(baseline.motionPressed, 'false');
      assert.equal(baseline.stored, null);
      assert.ok(contrastRatio(baseline.textDim, '#232c3d') >= 4.5,
        `dim text token ${baseline.textDim} must pass AA on raised surfaces`);
      assert.ok(contrastRatio(baseline.labelColor, '#232c3d') >= 4.5,
        `label color ${baseline.labelColor} must pass AA`);
      assert.ok(contrastRatio(baseline.primaryColor, baseline.primaryBg) >= 4.5,
        `primary button ${baseline.primaryColor} on ${baseline.primaryBg} must pass AA`);
      assert.ok(contrastRatio(baseline.primaryColor, baseline.accentHover) >= 4.5,
        `primary button hover ink must pass AA on ${baseline.accentHover}`);

      // Explicit Motion toggle choice can override the OS reduce preference.
      const toggledOn = await evaluate(cdp, `(() => {
        document.getElementById('hy-motion-btn').click();
        const page = document.querySelector('.page-section.active');
        return {
          motion: document.documentElement.dataset.motion,
          stored: localStorage.getItem('zm-motion'),
          pressed: document.getElementById('hy-motion-btn').getAttribute('aria-pressed'),
          animName: page ? getComputedStyle(page).animationName : '',
        };
      })()`);
      assert.equal(toggledOn.motion, 'full');
      assert.equal(toggledOn.stored, 'full');
      assert.equal(toggledOn.pressed, 'true');
      assert.notEqual(toggledOn.animName, 'none', 'explicit full choice restores animation despite OS reduce');

      const toggledOff = await evaluate(cdp, `(() => {
        document.getElementById('hy-motion-btn').click();
        return {
          motion: document.documentElement.dataset.motion,
          stored: localStorage.getItem('zm-motion'),
          pressed: document.getElementById('hy-motion-btn').getAttribute('aria-pressed'),
        };
      })()`);
      assert.equal(toggledOff.motion, 'reduce');
      assert.equal(toggledOff.stored, 'reduce');
      assert.equal(toggledOff.pressed, 'false');

      await evaluate(cdp, `document.getElementById('hy-motion-btn').click(); true`); // store full
      await resetPage();
      const persisted = await evaluate(cdp, `({
        motion: document.documentElement.dataset.motion,
        pressed: document.getElementById('hy-motion-btn').getAttribute('aria-pressed'),
        stored: localStorage.getItem('zm-motion'),
      })`);
      assert.deepEqual(persisted, { motion: 'full', pressed: 'true', stored: 'full' });
      await evaluate(cdp, "localStorage.removeItem('zm-motion'); true");
      await resetPage();
      assert.equal(await evaluate(cdp, "document.documentElement.dataset.motion"), 'reduce');
    });

    await t.test('primary button and dim text pass WCAG AA in both themes and hover', async () => {
      await resetPage();
      await chrome.setViewport(1280, 900, { mobile: false });
      for (const theme of ['hypr', 'glass']) {
        await evaluate(cdp, `localStorage.setItem('zm-theme2', ${JSON.stringify(theme)}); true`);
        await resetPage();
        await evaluate(cdp, "switchPage('makesite'); true");
        await waitUntil(cdp, "document.getElementById('page-makesite').classList.contains('active')", 3000, 'makesite active');
        await sleep(200);
        const normal = await evaluate(cdp, `(() => {
          const btn = document.querySelector('#page-makesite .tab-pane.active button.btn-primary:not(.is-danger)')
            || document.querySelector('#page-makesite .btn-primary:not(.is-danger)');
          btn.scrollIntoView({ block: 'center' });
          const cs = getComputedStyle(btn);
          const root = getComputedStyle(document.documentElement);
          return {
            color: cs.color,
            bg: cs.backgroundColor,
            dim: root.getPropertyValue('--text-dim').trim(),
            label: getComputedStyle(document.querySelector('#page-makesite .tab-pane.active label')).color,
            rect: (() => { const r = btn.getBoundingClientRect(); return { x: r.left + r.width / 2, y: r.top + r.height / 2 }; })(),
          };
        })()`);
        assert.ok(contrastRatio(normal.color, normal.bg) >= 4.5, `${theme} primary button contrast`);
        assert.ok(contrastRatio(normal.dim, '#232c3d') >= 4.5, `${theme} dim token contrast`);
        assert.ok(contrastRatio(normal.label, '#232c3d') >= 4.5, `${theme} label contrast`);
        await cdp.send('Input.dispatchMouseEvent', { type: 'mouseMoved', x: normal.rect.x, y: normal.rect.y });
        await sleep(120);
        const hovered = await evaluate(cdp, `(() => {
          const btn = document.querySelector('#page-makesite .tab-pane.active button.btn-primary:not(.is-danger)')
            || document.querySelector('#page-makesite .btn-primary:not(.is-danger)');
          const cs = getComputedStyle(btn);
          return { color: cs.color, bg: cs.backgroundColor, hover: btn.matches(':hover') };
        })()`);
        assert.equal(hovered.hover, true, `${theme} hover state reached`);
        assert.ok(contrastRatio(hovered.color, hovered.bg) >= 4.5, `${theme} primary hover contrast`);
        await cdp.send('Input.dispatchMouseEvent', { type: 'mouseMoved', x: 0, y: 0 });
      }
      await evaluate(cdp, "localStorage.setItem('zm-theme2', 'hypr'); true");
    });

    await t.test('skip link, labels, ARIA tabs, accessible names and keyboard cards work', async () => {
      await resetPage();
      await chrome.setViewport(1280, 900, { mobile: false });
      const audit = await evaluate(cdp, `(() => {
        const labels = [...document.querySelectorAll('label')];
        const badLabels = labels.filter(l => !l.htmlFor && !l.querySelector('input,select,textarea'))
          .map(l => l.textContent.trim().slice(0, 40));
        const controls = [...document.querySelectorAll('input, select, textarea')].filter(el => {
          if (el.type === 'hidden' || el.hidden) return false;
          return el.offsetParent !== null || el.closest('.modal-overlay');
        });
        const badControls = controls.filter(el => {
          if (el.getAttribute('aria-label') || el.getAttribute('aria-labelledby')) return false;
          if (el.id && document.querySelector('label[for="' + CSS.escape(el.id) + '"]')) return false;
          return !el.closest('label');
        }).map(el => el.outerHTML.slice(0, 100));
        const buttonsWithoutNames = [...document.querySelectorAll('button')].filter(b => {
          if (b.closest('[hidden]') || b.offsetParent === null) return false;
          return !(b.textContent.trim() || b.getAttribute('aria-label') || b.getAttribute('aria-labelledby') || b.title);
        }).length;
        const skip = document.querySelector('.skip-link');
        const main = document.getElementById('main-content');
        const cards = [...document.querySelectorAll('.status-box-clickable')];
        const tabGroups = [...document.querySelectorAll('[role="tablist"]')];
        const tabProblems = [];
        for (const group of tabGroups) {
          for (const tab of group.querySelectorAll('[role="tab"]')) {
            const pane = document.getElementById(tab.getAttribute('aria-controls'));
            if (!pane || pane.getAttribute('role') !== 'tabpanel' || pane.getAttribute('aria-labelledby') !== tab.id) {
              tabProblems.push(tab.id);
            }
          }
        }
        return {
          badLabels,
          badControls,
          buttonsWithoutNames,
          skipHref: skip && skip.getAttribute('href'),
          mainTab: main && main.getAttribute('tabindex'),
          cards: cards.map(c => ({ role: c.getAttribute('role'), tab: c.getAttribute('tabindex'), label: c.getAttribute('aria-label') })),
          serviceLabels: [...document.querySelectorAll('.status-box-actions button')].map(b => b.getAttribute('aria-label')),
          tabGroups: tabGroups.length,
          tabProblems,
          phoneLabel: document.getElementById('phone-access-btn')?.getAttribute('aria-label'),
          goldfishLabel: document.getElementById('goldfish-btn')?.getAttribute('aria-label'),
          generatedInput: typeof zmInput === 'function' ? (() => {
            const wrap = document.createElement('div');
            wrap.innerHTML = zmInput('sample', 'Sample label', 'placeholder', false);
            const label = wrap.querySelector('label');
            const input = wrap.querySelector('input');
            return { forId: label?.getAttribute('for'), inputId: input?.id, matches: !!label && label.htmlFor === input?.id };
          })() : null,
        };
      })()`);
      assert.deepEqual(audit.badLabels, [], 'every non-wrapping label should have a for target');
      assert.deepEqual(audit.badControls, [], 'visible form controls need an accessible label');
      assert.equal(audit.buttonsWithoutNames, 0);
      assert.equal(audit.skipHref, '#main-content');
      assert.equal(audit.mainTab, '-1');
      assert.equal(audit.cards.length, 6);
      for (const card of audit.cards) {
        assert.equal(card.role, 'group'); // cards contain buttons, so they are not buttons
        assert.equal(card.tab, '0');
        assert.ok(card.label && card.label.length > 5);
      }
      assert.ok(audit.serviceLabels.includes('Start Apache2'));
      assert.ok(audit.serviceLabels.includes('Restart MariaDB'));
      assert.ok(audit.serviceLabels.includes('Enable UFW firewall'));
      assert.equal(audit.tabGroups, 7);
      assert.deepEqual(audit.tabProblems, []);
      assert.match(audit.phoneLabel, /phone/i);
      assert.match(audit.goldfishLabel, /simple view/i);
      assert.deepEqual(audit.generatedInput, { forId: audit.generatedInput.inputId, inputId: audit.generatedInput.inputId, matches: true });

      await cdp.send('Page.bringToFront').catch(() => {});
      const skipHidden = await evaluate(cdp, `(() => {
        const skip = document.querySelector('.skip-link');
        const before = skip.getBoundingClientRect();
        skip.focus();
        return { hiddenTop: before.bottom };
      })()`);
      await sleep(80);
      const skipVisible = await evaluate(cdp, `(() => {
        const skip = document.querySelector('.skip-link');
        const after = skip.getBoundingClientRect();
        const info = {
          focusedTop: after.top,
          active: document.activeElement === skip,
          focused: skip.matches(':focus'),
          hasFocus: document.hasFocus(),
          transform: getComputedStyle(skip).transform,
          motion: document.documentElement.dataset.motion,
        };
        skip.blur();
        return info;
      })()`);
      assert.ok(skipHidden.hiddenTop <= 1, `skip link is offscreen until focused (${JSON.stringify(skipHidden)})`);
      assert.ok(skipVisible.focusedTop >= 0, `skip link becomes visible on focus (${JSON.stringify(skipVisible)})`);

      // Keyboard tab model on the create-site page.
      await evaluate(cdp, `(() => {
        switchPage('makesite');
        const first = document.querySelector('#page-makesite .content-tabs [role="tab"]');
        first.focus();
        first.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowRight', bubbles: true, cancelable: true }));
        return true;
      })()`);
      await sleep(80);
      const tabState = await evaluate(cdp, `(() => {
        const page = document.getElementById('page-makesite');
        const active = page.querySelector('.content-tab-btn.active');
        const pane = page.querySelector('.tab-pane.active');
        return {
          activeTab: active?.getAttribute('data-tab'),
          selected: active?.getAttribute('aria-selected'),
          tabIndex: active?.tabIndex,
          others: [...page.querySelectorAll('.content-tab-btn:not(.active)')].every(t => t.getAttribute('aria-selected') === 'false' && t.tabIndex === -1),
          paneId: pane?.id,
          paneRole: pane?.getAttribute('role'),
          labelledby: pane?.getAttribute('aria-labelledby'),
          activeId: active?.id,
        };
      })()`);
      assert.equal(tabState.activeTab, 'lemp', 'ArrowRight moves to the next tab');
      assert.equal(tabState.selected, 'true');
      assert.equal(tabState.tabIndex, 0);
      assert.equal(tabState.others, true);
      assert.equal(tabState.paneId, 'tab-makesite-lemp');
      assert.equal(tabState.paneRole, 'tabpanel');
      assert.equal(tabState.labelledby, tabState.activeId);

      await resetPage();
      await evaluate(cdp, `(() => {
        const card = document.querySelector('#page-dashboard .status-box-clickable');
        card.focus();
        card.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true }));
        return true;
      })()`);
      await waitUntil(cdp, "document.getElementById('page-server').classList.contains('active')", 3000, 'status card keyboard activation');
    });

    await t.test('toasts are accessible, escape HTML, cap at three, and keep errors until dismissed', async () => {
      await resetPage();
      await chrome.setViewport(1280, 900, { mobile: false });
      const initial = await evaluate(cdp, `(() => {
        const box = document.getElementById('toast-container');
        showToast('<img src=x onerror="window.__toastXss=1">', 'error');
        showToast('Temporary note', 'info');
        showToast('Second note', 'success');
        showToast('Third note', 'success');
        const toasts = [...box.querySelectorAll('.toast:not(.toast-out)')];
        const err = toasts.find(t => t.classList.contains('error'));
        return {
          role: box.getAttribute('role'),
          live: box.getAttribute('aria-live'),
          count: toasts.length,
          errRole: err?.getAttribute('role'),
          errLive: err?.getAttribute('aria-live'),
          errText: err?.querySelector('.toast-msg')?.textContent,
          imgs: box.querySelectorAll('img').length,
          xss: window.__toastXss || 0,
          dismissLabel: err?.querySelector('.toast-dismiss')?.getAttribute('aria-label'),
        };
      })()`);
      assert.equal(initial.role, 'region');
      assert.equal(initial.live, 'polite');
      assert.equal(initial.count, 3, 'visible toasts are capped at three');
      assert.equal(initial.errRole, 'alert');
      assert.equal(initial.errLive, 'assertive');
      assert.match(initial.errText, /<img src=x/, 'toast displays the literal message text');
      assert.equal(initial.imgs, 0, 'toast must not parse message HTML');
      assert.equal(initial.xss, 0);
      assert.equal(initial.dismissLabel, 'Dismiss notification');

      await sleep(4500);
      const afterAuto = await evaluate(cdp, `(() => {
        const toasts = [...document.querySelectorAll('#toast-container .toast:not(.toast-out)')];
        return {
          kinds: toasts.map(t => t.className),
          hasError: toasts.some(t => t.classList.contains('error')),
          hasInfo: toasts.some(t => t.classList.contains('info')),
        };
      })()`);
      assert.equal(afterAuto.hasError, true, 'errors stay until dismissed');
      assert.equal(afterAuto.hasInfo, false, 'info toast auto-dismisses');

      await evaluate(cdp, `document.querySelector('#toast-container .toast.error .toast-dismiss').click(); true`);
      await sleep(550);
      assert.equal(await evaluate(cdp, "!document.querySelector('#toast-container .toast.error')"), true, 'dismiss button removes error toast');
    });

    await t.test('restored 100% scale keeps readable text and honest mobile target sizes', async () => {
      await resetPage();
      await chrome.setViewport(390, 844, { mobile: true });
      await evaluate(cdp, "switchPage('makesite'); true");
      await waitUntil(cdp, "document.getElementById('page-makesite').classList.contains('active')", 3000, 'makesite active');
      await sleep(200);
      const sizes = await evaluate(cdp, `(() => {
        const height = el => el.getBoundingClientRect().height;
        const width = el => el.getBoundingClientRect().width;
        const visible = el => !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length);
        const tabButtons = [...document.querySelectorAll('#page-makesite .content-tab-btn')].filter(visible);
        const controls = [...document.querySelectorAll('#page-makesite .tab-pane.active .form-control')].filter(visible);
        const primary = [...document.querySelectorAll('#page-makesite .tab-pane.active .btn-primary')].filter(visible);
        const topButtons = [...document.querySelectorAll('#top-bar .top-bar-btn')].filter(visible);
        return {
          zoom: getComputedStyle(document.documentElement).zoom,
          scrollWidth: document.documentElement.scrollWidth,
          innerWidth: window.innerWidth,
          tabHeights: tabButtons.map(height),
          controlHeights: controls.map(height),
          controlFonts: controls.map(el => Number.parseFloat(getComputedStyle(el).fontSize)),
          primaryHeights: primary.map(height),
          topButtons: topButtons.map(el => ({ w: width(el), h: height(el) })),
        };
      })()`);
      assert.equal(sizes.zoom, '1');
      assert.ok(sizes.scrollWidth <= sizes.innerWidth + 1, 'mobile page has no horizontal overflow');
      assert.ok(sizes.tabHeights.length > 0 && sizes.tabHeights.every(h => h >= 44), 'mobile tabs are at least 44px tall');
      assert.ok(sizes.controlHeights.length > 0 && sizes.controlHeights.every(h => h >= 44), 'mobile inputs are at least 44px tall');
      assert.ok(sizes.controlFonts.every(f => f >= 16), 'mobile inputs use at least 16px text');
      assert.ok(sizes.primaryHeights.length > 0 && sizes.primaryHeights.every(h => h >= 44), 'mobile primary actions are at least 44px tall');
      assert.ok(sizes.topButtons.length > 0 && sizes.topButtons.every(b => b.w >= 24 && b.h >= 24), 'top-bar controls meet the 24px target minimum');
      await chrome.setViewport(1280, 900, { mobile: false });
    });

    await t.test('no uncaught page exceptions', async () => {
      assert.deepEqual(pageErrors, []);
    });
  } finally {
    await chrome.close();
    await mock.close();
  }
});

test('async state machine is wired in source: real res.ok checks, retry handlers, and honest offline help', () => {
  const css = fs.readFileSync(path.join(WEB, 'style.css'), 'utf8');
  const app = fs.readFileSync(path.join(WEB, 'app.js'), 'utf8');
  const features = fs.readFileSync(path.join(WEB, 'features.js'), 'utf8');
  const fx = fs.readFileSync(path.join(WEB, 'fx.js'), 'utf8');
  assert.doesNotMatch(css, /\.main-content\s*:has\(#page-help\.active\)\s*#offline-banner/,
    'offline banner must not be hidden on the Help page');
  assert.match(app, /function zmAsyncElement\(/);
  assert.match(app, /function zmTableState\(/);
  assert.match(app, /async function loadSites\(\)[\s\S]*?if \(!res\.ok\) throw new Error/);
  assert.match(app, /async function loadDNS\(\)[\s\S]*?if \(!res\.ok\) throw new Error/);
  assert.match(app, /async function loadDocker\(\)[\s\S]*?if \(!statusRes\.ok\) throw new Error/);
  assert.match(app, /async function loadDocker\(\)[\s\S]*?if \(!res\.ok\) throw new Error/);
  assert.match(features, /async function loadFeatures\(\)[\s\S]*?if \(!res\.ok\) throw new Error/);
  assert.match(features, /Could not load apps and backups/);
  const fetchStatusBody = app.slice(app.indexOf('async function fetchStatus()'), app.indexOf('// Quick service action'));
  assert.match(fetchStatusBody, /return true;/);
  assert.match(fetchStatusBody, /return false;/);
  assert.match(fx, /await window\.fetchStatus\(\)/);
  assert.doesNotMatch(fx, /setTimeout\(\(\) => \{[\s\S]{0,160}Still can/i, 'retry must await fetchStatus, not use a fixed timer');
});

test('Batch 3 async states: loading, error/retry, escaping and offline recovery (headless Chrome)', { timeout: 120000 }, async (t) => {
  if (!hasChrome) {
    t.skip('Chrome/Chromium executable not found; set CHROME_PATH to run browser tests');
    return;
  }

  const state = { status: 'ok', sites: 'error', features: 'error', containers: 'error', interfaces: 'http', upload: 'ok' };
  const mock = await startMockServer({
    routes: {
      '/api/status': () => {
        if (state.status === 'error') {
          return jsonResponse({ error: 'status unavailable' }, { status: 500, delayMs: 60 });
        }
        const data = {
          apache2: 'active', nginx: 'inactive', bind9: 'active', mariadb: 'active',
          postfix: 'active', ufw: 'active', cpu: 12.5, ram: 34.2, uptime: '1d 02h',
          docker_installed: state.status !== 'not-installed',
        };
        return jsonResponse(data, { delayMs: state.status === 'slow' ? 250 : 0 });
      },
      '/api/sites': () => {
        if (state.sites === 'error') {
          return jsonResponse({ error: 'sites unavailable' }, { status: 500, delayMs: 60 });
        }
        return jsonResponse([{
          domain: 'evil.example<img src=x onerror="window.__siteXss=1">',
          server: 'nginx',
          type: 'lemp',
          docroot: '/var/www/evil',
          enabled: true,
        }], { delayMs: state.sites === 'slow' ? 250 : 0 });
      },
      '/api/features': () => {
        if (state.features === 'error') {
          return jsonResponse({ error: 'features unavailable' }, { status: 500, delayMs: 60 });
        }
        const apps = state.features === 'hostile'
          ? [{ name: 'Evil"\' onmouseover=\'window.__confirmXss=1\'><img src=x onerror="window.__confirmXss=1">', about: 'Hostile app', installed: true, port: 8080 }]
          : [{ name: 'App<img src=x onerror="window.__appXss=1">', about: 'About this app', installed: false, port: null }];
        return jsonResponse({
          apps,
          servers: [{ name: 'srv1', port: 25565, running: true }],
          images: [['nginx:latest', 'sha256:abc', '10MB']],
          backups: ['backup-one'],
          scheduled: true,
          snapshots: ['snap-one'],
          shares: [],
        }, { delayMs: state.features === 'slow' ? 250 : 0 });
      },
      '/api/interfaces': () => {
        const delayMs = state.interfaces === 'slow' ? 250 : 0;
        if (state.interfaces === 'http') {
          return jsonResponse({ error: 'interfaces unavailable' }, { status: 500, delayMs });
        }
        if (state.interfaces === 'malformed') {
          return {
            status: 200,
            body: '{"interfaces": [',
            headers: { 'Content-Type': 'application/json; charset=utf-8' },
            delayMs,
          };
        }
        if (state.interfaces === 'shape') {
          return jsonResponse({ interfaces: [] }, { delayMs });
        }
        if (state.interfaces === 'shape-items') {
          return jsonResponse([{ address: '192.168.1.10' }], { delayMs });
        }
        if (state.interfaces === 'empty') {
          return jsonResponse([], { delayMs });
        }
        return jsonResponse([
          { name: 'eth0', address: '192.168.1.10', up: true },
          { name: 'eth1', address: '', up: false },
        ], { delayMs });
      },
      '/api/upload_site': () => {
        if (state.upload === 'error') {
          return jsonResponse({
            success: false,
            error: 'Bad <img src=x onerror="window.__uploadErrorXss=1">',
          }, { delayMs: 80 });
        }
        return jsonResponse({
          success: true,
          path: '/var/www/<img src=x onerror="window.__uploadPathXss=1">',
        }, { delayMs: 80 });
      },
      '/api/docker_containers': () => {
        if (state.containers === 'error') {
          return jsonResponse({ error: 'containers unavailable' }, { status: 500, delayMs: 60 });
        }
        return jsonResponse([{
          name: "x'); window.__containerXss=1; //",
          image: 'img:1',
          status: 'Up 2 hours',
        }], { delayMs: state.containers === 'slow' ? 250 : 0 });
      },
    },
  });
  const chrome = await launchChrome({ width: 1280, height: 900, reducedMotion: true });
  const { cdp } = chrome;
  const pageErrors = trackPageErrors(cdp);
  const base = `http://127.0.0.1:${mock.port}`;

  const resetPage = async () => {
    const loaded = cdp.waitEvent('Page.loadEventFired', 10000);
    await cdp.send('Page.navigate', { url: `${base}/index.html` });
    await loaded;
    await waitUntil(
      cdp,
      "document.readyState === 'complete' && typeof window.switchPage === 'function' && typeof window.fetchStatus === 'function'",
      8000,
      'page scripts ready',
    );
    await evaluate(cdp, "document.querySelectorAll('#zx-splash, #startup-splash').forEach(el => el.remove()); true");
    await sleep(80);
    await evaluate(cdp, "document.getElementById('toast-container').replaceChildren(); true");
  };

  try {
    await t.test('sites show loading, error/retry and escape API values', async () => {
      state.sites = 'error';
      await resetPage();
      await evaluate(cdp, "switchPage('managesites'); true");
      await waitUntil(cdp, "document.getElementById('page-managesites').classList.contains('active')", 3000, 'sites active');
      await waitUntil(cdp, "document.querySelector('#sites-tbody .async-state.is-error')", 3000, 'sites error state');
      const errorState = await evaluate(cdp, `(() => {
        const box = document.querySelector('#sites-tbody .async-state.is-error');
        return {
          text: box?.textContent || '',
          retry: box?.querySelector('button')?.textContent || '',
          empty: !!document.querySelector('#sites-tbody .empty-state'),
        };
      })()`);
      assert.match(errorState.text, /Could not load sites/i);
      assert.equal(errorState.retry, 'Retry');
      assert.equal(errorState.empty, false, 'a non-OK JSON response must not look like an empty site list');

      state.sites = 'slow';
      await evaluate(cdp, "document.querySelector('#sites-tbody .async-state button').click(); true");
      await waitUntil(cdp, "document.querySelector('#sites-tbody .async-state.is-loading')", 2000, 'sites loading state');
      const loading = await evaluate(cdp, `(() => {
        const box = document.querySelector('#sites-tbody .async-state.is-loading');
        return {
          text: box?.textContent || '',
          busy: document.getElementById('sites-tbody').getAttribute('aria-busy'),
          live: box?.getAttribute('aria-live'),
        };
      })()`);
      assert.match(loading.text, /Loading sites/i);
      assert.equal(loading.busy, 'true');
      assert.equal(loading.live, 'polite');

      await waitUntil(cdp, "document.querySelector('#sites-tbody .site-domain-link')", 3000, 'sites loaded');
      const loaded = await evaluate(cdp, `(() => ({
        rows: document.querySelectorAll('#sites-tbody tr').length,
        text: document.querySelector('#sites-tbody').textContent,
        imgs: document.querySelectorAll('#sites-tbody img').length,
        xss: window.__siteXss || 0,
        busy: document.getElementById('sites-tbody').getAttribute('aria-busy'),
        labels: [...document.querySelectorAll('#sites-tbody button')].map(b => b.getAttribute('aria-label') || ''),
      }))()`);
      assert.equal(loaded.rows, 1);
      assert.match(loaded.text, /evil\.example<img src=x/);
      assert.equal(loaded.imgs, 0, 'site data must not be parsed as HTML');
      assert.equal(loaded.xss, 0);
      assert.equal(loaded.busy, null);
      assert.ok(loaded.labels.some((label) => /Delete site evil\.example/.test(label)));
      assert.ok(loaded.labels.some((label) => /Disable site evil\.example/.test(label)));
    });

    await t.test('docker checks /api/status with honest loading, error, not-installed and retry', async () => {
      state.status = 'ok';
      state.containers = 'error';
      await resetPage();
      state.status = 'error';
      await evaluate(cdp, "switchPage('docker'); true");
      await waitUntil(cdp, "document.querySelector('#docker-status-state .async-state.is-error')", 3000, 'docker status error');

      const statusError = await evaluate(cdp, `(() => ({
        text: document.querySelector('#docker-status-state .async-state')?.textContent || '',
        installDisplay: document.getElementById('docker-install-card').style.display,
        mainDisplay: document.getElementById('docker-main-content').style.display,
        retry: document.querySelector('#docker-status-state button')?.textContent || '',
      }))()`);
      assert.match(statusError.text, /Could not check Docker status/i);
      assert.equal(statusError.retry, 'Retry');
      assert.equal(statusError.installDisplay, 'none', 'a status error must not masquerade as not installed');
      assert.equal(statusError.mainDisplay, 'none');

      state.status = 'slow';
      state.containers = 'slow';
      await evaluate(cdp, "document.querySelector('#docker-status-state button').click(); true");
      await waitUntil(cdp, "document.querySelector('#docker-status-state .async-state.is-loading')", 2000, 'docker loading state');
      assert.match(await evaluate(cdp, "document.querySelector('#docker-status-state .async-state').textContent"), /Checking Docker status/i);
      await waitUntil(cdp, "document.getElementById('docker-main-content').style.display === 'block'", 4000, 'docker main shown');
      await waitUntil(cdp, "document.querySelector('#docker-tbody tr:not(.async-state-row) button')", 4000, 'containers loaded');

      const containers = await evaluate(cdp, `(() => ({
        stateHidden: document.getElementById('docker-status-state').classList.contains('hidden'),
        rows: document.querySelectorAll('#docker-tbody tr').length,
        text: document.getElementById('docker-tbody').textContent,
        labels: [...document.querySelectorAll('#docker-tbody button')].map(b => b.getAttribute('aria-label') || ''),
        xss: window.__containerXss || 0,
      }))()`);
      assert.equal(containers.stateHidden, true);
      assert.equal(containers.rows, 1);
      assert.match(containers.text, /x'\); window\.__containerXss=1/);
      assert.equal(containers.xss, 0, 'container names must not be injected into inline JS');
      assert.ok(containers.labels.some((label) => /^Stop container /.test(label)));
      assert.ok(containers.labels.some((label) => /^Delete container /.test(label)));

      // Container list failure gets its own error/retry row.
      state.status = 'ok';
      state.containers = 'error';
      await evaluate(cdp, "loadDocker(); true");
      await waitUntil(cdp, "document.querySelector('#docker-tbody .async-state.is-error')", 3000, 'containers error state');
      assert.match(await evaluate(cdp, "document.querySelector('#docker-tbody .async-state').textContent"), /Could not load containers/i);
      state.containers = 'ok';
      await evaluate(cdp, "document.querySelector('#docker-tbody .async-state button').click(); true");
      await waitUntil(cdp, "document.querySelector('#docker-tbody tr:not(.async-state-row) button')", 3000, 'containers retry loaded');

      // A legitimate not-installed status still shows the install CTA.
      state.status = 'not-installed';
      await evaluate(cdp, "loadDocker(); true");
      await waitUntil(cdp, "document.getElementById('docker-install-card').style.display === 'block'", 3000, 'docker not installed card');
      const notInstalled = await evaluate(cdp, `({
        main: document.getElementById('docker-main-content').style.display,
        stateHidden: document.getElementById('docker-status-state').classList.contains('hidden'),
        errorState: !!document.querySelector('#docker-status-state .async-state.is-error'),
      })`);
      assert.equal(notInstalled.main, 'none');
      assert.equal(notInstalled.stateHidden, true);
      assert.equal(notInstalled.errorState, false);
    });

    await t.test('docker controls wrap at 390px without horizontal overflow', async () => {
      state.status = 'ok';
      state.containers = 'ok';
      await chrome.setViewport(390, 844, { mobile: true });
      await resetPage();
      await evaluate(cdp, "switchPage('docker'); true");
      await waitUntil(cdp, "document.getElementById('page-docker').classList.contains('active')", 3000, 'docker active');
      await waitUntil(cdp, "document.getElementById('docker-main-content').style.display === 'block'", 4000, 'docker main');
      await waitUntil(cdp, "document.querySelector('#docker-tbody tr:not(.async-state-row) button')", 4000, 'docker rows');
      await waitUntil(cdp, "document.querySelectorAll('.page-section.leaving').length === 0", 3000, 'page settled');
      await sleep(200);

      const layout = await evaluate(cdp, `(() => {
        const vw = document.documentElement.clientWidth;
        const card = document.querySelector('#tab-docker-containers > .card');
        const header = card.querySelector(':scope > div:first-child');
        const cr = card.getBoundingClientRect();
        const hr = header.getBoundingClientRect();
        return {
          vw,
          scrollWidth: document.documentElement.scrollWidth,
          card: { left: cr.left, right: cr.right, sw: card.scrollWidth, cw: card.clientWidth },
          header: {
            left: hr.left, right: hr.right, sw: header.scrollWidth, cw: header.clientWidth,
            wrap: getComputedStyle(header).flexWrap,
          },
          buttons: [...header.querySelectorAll('button')].map((button) => {
            const r = button.getBoundingClientRect();
            const cs = getComputedStyle(button);
            return {
              text: button.textContent.trim(), left: r.left, right: r.right, width: r.width,
              sw: button.scrollWidth, cw: button.clientWidth, display: cs.display,
            };
          }),
        };
      })()`);
      assert.equal(layout.vw, 390);
      assert.ok(layout.scrollWidth <= layout.vw + 1,
        `docker page must not overflow at 390px: ${layout.scrollWidth} > ${layout.vw}`);
      assert.equal(layout.header.wrap, 'wrap', 'docker card header wraps its controls');
      assert.ok(layout.card.right <= layout.vw + 1, 'docker card stays inside the viewport');
      assert.ok(layout.header.sw <= layout.header.cw + 1, 'header controls do not overflow the card');
      assert.ok(layout.buttons.length >= 2, 'Refresh and System prune remain reachable');
      for (const button of layout.buttons) {
        assert.notEqual(button.display, 'none');
        assert.ok(button.width > 0, `button remains visible: ${button.text}`);
        assert.ok(button.left >= layout.card.left - 1 && button.right <= layout.card.right + 1,
          `button stays inside the card without clipping: ${button.text}`);
        assert.ok(button.sw <= button.cw + 1, `button content is not clipped: ${button.text}`);
      }
      await chrome.setViewport(1280, 900, { mobile: false });
    });

    await t.test('features show loading, error/retry and escape API values', async () => {
      state.features = 'error';
      await resetPage();
      await evaluate(cdp, "loadFeatures(); true");
      await waitUntil(cdp, "document.querySelector('#app-grid .async-state.is-error')", 3000, 'features error state');
      const err = await evaluate(cdp, `(() => ({
        text: document.querySelector('#app-grid .async-state')?.textContent || '',
        retry: document.querySelector('#app-grid .async-state button')?.textContent || '',
        mcError: !!document.querySelector('#mc-tbody .async-state.is-error'),
        imageError: !!document.querySelector('#image-tbody .async-state.is-error'),
        backup: document.getElementById('backup-status').textContent,
        toast: [...document.querySelectorAll('#toast-container .toast.error .toast-msg')].map(e => e.textContent),
      }))()`);
      assert.match(err.text, /Could not load apps and backups/i);
      assert.equal(err.retry, 'Retry');
      assert.equal(err.mcError, true);
      assert.equal(err.imageError, true);
      assert.match(err.backup, /unavailable/i);
      assert.ok(err.toast.some((message) => /Could not load apps and backups/i.test(message)));

      state.features = 'slow';
      await evaluate(cdp, "document.querySelector('#app-grid .async-state button').click(); true");
      await waitUntil(cdp, "document.querySelector('#app-grid .async-state.is-loading')", 2000, 'features loading state');
      const loading = await evaluate(cdp, `({
        text: document.querySelector('#app-grid .async-state')?.textContent || '',
        mcBusy: document.getElementById('mc-tbody').getAttribute('aria-busy'),
        imageBusy: document.getElementById('image-tbody').getAttribute('aria-busy'),
      })`);
      assert.match(loading.text, /Loading apps and backups/i);
      assert.equal(loading.mcBusy, 'true');
      assert.equal(loading.imageBusy, 'true');

      await waitUntil(cdp, "document.querySelector('#app-grid .card')", 4000, 'features loaded');
      const loaded = await evaluate(cdp, `(() => ({
        appText: document.getElementById('app-grid').textContent,
        appImgs: document.querySelectorAll('#app-grid img').length,
        appXss: window.__appXss || 0,
        mcRows: document.querySelectorAll('#mc-tbody tr').length,
        imageRows: document.querySelectorAll('#image-tbody tr').length,
        backup: document.getElementById('backup-status').textContent,
        backupOptions: [...document.querySelectorAll('#backup-name option')].map(o => o.textContent),
        serverOptions: [...document.querySelectorAll('#field-name-6 option')].map(o => o.textContent),
        snapshotOptions: [...document.querySelectorAll('#field-id-1 option')].map(o => o.textContent),
        mcBusy: document.getElementById('mc-tbody').getAttribute('aria-busy'),
      }))()`);
      assert.match(loaded.appText, /App<img src=x/);
      assert.equal(loaded.appImgs, 0, 'feature names must not be parsed as HTML');
      assert.equal(loaded.appXss, 0);
      assert.equal(loaded.mcRows, 1);
      assert.equal(loaded.imageRows, 1);
      assert.match(loaded.backup, /Automatic backups are on\. 1 saved\./);
      assert.deepEqual(loaded.backupOptions, ['backup-one']);
      assert.deepEqual(loaded.serverOptions, ['srv1']);
      assert.deepEqual(loaded.snapshotOptions, ['snap-one']);
      assert.equal(loaded.mcBusy, null);
    });

    await t.test('network interface loading distinguishes errors, empty results and retries', async () => {
      const readState = () => evaluate(cdp, `(() => {
        const status = document.getElementById('net-iface-status');
        const show = document.getElementById('net-show-iface');
        const change = document.getElementById('net-iface');
        const dataList = document.getElementById('net-iface-list');
        return {
          state: status?.dataset.state,
          hidden: status?.classList.contains('hidden'),
          text: status?.textContent || '',
          error: !!status?.querySelector('.async-state.is-error'),
          loading: !!status?.querySelector('.async-state.is-loading'),
          retry: status?.querySelector('button')?.textContent || '',
          showOptions: [...(show?.options || [])].map(o => o.textContent),
          dataOptions: [...(dataList?.options || [])].map(o => o.textContent),
          changeValue: change?.value || '',
          imgs: status?.querySelectorAll('img').length || 0,
        };
      })()`);

      state.interfaces = 'http';
      await resetPage();
      await evaluate(cdp, "switchPage('network'); true");
      await waitUntil(cdp, "document.querySelector('#net-iface-status .async-state.is-error')", 3000, 'interface HTTP error');
      const httpError = await readState();
      assert.equal(httpError.state, 'error');
      assert.match(httpError.text, /Could not load network interfaces \(HTTP 500\)/);
      assert.equal(httpError.retry, 'Retry');
      assert.ok(httpError.showOptions.some((text) => /Interfaces unavailable/.test(text)));
      assert.ok(!httpError.showOptions.some((text) => /No interfaces detected/.test(text)),
        'a failed request must not look like successful empty discovery');
      assert.deepEqual(httpError.dataOptions, []);

      state.interfaces = 'slow';
      mock.clearRequests();
      await evaluate(cdp, "document.querySelector('#net-iface-status button').click(); true");
      await waitUntil(cdp, "document.querySelector('#net-iface-status .async-state.is-loading')", 2000, 'interface loading state');
      const loading = await readState();
      assert.equal(loading.state, 'loading');
      assert.match(loading.text, /Loading network interfaces…/);
      assert.ok(loading.showOptions.some((text) => /Loading interfaces…/.test(text)));
      await waitUntil(cdp, "document.getElementById('net-iface-status').dataset.state === 'success'", 3000, 'interface retry success');
      const loaded = await readState();
      assert.equal(loaded.hidden, true);
      assert.deepEqual(loaded.showOptions, ['All interfaces', 'eth0 · 192.168.1.10', 'eth1 (down)']);
      assert.deepEqual(loaded.dataOptions, ['eth0 · 192.168.1.10', 'eth1 (down)']);
      assert.equal(mock.requests.filter((r) => r.path === '/api/interfaces').length, 1, 'retry issued exactly one request');

      state.interfaces = 'empty';
      await evaluate(cdp, "loadInterfaces(); true");
      await waitUntil(cdp, "document.getElementById('net-iface-status').dataset.state === 'empty'", 3000, 'interface empty state');
      const empty = await readState();
      assert.match(empty.text, /No interfaces detected/);
      assert.equal(empty.error, false);
      assert.deepEqual(empty.showOptions, ['All interfaces']);
      assert.deepEqual(empty.dataOptions, []);

      state.interfaces = 'malformed';
      await evaluate(cdp, "loadInterfaces(); true");
      await waitUntil(cdp, "document.getElementById('net-iface-status').dataset.state === 'error'", 3000, 'interface malformed JSON');
      const malformed = await readState();
      assert.match(malformed.text, /malformed JSON/);
      assert.ok(!malformed.showOptions.some((text) => /No interfaces detected/.test(text)));

      state.interfaces = 'shape';
      await evaluate(cdp, "loadInterfaces(); true");
      await waitUntil(cdp, "document.getElementById('net-iface-status').dataset.state === 'error'", 3000, 'interface invalid shape');
      const shape = await readState();
      assert.match(shape.text, /unexpected response/);
      assert.ok(!shape.showOptions.some((text) => /No interfaces detected/.test(text)));

      state.interfaces = 'shape-items';
      await evaluate(cdp, "loadInterfaces(); true");
      await waitUntil(cdp, "document.getElementById('net-iface-status').dataset.state === 'error'", 3000, 'interface invalid item shape');
      const itemShape = await readState();
      assert.match(itemShape.text, /unexpected response/);
      assert.ok(!itemShape.showOptions.some((text) => /No interfaces detected/.test(text)));

      await evaluate(cdp, `(() => {
        window.__realFetch = window.fetch;
        window.fetch = (url, ...rest) => String(url).includes('/api/interfaces')
          ? Promise.reject(new TypeError('Failed to fetch'))
          : window.__realFetch(url, ...rest);
        return loadInterfaces();
      })()`);
      await waitUntil(cdp, "document.getElementById('net-iface-status').dataset.state === 'error'", 3000, 'interface network failure');
      const networkFailure = await readState();
      assert.match(networkFailure.text, /Check the server connection and try again/);
      assert.equal(networkFailure.retry, 'Retry');
      assert.ok(!networkFailure.showOptions.some((text) => /No interfaces detected/.test(text)));
      await evaluate(cdp, "window.fetch = window.__realFetch; delete window.__realFetch; true");

      state.interfaces = 'ok';
      await evaluate(cdp, "loadInterfaces(); true");
      await waitUntil(cdp, "document.getElementById('net-iface-status').dataset.state === 'success'", 3000, 'interface recovery');
      const recovered = await readState();
      assert.equal(recovered.hidden, true);
      assert.equal(recovered.imgs, 0);
      assert.ok(recovered.showOptions.includes('eth0 · 192.168.1.10'));
      assert.ok(recovered.dataOptions.includes('eth0 · 192.168.1.10'));
    });

    await t.test('features confirmations show the question and escape hostile API names', async () => {
      const hostileName = 'Evil"\' onmouseover=\'window.__confirmXss=1\'><img src=x onerror="window.__confirmXss=1">';
      state.features = 'hostile';
      await resetPage();
      await evaluate(cdp, "switchPage('server'); loadFeatures(); true");
      await waitUntil(cdp, "document.querySelector('#app-grid button[data-action=\"app_remove\"]')", 3000, 'hostile feature action');
      const rendered = await evaluate(cdp, `({
        imgs: document.querySelectorAll('#app-grid img').length,
        xss: window.__confirmXss || 0,
        text: document.getElementById('app-grid').textContent,
      })`);
      assert.equal(rendered.imgs, 0, 'feature names must render as literal text');
      assert.equal(rendered.xss, 0);
      assert.ok(rendered.text.includes(hostileName), 'hostile feature name is shown literally in the card');

      await evaluate(cdp, "document.querySelector('#app-grid button[data-action=\"app_remove\"]').click(); true");
      await waitUntil(cdp, "document.getElementById('dialog-overlay').classList.contains('open')", 3000, 'feature confirm open');
      const dialog = await evaluate(cdp, `(() => {
        const msg = document.getElementById('dialog-msg');
        return {
          title: document.getElementById('dialog-title').textContent,
          msg: msg.textContent,
          imgs: msg.querySelectorAll('img, svg, script').length,
          xss: window.__confirmXss || 0,
        };
      })()`);
      assert.equal(dialog.title, 'Confirm action');
      assert.equal(dialog.imgs, 0);
      assert.equal(dialog.xss, 0);
      assert.ok(dialog.msg.includes(`Remove ${hostileName}? Its data is kept.`),
        'confirmation shows the escaped question including quotes and event-handler text');
      assert.ok(dialog.msg.includes('onmouseover=') && dialog.msg.includes('onerror='),
        'event-handler attributes render as literal text');
      assert.doesNotMatch(dialog.msg, /undefined/);
      await evaluate(cdp, "document.getElementById('dialog-cancel-btn').click(); true");
      await waitUntil(cdp, "!document.getElementById('dialog-overlay').classList.contains('open')", 3000, 'feature confirm closed');
    });

    await t.test('upload drop zone renders filenames and server results as literal text', async () => {
      const drop = (fileName) => evaluate(cdp, `(() => {
        const dz = document.getElementById('lemp-dropzone');
        const dt = new DataTransfer();
        dt.items.add(new File(['zip'], ${JSON.stringify(fileName)}, { type: 'application/zip' }));
        dz.dispatchEvent(new DragEvent('drop', { bubbles: true, cancelable: true, dataTransfer: dt }));
        return true;
      })()`);

      state.upload = 'ok';
      await resetPage();
      await drop('<img src=x onerror="window.__fileNameXss=1">.zip');
      await waitUntil(cdp, "document.getElementById('lemp-dropzone').textContent.includes('Uploading')", 1500, 'uploading state');
      const uploading = await evaluate(cdp, `(() => {
        const dz = document.getElementById('lemp-dropzone');
        return {
          text: dz.textContent,
          imgs: dz.querySelectorAll('img').length,
          xss: window.__fileNameXss || 0,
        };
      })()`);
      assert.match(uploading.text, /<img src=x onerror="window\.__fileNameXss=1">\.zip/);
      assert.equal(uploading.imgs, 0);
      assert.equal(uploading.xss, 0);

      await waitUntil(cdp, "document.getElementById('lemp-dropzone').textContent.includes('Uploaded successfully')", 3000, 'upload success');
      const uploaded = await evaluate(cdp, `(() => {
        const dz = document.getElementById('lemp-dropzone');
        return {
          text: dz.textContent,
          imgs: dz.querySelectorAll('img').length,
          pathXss: window.__uploadPathXss || 0,
          pathValue: document.getElementById('lemp-sitepath-input').value,
        };
      })()`);
      assert.match(uploaded.text, /\/var\/www\/<img src=x onerror="window\.__uploadPathXss=1">/);
      assert.equal(uploaded.imgs, 0);
      assert.equal(uploaded.pathXss, 0);
      assert.equal(uploaded.pathValue, '/var/www/<img src=x onerror="window.__uploadPathXss=1">');

      state.upload = 'error';
      await drop('<img src=x onerror="window.__fileNameXss=1">.zip');
      await waitUntil(cdp, "document.getElementById('lemp-dropzone').textContent.includes('Upload failed')", 3000, 'upload failure');
      const failed = await evaluate(cdp, `(() => {
        const dz = document.getElementById('lemp-dropzone');
        return {
          text: dz.textContent,
          imgs: dz.querySelectorAll('img').length,
          xss: window.__fileNameXss || 0,
          errorXss: window.__uploadErrorXss || 0,
        };
      })()`);
      assert.match(failed.text, /Upload failed: Bad <img src=x onerror="window\.__uploadErrorXss=1">/);
      assert.equal(failed.imgs, 0);
      assert.equal(failed.xss, 0);
      assert.equal(failed.errorXss, 0);
    });

    await t.test('offline banner stays honest on Help and retry awaits fetchStatus before recovering', async () => {
      state.status = 'ok';
      await resetPage();
      await evaluate(cdp, "switchPage('help'); true");
      await waitUntil(cdp, "document.getElementById('page-help').classList.contains('active')", 3000, 'help active');

      state.status = 'error';
      const firstResult = await evaluate(cdp, "window.fetchStatus()");
      assert.equal(firstResult, false, 'fetchStatus reports a failed status check');
      const offline = await evaluate(cdp, `(() => {
        const banner = document.getElementById('offline-banner');
        const apache = document.getElementById('apache2-val');
        const topbar = document.getElementById('tb-apache2');
        return {
          hidden: banner.classList.contains('hidden'),
          display: getComputedStyle(banner).display,
          page: document.getElementById('page-help').classList.contains('active'),
          apacheText: apache.textContent,
          topbarLabel: topbar.getAttribute('aria-label') || '',
        };
      })()`);
      assert.equal(offline.page, true);
      assert.equal(offline.hidden, false, 'offline banner must show on Help too');
      assert.notEqual(offline.display, 'none');
      assert.match(offline.apacheText, /Offline/);
      assert.match(offline.topbarLabel, /offline/i);

      // Retry while still offline: the button stays busy until the awaited check finishes.
      state.status = 'error';
      await evaluate(cdp, "window.__retryClickAt = performance.now(); document.getElementById('offline-retry').click(); true");
      await waitUntil(cdp, "document.getElementById('offline-retry').classList.contains('is-busy')", 1000, 'retry busy state');
      const busy = await evaluate(cdp, `(() => {
        const btn = document.getElementById('offline-retry');
        return { busy: btn.classList.contains('is-busy'), disabled: btn.disabled, ariaBusy: btn.getAttribute('aria-busy') };
      })()`);
      assert.deepEqual(busy, { busy: true, disabled: true, ariaBusy: 'true' });
      await waitUntil(cdp, "!document.getElementById('offline-retry').classList.contains('is-busy')", 3000, 'retry failed finishes');
      await waitUntil(cdp, "[...document.querySelectorAll('#toast-container .toast.error .toast-msg')].some(e => /Still can.t reach the server/i.test(e.textContent))", 3000, 'still offline toast');
      assert.equal(await evaluate(cdp, "!document.getElementById('offline-banner').classList.contains('hidden')"), true);

      // Retry recovers: resolves as soon as fetchStatus finishes (no fixed 1500ms timer).
      state.status = 'slow';
      await evaluate(cdp, "document.getElementById('offline-retry').click(); true");
      await waitUntil(cdp, "!document.getElementById('offline-banner').classList.contains('hidden') === false", 1200, 'recovered quickly');
      await waitUntil(cdp, "!document.getElementById('offline-retry').classList.contains('is-busy')", 900, 'retry busy cleared quickly');
      const recovered = await evaluate(cdp, `(() => ({
        bannerHidden: document.getElementById('offline-banner').classList.contains('hidden'),
        toast: [...document.querySelectorAll('#toast-container .toast.success .toast-msg')].map(e => e.textContent),
        disabled: document.getElementById('offline-retry').disabled,
      }))()`);
      assert.equal(recovered.bannerHidden, true);
      assert.ok(recovered.toast.some((message) => /Reconnected to server/i.test(message)));
      assert.equal(recovered.disabled, false);
    });

    await t.test('no uncaught page exceptions', async () => {
      assert.deepEqual(pageErrors, []);
    });
  } finally {
    await chrome.close();
    await mock.close();
  }
});
