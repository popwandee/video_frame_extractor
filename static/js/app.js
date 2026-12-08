// Video Frame Extractor - frontend

const $ = (id) => document.getElementById(id);
let busy = false;
let jobId = null;  // preview waiting for a decision

function options() {
    const classes = [];
    if ($('detect-cars').checked) classes.push('car');
    if ($('detect-airplanes').checked) classes.push('airplane');
    return {
        classes: classes.join(','),
        format: $('format-select').value,
        quality: $('quality-input').value,
    };
}

async function submit(path, init, message) {
    if (busy) return;
    if (!options().classes) return showError('Choose cars, airplanes or both.');
    if (jobId && !confirm('Erase the frames you have not saved yet?')) return;

    busy = true;
    await discardPreview();
    clearResults();
    $('progress-text').textContent = message;
    $('results-section').classList.remove('hidden');
    $('processing-status').classList.remove('hidden');
    try {
        const response = await fetch(path, init);
        const body = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(body.error || `Request failed (HTTP ${response.status}).`);
        displayResults(body);
    } catch (error) {
        $('results-section').classList.add('hidden');
        showError(error.message);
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
    ['selection-bar', 'frames-container', 'actions-section'].forEach((id) => $(id).classList.remove('hidden'));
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
    ['selection-bar', 'frames-container', 'actions-section'].forEach((id) => $(id).classList.add('hidden'));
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
