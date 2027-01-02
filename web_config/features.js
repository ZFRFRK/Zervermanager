/* App Store, images, backups, certificates and server care.
   Uses the existing form handler, dialogs and classes from app.js. */
const ZM_FEATURES_URL = '/api/features';

async function zmFeature(event, terminalId, question) {
    event.preventDefault();
    const form = event.target;
    if (question && await showConfirm('Confirm action', zmText(question)) !== true) return;
    const button = form.querySelector('button[type="submit"]');
    button.disabled = true;     // long installs must not be started twice
    try {
        await submitApiForm({ preventDefault() {}, target: form }, ZM_FEATURES_URL, terminalId);
    } finally {
        button.disabled = false;
    }
    loadFeatures();
}

function zmAttr(text) {
    return escapeHtml(String(text)).replace(/"/g, '&quot;');
}

function zmForm(action, fields, label, options = {}) {
    const hidden = Object.entries({ action, ...options.values })
        .map(([k, v]) => `<input type="hidden" name="${k}" value="${zmAttr(v)}">`).join('');
    const question = options.confirm ? ` data-confirm="${zmAttr(options.confirm)}"` : '';
    return `<form onsubmit="zmFeature(event, 'term-docker-main', this.dataset.confirm)"${question}>` +
        `${hidden}${fields}<div class="btn-row"><button type="submit" class="${options.button || 'btn-sm'}">${label}</button></div></form>`;
}

let zmInputCount = 0;
function zmInput(name, label, placeholder, required) {
    const id = `zm-input-${++zmInputCount}`;
    return `<div class="form-group"><label for="${id}">${label}</label><input type="text" class="form-control" id="${id}" name="${name}"` +
        ` placeholder="${zmAttr(placeholder)}"${required ? ' required' : ''}></div>`;
}

/* Buttons on rows and cards share one hidden form, so each action is a single button. */
function zmButton(action, label, values, confirm) {
    return `<button type="button" class="btn-sm" data-action="${action}" data-values="${zmAttr(JSON.stringify(values))}"` +
        `${confirm ? ` data-confirm="${zmAttr(confirm)}"` : ''}>${label}</button>`;
}

async function zmRun(button) {
    if (button.dataset.confirm && await showConfirm('Confirm action', zmText(button.dataset.confirm)) !== true) return;
    const form = document.createElement('form');
    const values = { action: button.dataset.action, ...JSON.parse(button.dataset.values) };
    Object.entries(values).forEach(([name, value]) => {
        const input = document.createElement('input');
        Object.assign(input, { type: 'hidden', name, value });
        form.appendChild(input);
    });
    const submit = document.createElement('button');
    submit.type = 'submit';
    form.appendChild(submit);
    form.style.display = 'none';
    document.body.appendChild(form);
    button.disabled = true;
    try {
        await submitApiForm({ preventDefault() {}, target: form }, ZM_FEATURES_URL, 'term-docker-main');
    } finally {
        form.remove();
        button.disabled = false;
    }
    loadFeatures();
}

const ZM_ROW = 'display:flex; gap:8px; flex-wrap:wrap;';

function zmAppCard(app) {
    const values = { name: app.name };
    let body = zmForm('app_install', '', 'Install', { values, button: 'btn btn-primary' });
    if (app.installed) {
        body = `<div style="${ZM_ROW}">` +
            zmButton('app_update', 'Update', values) +
            zmButton('app_logs', 'Logs', values) +
            zmButton('app_backup', 'Back up', values, `Stop ${app.name} briefly and back up its data?`) +
            zmButton('app_remove', 'Remove', values, `Remove ${app.name}? Its data is kept.`) + '</div>' +
            (app.port ? '<details style="margin-top:12px;"><summary style="cursor:pointer;">Publish on a domain</summary>' +
                zmForm('app_publish',
                    zmInput('domain', 'Domain', 'app.example.com', true) +
                    zmInput('email', 'Email for HTTPS', 'leave blank for HTTP', false),
                    'Publish', { values }) + '</details>' : '');
    }
    return `<div class="card" style="margin-bottom:0;"><h3>${escapeHtml(app.name)}${app.installed ? ' <span class="badge active">Installed</span>' : ''}</h3>` +
        `<p style="color:var(--text-muted); font-family:var(--font-ui);">${escapeHtml(app.about)}</p>${body}</div>`;
}

function zmServerRow(server) {
    const values = { name: server.name };
    const power = action => ({ ...values, do: action });
    return `<tr><td>${escapeHtml(server.name)}</td><td>${escapeHtml(server.port)}</td>` +
        `<td><span class="badge${server.running ? ' active' : ''}">${server.running ? 'Running' : 'Stopped'}</span></td>` +
        `<td><div style="${ZM_ROW}">` +
        (server.running
            ? zmButton('mc_power', 'Stop', power('stop')) + zmButton('mc_power', 'Restart', power('restart'))
            : zmButton('mc_power', 'Start', power('start'))) +
        zmButton('mc_logs', 'Logs', values) +
        zmButton('mc_backup', 'Back up', values, `Stop ${server.name} briefly and back up its world?`) +
        zmButton('mc_remove', 'Remove', values, `Remove ${server.name}? The world is kept.`) +
        '</div></td></tr>';
}

function zmImageRow([image, id, size]) {
    const target = image.startsWith('<none>') ? id : image;
    return `<tr><td>${escapeHtml(image)}</td><td>${escapeHtml(size)}</td><td>` +
        zmForm('image_remove', '', 'Remove', { values: { image: target }, confirm: `Remove image ${target}?` }) + '</td></tr>';
}

async function loadFeatures() {
    const appGrid = document.getElementById('app-grid');
    const tables = [['mc-tbody', 4], ['image-tbody', 3]].map(([id, cols]) => [document.getElementById(id), cols]);
    const backup = document.getElementById('backup-status');
    // A refresh keeps what is on screen; only the first load or a retry shows progress.
    if (!appGrid.querySelector('.card')) {
        zmAsyncState(appGrid, 'loading', 'Loading apps and backups…');
        tables.forEach(([body, cols]) => zmTableState(body, cols, 'loading', 'Loading…'));
    }
    let data;
    try {
        data = await zmGetJson(ZM_FEATURES_URL, d => d && ['apps', 'servers', 'images', 'backups'].every(k => Array.isArray(d[k])));
    } catch (e) {
        zmAsyncState(appGrid, 'error', 'Could not load apps and backups.', loadFeatures);
        tables.forEach(([body, cols]) => zmTableState(body, cols, 'error', 'Unavailable.'));
        backup.textContent = 'Backup status unavailable.';
        showToast('Could not load apps and backups.', 'error');
        return;
    }
    tables.forEach(([body]) => body.removeAttribute('aria-busy'));
    const firstRender = !appGrid.querySelector('.card');
    appGrid.innerHTML = data.apps.map(zmAppCard).join('');
    if (firstRender) zmStagger(appGrid.children);
    document.getElementById('mc-tbody').innerHTML = data.servers.length
        ? data.servers.map(zmServerRow).join('')
        : '<tr><td colspan="4" class="text-center">No servers yet. Create one below.</td></tr>';
    document.getElementById('mc-console').style.display = data.servers.length ? 'flex' : 'none';
    data.servers = data.servers.map(s => s.name);
    document.querySelectorAll('[data-options]').forEach(list => {
        const chosen = list.value;
        list.innerHTML = data[list.dataset.options].map(n => `<option>${escapeHtml(n)}</option>`).join('');
        if (chosen && data[list.dataset.options].includes(chosen)) list.value = chosen;
    });
    document.getElementById('image-tbody').innerHTML = data.images.length
        ? data.images.map(zmImageRow).join('')
        : '<tr><td colspan="3" class="text-center">No images found.</td></tr>';
    document.getElementById('backup-status').textContent =
        `Automatic backups are ${data.scheduled ? 'on' : 'off'}. ${data.backups.length} saved.`;
    document.getElementById('backup-name').innerHTML =
        data.backups.map(n => `<option>${escapeHtml(n)}</option>`).join('');
}

/* Cards rise in one after another, once. Skipped if the user prefers less motion. */
function zmStagger(elements) {
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    Array.from(elements).forEach((el, i) => el.animate(
        [{ opacity: 0, transform: 'translateY(8px)' }, { opacity: 1, transform: 'none' }],
        { duration: 240, delay: i * 40, easing: 'ease-out', fill: 'backwards' }));
}

/* Fill the network form with the interfaces the server actually has. */
/* Loading and error line for a panel, with an optional retry button. */
function zmAsyncState(box, state, message, retry) {
    box.dataset.state = state;
    box.classList.toggle('hidden', state === 'success');
    box.textContent = '';
    if (state === 'success') return;
    const line = document.createElement('div');
    line.className = `async-state is-${state}`;
    line.setAttribute('role', state === 'error' ? 'alert' : 'status');
    line.setAttribute('aria-live', state === 'error' ? 'assertive' : 'polite');
    line.append(message);
    if (retry) {
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'btn';
        button.textContent = 'Retry';
        button.addEventListener('click', retry);
        line.append(button);
    }
    box.append(line);
}

function setInterfaceOptions(list, showFirst) {
    const options = list.map(i => `<option value="${zmAttr(i.name)}">${escapeHtml(i.name)}` +
        `${i.address ? ' · ' + escapeHtml(i.address) : ''}${i.up ? '' : ' (down)'}</option>`).join('');
    const show = document.getElementById('net-show-iface');
    const previous = show.value;
    show.innerHTML = `<option value="">${showFirst}</option>` + options;
    if (list.some(i => i.name === previous)) show.value = previous;
    // The change field accepts typing, so only its suggestions are replaced.
    document.getElementById('net-iface-list').innerHTML = options;
}

let interfaceRequest = false;
async function loadInterfaces() {
    const status = document.getElementById('net-iface-status');
    if (!status || interfaceRequest) return;
    interfaceRequest = true;
    // A refresh after success stays quiet so an open list is not replaced.
    if (status.dataset.state !== 'success') {
        zmAsyncState(status, 'loading', 'Loading network interfaces…');
        setInterfaceOptions([], 'Loading interfaces…');
    }
    try {
        const res = await fetch('/api/interfaces');
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        let list;
        try { list = await res.json(); } catch (e) { throw new Error('malformed JSON'); }
        if (!Array.isArray(list) || !list.every(i => i && typeof i.name === 'string' && i.name)) throw new Error('unexpected response');
        setInterfaceOptions(list, 'All interfaces');
        zmAsyncState(status, 'success');
        if (!list.length) zmAsyncState(status, 'empty', 'No interfaces detected.', loadInterfaces);
    } catch (err) {
        setInterfaceOptions([], 'Interfaces unavailable (showing all)');
        // fetch() rejects with TypeError when the server cannot be reached.
        const reason = err instanceof TypeError ? '. Check the server connection and try again.' : ` (${err.message})`;
        zmAsyncState(status, 'error', `Could not load network interfaces${reason}`, loadInterfaces);
    } finally {
        interfaceRequest = false;
    }
}

document.addEventListener('DOMContentLoaded', () => {
    loadInterfaces();
    // refresh when the list is opened, so a newly added card appears
    ['net-iface', 'net-show-iface'].forEach(id => document.getElementById(id)?.addEventListener('focus', loadInterfaces));
    document.addEventListener('click', event => {
        const button = event.target.closest('button[data-action]');
        if (button) zmRun(button);
    });
    document.querySelectorAll('[data-tab="apps"], [data-tab="images"], [data-tab="backups"], [data-tab="recovery"], [data-tab="storage"], [data-tab="minecraft"]')
        .forEach(tab => tab.addEventListener('click', loadFeatures));
});
