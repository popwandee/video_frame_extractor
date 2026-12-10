// Video Frame Extractor - frontend

const $ = (id) => document.getElementById(id);
let busy = false;
let jobId = null;  // preview waiting for a decision
let previousTab = 'home';

const METHOD_NOTES = {
    objects: 'Follows each car and airplane and saves only its best frame: whole, sharp and large. For an airplane the sharpest end counts too, so the tail number is as legible as possible.',
    plate: 'Follows each plate and saves only the clearest frame of it, with boxes around plates (red) and vehicles (green), in a separate folder.',
};

function chosenMethod() {
    const radio = document.querySelector('input[name="method"]:checked');
    return radio ? radio.value : 'objects';
}

function options() {
    const method = chosenMethod();
    const classes = [];
    if ($('detect-cars').checked) classes.push('car');
    if ($('detect-airplanes').checked) classes.push('airplane');
    return {
        method,
        classes: method === 'plate' ? '' : classes.join(','),
        format: $('format-select').value,
        quality: $('quality-input').value,
    };
}

async function submit(path, init, message) {
    if (busy) return;
    if (chosenMethod() === 'objects' && !options().classes) return showError('Tick Cars, Airplanes or both.');
    if (jobId && !confirm('Erase the frames you have not saved yet?')) return;

    busy = true;
    showTab('results');
    await discardPreview();
    clearResults();
    $('progress-text').textContent = message;
    $('results-section').classList.remove('hidden');
    $('processing-status').classList.remove('hidden');
    try {
        const response = await fetch(path, init);
        const body = await response.json().catch(() => ({}));
        if (response.status === 401) return location.assign('/login');
        if (!response.ok) throw new Error(body.error || `Request failed (HTTP ${response.status}).`);
        displayResults(body);
    } catch (error) {
        $('results-section').classList.add('hidden');
        showError(error.message);
        showTab(previousTab);
    } finally {
        $('processing-status').classList.add('hidden');
        busy = false;
    }
}

function uploadFile(file) {
    if (!file) return;
    if (file.size > 500 * 1024 * 1024) return showError('File is too large (max 500MB).');
    const form = new FormData();
    form.append('video', file);
    Object.entries(options()).forEach(([key, value]) => form.append(key, value));
    submit('/upload', { method: 'POST', body: form }, `Processing ${file.name}...`);
    $('video-input').value = '';
}

function processUrl() {
    const url = $('video-url').value.trim();
    if (!url) return showError('Please enter a video URL.');
    submit('/process-url', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ url, ...options() }),
    }, 'Downloading and processing...');
}

function element(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text) node.textContent = text;
    return node;
}

function frameCard(frame, isBest, grouped) {
    const card = element('div', 'frame-card');
    const choose = element('label', 'frame-choose');
    const box = element('input', 'frame-select');
    box.type = 'checkbox';
    box.value = frame.name;
    const image = element('img', 'frame-image');
    image.src = frame.url;
    image.alt = `Frame ${frame.frame_number}`;
    image.loading = 'lazy';
    choose.append(box, image);
    if (grouped && isBest) choose.append(element('span', 'best-badge', '★ Best'));

    const info = element('div', 'frame-info');
    info.append(element('div', 'frame-number',
        `Frame #${frame.frame_number} · ${frame.timestamp.toFixed(2)}s`));
    const badges = element('div', 'frame-classes');
    frame.detected_classes.forEach((name) => badges.append(element('span', 'class-badge', name)));
    if (frame.track_ids && frame.track_ids.length) {
        badges.append(element('span', 'class-badge',
            `track ${frame.track_ids.map((id) => '#' + id).join(' ')} · clarity ${frame.clarity}`));
    }
    const view = element('a', '', 'View full size');
    view.href = frame.url;
    view.target = '_blank';
    info.append(badges, view);
    card.append(choose, info);
    return card;
}

function selectGroupBest(section, bestName) {
    section.querySelectorAll('.frame-select').forEach((box) => { box.checked = box.value === bestName; });
    updateSelection();
}

function selectBestOfEach() {
    document.querySelectorAll('.frame-group').forEach((section) => {
        const best = section.querySelector('.best-badge');
        const target = best ? best.parentElement.querySelector('.frame-select')
                            : section.querySelector('.frame-select');
        section.querySelectorAll('.frame-select').forEach((box) => { box.checked = box === target; });
    });
    updateSelection();
}

