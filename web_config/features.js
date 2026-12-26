/* App Store, images, backups, certificates and server care.
   Uses the existing form handler, dialogs and classes from app.js. */
const ZM_FEATURES_URL = '/api/features';

async function zmFeature(event, terminalId, question) {
    event.preventDefault();
    const form = event.target;
    if (question && await showConfirm(question) !== true) return;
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

function zmInput(name, label, placeholder, required) {
    return `<div class="form-group"><label>${label}</label><input type="text" class="form-control" name="${name}"` +
        ` placeholder="${zmAttr(placeholder)}"${required ? ' required' : ''}></div>`;
}

function zmAppCard(app) {
    const values = { name: app.name };
    let body;
    if (!app.installed) {
        body = zmForm('app_install', '', 'Install', { values, button: 'btn btn-primary' });
    } else {
        body = zmForm('app_update', '', 'Update', { values }) +
            zmForm('app_logs', '', 'Logs', { values }) +
            zmForm('app_backup', '', 'Back up data', { values, confirm: `Stop ${app.name} briefly and back up its data?` }) +
            (app.port ? zmForm('app_publish',
                zmInput('domain', 'Domain', 'app.example.com', true) +
                zmInput('email', 'Email for HTTPS <span class="label-hint">— optional</span>', 'you@example.com', false),
                'Publish', { values }) : '') +
            zmForm('app_remove',
                '<div class="form-group"><label class="checkbox-label"><input type="checkbox" name="delete_data"> Also delete its data</label></div>',
                'Remove', { values, confirm: `Remove ${app.name}?` });
    }
    return `<div class="card" style="margin-bottom:0;"><h3>${escapeHtml(app.name)}${app.installed ? ' <span class="badge active">Installed</span>' : ''}</h3>` +
        `<p style="color:var(--text-muted); font-family:var(--font-ui);">${escapeHtml(app.about)}</p>${body}</div>`;
}

function zmImageRow([image, id, size]) {
    const target = image.startsWith('<none>') ? id : image;
    return `<tr><td>${escapeHtml(image)}</td><td>${escapeHtml(size)}</td><td>` +
        zmForm('image_remove', '', 'Remove', { values: { image: target }, confirm: `Remove image ${target}?` }) + '</td></tr>';
}

async function loadFeatures() {
    let data;
    try {
        data = await (await fetch(ZM_FEATURES_URL)).json();
    } catch (e) {
        showToast('Could not load apps and backups.', 'error');
        return;
    }
    const appGrid = document.getElementById('app-grid');
    const firstRender = !appGrid.children.length;
    appGrid.innerHTML = data.apps.map(zmAppCard).join('');
    if (firstRender) zmStagger(appGrid.children);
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

document.addEventListener('DOMContentLoaded', () => {
    document.querySelectorAll('[data-tab="apps"], [data-tab="images"], [data-tab="backups"], [data-tab="recovery"], [data-tab="storage"], [data-tab="minecraft"]')
        .forEach(tab => tab.addEventListener('click', loadFeatures));
});