function displayResults(data) {
    $('result-count').textContent = data.results_count + (data.truncated ? '+ (limit reached)' : '');
    if (!data.results_count) {
        showError('No frames with the selected objects were found.');
        $('results-section').classList.add('hidden');
        showTab(previousTab);
        return;
    }
    jobId = data.job_id;
    const byName = new Map(data.results.map((frame) => [frame.name, frame]));
    const groups = data.groups && data.groups.length ? data.groups : data.results.map((frame, i) => (
        { id: i + 1, best: frame.name, frames: [frame.name], start: frame.timestamp, end: frame.timestamp }));
    groups.forEach((group) => {
        const section = element('section', 'frame-group');
        section.dataset.group = group.id;
        const head = element('div', 'group-head');
        const range = group.frames.length > 1
            ? `${group.start.toFixed(1)}s – ${group.end.toFixed(1)}s` : `${group.start.toFixed(1)}s`;
        head.append(element('strong', '', `Group ${group.id}`),
            element('span', '', `${group.frames.length} similar frame${group.frames.length > 1 ? 's' : ''} · ${range}`));
        if (group.frames.length > 1) {
            const best = element('button', 'btn-secondary', 'Keep best only');
            best.type = 'button';
            best.addEventListener('click', () => selectGroupBest(section, group.best));
            head.append(best);
        }
        const grid = element('div', 'group-frames');
        group.frames.forEach((name) => grid.append(frameCard(byName.get(name), name === group.best, group.frames.length > 1)));
        section.append(head, grid);
        $('frames-container').append(section);
    });
    selectBestOfEach();
    $('expiry-minutes').textContent = data.expires_in_minutes;
    ['selection-bar', 'frames-container'].forEach((id) => $(id).classList.remove('hidden'));
    updateSelection();
}

function selectedFiles() {
    return [...document.querySelectorAll('.frame-select:checked')].map((box) => box.value);
}

function updateSelection() {
    document.querySelectorAll('.frame-select').forEach((box) => {
        box.closest('.frame-card').classList.toggle('selected', box.checked);
    });
    const count = selectedFiles().length;
    $('selection-info').textContent = `${count} selected`;
    $('save-btn').disabled = count === 0;
}

function selectAll(checked) {
    document.querySelectorAll('.frame-select').forEach((box) => { box.checked = checked; });
    updateSelection();
}

async function saveSelected() {
    const files = selectedFiles();
    const total = document.querySelectorAll('.frame-select').length;
    if (!jobId || !files.length || busy) return;
    if (files.length < total && !confirm(`Keep ${files.length} and permanently erase ${total - files.length}?`)) return;

    busy = true;
    $('error-section').classList.add('hidden');
    try {
        const response = await fetch(`/jobs/${jobId}/keep`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ files }),
        });
        const body = await response.json().catch(() => ({}));
        if (response.status === 401) return location.assign('/login');
        if (!response.ok) throw new Error(body.error || `Request failed (HTTP ${response.status}).`);
        jobId = null;
        hidePreview();
        $('download-again').href = body.download_url;
        $('saved-message').classList.remove('hidden');
        window.location.assign(body.download_url);
    } catch (error) {
        showError(error.message);
    } finally {
        busy = false;
    }
}

async function discardPreview() {
    if (!jobId) return;
    // if this fails the server erases the preview when it expires
    await fetch(`/jobs/${jobId}/discard`, { method: 'POST' }).catch(() => {});
    jobId = null;
}

function hidePreview() {
    $('frames-container').replaceChildren();
    ['selection-bar', 'frames-container'].forEach((id) => $(id).classList.add('hidden'));
}

function clearResults() {
    hidePreview();
    $('result-count').textContent = '0';
    ['results-section', 'saved-message', 'error-section'].forEach((id) => $(id).classList.add('hidden'));
}

function showError(message) {
    document.querySelector('.error-text').textContent = `⚠️ ${message}`;
    $('error-section').classList.remove('hidden');
}

$('video-input').addEventListener('change', (e) => uploadFile(e.target.files[0]));
['dragenter', 'dragover', 'dragleave', 'drop'].forEach((name) => {
    $('drop-zone').addEventListener(name, (e) => {
        e.preventDefault();
        $('drop-zone').classList.toggle('dragover', name === 'dragenter' || name === 'dragover');
        if (name === 'drop') uploadFile(e.dataTransfer.files[0]);
    });
});

$('frames-container').addEventListener('change', updateSelection);
$('select-all-btn').addEventListener('click', () => selectAll(true));
$('select-none-btn').addEventListener('click', () => selectAll(false));
$('select-best-btn').addEventListener('click', selectBestOfEach);
$('save-btn').addEventListener('click', saveSelected);
$('discard-btn').addEventListener('click', async () => {
    if (busy || !confirm('Permanently erase all of these frames?')) return;
    await discardPreview();
    clearResults();
});
window.addEventListener('beforeunload', (e) => { if (jobId) e.preventDefault(); });


// ---- Tabs ----
const TABS = ['home', 'url', 'results', 'saved', 'settings'];
let currentTab = 'home';

function showTab(name, updateHash = true) {
    if (!TABS.includes(name)) name = 'home';
    if (currentTab !== 'results' && currentTab !== name) previousTab = currentTab;
    currentTab = name;
    TABS.forEach((tab) => {
        const active = tab === name;
        $(`tab-${tab}`).classList.toggle('active', active);
        const button = $(`tab-btn-${tab}`);
        button.classList.toggle('active', active);
        button.setAttribute('aria-selected', active);
        button.tabIndex = active ? 0 : -1;
    });
    if (name === 'saved') loadLibrary();
    if (updateHash && location.hash !== `#${name}`) history.replaceState(null, '', `#${name}`);
}

function showSubtab(name) {
    document.querySelectorAll('.subtab-panel').forEach((panel) => {
        panel.classList.toggle('active', panel.id === `subtab-${name}`);
    });
    document.querySelectorAll('.subtab-btn').forEach((button) => {
        const active = button.dataset.subtab === name;
        button.classList.toggle('active', active);
        button.setAttribute('aria-selected', active);
    });
}

document.querySelectorAll('.tab-btn').forEach((button) => {
    button.addEventListener('click', () => showTab(button.dataset.tab));
});
document.querySelectorAll('.subtab-btn').forEach((button) => {
    button.addEventListener('click', () => showSubtab(button.dataset.subtab));
});
document.querySelector('.tabs').addEventListener('keydown', (e) => {
    const step = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
    if (!step) return;
    const next = TABS[(TABS.indexOf(currentTab) + step + TABS.length) % TABS.length];
    showTab(next);
    $(`tab-btn-${next}`).focus();
});
window.addEventListener('hashchange', () => showTab(location.hash.slice(1), false));

// ---- Detection settings are remembered in this browser ----
const SETTINGS_KEY = 'vfe-detection';

function loadSettings() {
    try {
        const saved = JSON.parse(localStorage.getItem(SETTINGS_KEY) || '{}');
        if (['car', 'airplane', 'car,airplane'].includes(saved.method)) {  // older saved choice
            saved.cars = saved.method.includes('car');
            saved.airplanes = saved.method.includes('airplane');
            saved.method = 'objects';
        }
        const radio = [...document.querySelectorAll('input[name="method"]')].find((r) => r.value === saved.method);
        if (radio) radio.checked = true;
        if (typeof saved.cars === 'boolean') $('detect-cars').checked = saved.cars;
        if (typeof saved.airplanes === 'boolean') $('detect-airplanes').checked = saved.airplanes;
        if (['png', 'jpeg'].includes(saved.format)) $('format-select').value = saved.format;
        if (Number.isInteger(saved.quality)) $('quality-input').value = Math.min(Math.max(saved.quality, 1), 100);
    } catch (e) { /* ignore unreadable settings */ }
}

function saveSettings() {
    try {
        localStorage.setItem(SETTINGS_KEY, JSON.stringify({
            method: chosenMethod(),
            cars: $('detect-cars').checked,
            airplanes: $('detect-airplanes').checked,
            format: $('format-select').value,
            quality: parseInt($('quality-input').value, 10) || 85,
        }));
    } catch (e) { /* storage may be blocked */ }
}

['detect-cars', 'detect-airplanes', 'format-select', 'quality-input'].forEach((id) => {
    $(id).addEventListener('change', saveSettings);
});

function showMethodNote() {
    const method = chosenMethod();
    $('method-note').textContent = METHOD_NOTES[method] || '';
    $('object-classes').classList.toggle('hidden', method !== 'objects');
}
document.querySelectorAll('input[name="method"]').forEach((radio) => {
    radio.addEventListener('change', () => { saveSettings(); showMethodNote(); });
});

// ---- Change password ----
function passwordMessage(text, ok) {
    const node = $('password-message');
    node.textContent = text;
    node.classList.remove('hidden', 'ok', 'bad');
    node.classList.add(ok ? 'ok' : 'bad');
}

$('password-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const next = $('new-password').value;
    if (next !== $('confirm-password').value) return passwordMessage('The new passwords do not match.', false);
    $('password-btn').disabled = true;
    try {
        const response = await fetch('/settings/password', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ current: $('current-password').value, new: next }),
        });
        const body = await response.json().catch(() => ({}));
        if (response.status === 401) return location.assign('/login');
        if (!response.ok) throw new Error(body.error || `Request failed (HTTP ${response.status}).`);
        $('password-form').reset();
        passwordMessage('Password changed.', true);
    } catch (error) {
        passwordMessage(error.message, false);
    } finally {
        $('password-btn').disabled = false;
    }
});

loadSettings();
showMethodNote();
showSubtab('user');
showTab(location.hash.slice(1) === 'results' ? 'home' : location.hash.slice(1), false);


// ---- Saved frames ----
function formatBytes(bytes) {
    if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
    return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

async function loadLibrary() {
    try {
        const response = await fetch('/library');
        if (response.status === 401) return location.assign('/login');
        if (!response.ok) throw new Error(`Request failed (HTTP ${response.status}).`);
        renderLibrary(await response.json());
    } catch (error) {
        showError(error.message);
    }
}

const CATEGORIES = [
    { key: 'plate', title: '🔖 License plates' },
    { key: 'objects', title: '🚗✈️ Cars and Airplanes' },
];
let library = { jobs: [] };
const libraryView = { category: null, batch: null };  // what the user has chosen so far

function plural(count, word) {
    return `${count} ${word}${count === 1 ? '' : 's'}`;
}

function batches(count) {
    return `${count} ${count === 1 ? 'batch' : 'batches'}`;
}

function categoryJobs(key) {
    return library.jobs.filter((job) => (job.method || 'objects') === key);
}

function renderLibrary(data) {
    library = data;
    $('library-empty').classList.toggle('hidden', data.jobs.length > 0);
    $('library-summary').textContent = data.jobs.length
        ? `${plural(data.total_frames, 'saved frame')} in ${batches(data.jobs.length)} · ${formatBytes(data.total_bytes)} on disk`
        : 'No saved frames';
    renderLibraryView();
}

function renderLibraryView() {
    const { category } = libraryView;
    const job = libraryView.batch && library.jobs.find((j) => j.job_id === libraryView.batch);
    if (!job) libraryView.batch = null;
    if (category && !categoryJobs(category).length) libraryView.category = null;

    $('library-categories').classList.toggle('hidden', !!libraryView.category || !library.jobs.length);
    $('library-batches').classList.toggle('hidden', !libraryView.category || !!job);
    $('library-batch').classList.toggle('hidden', !job);

    const cards = $('library-categories');
    cards.replaceChildren();
    CATEGORIES.forEach(({ key, title }) => {
        const jobs = categoryJobs(key);
        const card = element('button', 'category-card');
        card.type = 'button';
        card.disabled = !jobs.length;
        const frames = jobs.reduce((sum, j) => sum + j.count, 0);
        const bytes = jobs.reduce((sum, j) => sum + j.size, 0);
        card.append(element('strong', '', title),
            element('span', '', jobs.length
                ? `${batches(jobs.length)} · ${plural(frames, 'frame')} · ${formatBytes(bytes)}`
                : 'Nothing saved'));
        card.addEventListener('click', () => { libraryView.category = key; renderLibraryView(); });
        cards.append(card);
    });

    if (libraryView.category && !job) renderBatchList(libraryView.category);
    if (job) {
        const container = $('library-container');
        container.replaceChildren(libraryJob(job));  // the images are only created now
    } else {
        $('library-container').replaceChildren();
    }
}

function renderBatchList(key) {
    $('library-batches-title').textContent = CATEGORIES.find((c) => c.key === key).title;
    const rows = $('batch-rows');
    rows.replaceChildren();
    categoryJobs(key).forEach((job) => {
        const when = new Date(job.created * 1000);
        const found = [...new Set(job.frames.flatMap((f) => f.detected_classes || []))].join(', ');
        const row = element('tr');
        const view = element('button', 'btn-primary', 'View images');
        view.type = 'button';
        view.addEventListener('click', () => { libraryView.batch = job.job_id; renderLibraryView(); });
        const zip = element('a', 'btn-link', '⬇️ Zip');
        zip.href = job.download_url;
        const actions = element('td', 'batch-actions');
        actions.append(view, zip);
        [when.toLocaleDateString(), when.toLocaleTimeString(), job.source, found || '-',
            plural(job.count, 'frame'), formatBytes(job.size)].forEach((text, i) => {
            const cell = element('td', '', text);
            cell.dataset.label = ['Date', 'Time', 'Source', 'Found', 'Results', 'Size'][i];
            row.append(cell);
        });
        row.append(actions);
        rows.append(row);
    });
}

$('back-to-categories').addEventListener('click', () => {
    libraryView.category = null;
    renderLibraryView();
});
$('back-to-batches').addEventListener('click', () => {
    libraryView.batch = null;
    renderLibraryView();
});

function libraryJob(job) {
    const section = element('section', 'library-job');
    const head = element('div', 'group-head');
    head.append(element('strong', '', job.source),
        element('span', '', `${new Date(job.created * 1000).toLocaleString()} · ${job.count} frame${job.count > 1 ? 's' : ''} · ${formatBytes(job.size)}`));
    const zip = element('a', 'btn-link', '⬇️ Download all (zip)');
    zip.href = job.download_url;
    const removeSelected = element('button', 'btn-secondary', 'Delete selected');
    removeSelected.type = 'button';
    const removeAll = element('button', 'btn-secondary danger', 'Delete batch');
    removeAll.type = 'button';
    head.append(zip, removeSelected, removeAll);

    const grid = element('div', 'group-frames');
    job.frames.forEach((frame) => {
        const card = element('div', 'frame-card');
        const choose = element('label', 'frame-choose');
        const box = element('input', 'frame-select');
        box.type = 'checkbox';
        box.value = frame.name;
        box.addEventListener('change', () => card.classList.toggle('selected', box.checked));
        const image = element('img', 'frame-image');
        image.src = frame.url;
        image.alt = frame.name;
        image.loading = 'lazy';
        choose.append(box, image);
        const info = element('div', 'frame-info');
        const label = frame.frame_number
            ? `Frame #${frame.frame_number} · ${Number(frame.timestamp).toFixed(2)}s` : frame.name;
        info.append(element('div', 'frame-number', `${label} · ${formatBytes(frame.size)}`));
        const badges = element('div', 'frame-classes');
        (frame.detected_classes || []).forEach((name) => badges.append(element('span', 'class-badge', name)));
        if (frame.track_ids && frame.track_ids.length) {
            badges.append(element('span', 'class-badge',
                `track ${frame.track_ids.map((id) => '#' + id).join(' ')} · clarity ${frame.clarity}`));
        }
        const view = element('a', '', 'View full size');
        view.href = frame.url;
        view.target = '_blank';
        const save = element('a', '', ' · Download');
        save.href = frame.url;
        save.download = frame.name;
        info.append(badges, view, save);
        card.append(choose, info);
        grid.append(card);
    });

    removeSelected.addEventListener('click', () => {
        const files = [...grid.querySelectorAll('.frame-select:checked')].map((b) => b.value);
        if (!files.length) return showError('Tick the saved frames you want to delete.');
        if (confirm(`Permanently erase ${files.length} saved frame(s)?`)) deleteSaved(job.job_id, { files });
    });
    removeAll.addEventListener('click', () => {
        if (confirm(`Permanently erase all ${job.count} frames of ${job.source}?`)) deleteSaved(job.job_id, { all: true });
    });
    section.append(head, grid);
    return section;
}

async function deleteSaved(id, payload) {
    $('error-section').classList.add('hidden');
    try {
        const response = await fetch(`/library/${id}/delete`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload),
        });
        const body = await response.json().catch(() => ({}));
        if (response.status === 401) return location.assign('/login');
        if (!response.ok) throw new Error(body.error || `Request failed (HTTP ${response.status}).`);
    } catch (error) {
        showError(error.message);
    }
    loadLibrary();
}

$('library-refresh').addEventListener('click', loadLibrary);
