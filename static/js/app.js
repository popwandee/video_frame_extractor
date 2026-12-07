// Video Frame Extractor - frontend

const $ = (id) => document.getElementById(id);
let busy = false;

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

    busy = true;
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

function displayResults(data) {
    $('result-count').textContent = data.results_count + (data.truncated ? '+ (limit reached)' : '');
    if (!data.results_count) {
        showError('No frames with the selected objects were found.');
        return;
    }
    data.results.forEach((frame) => {
        const card = element('div', 'frame-card');
        const image = element('img', 'frame-image');
        image.src = frame.url;
        image.alt = `Frame ${frame.frame_number}`;
        image.loading = 'lazy';

        const info = element('div', 'frame-info');
        info.append(element('div', 'frame-number',
            `Frame #${frame.frame_number} · ${frame.timestamp.toFixed(2)}s`));
        const badges = element('div', 'frame-classes');
        frame.detected_classes.forEach((name) => badges.append(element('span', 'class-badge', name)));

        const actions = element('div', 'frame-actions');
        const download = element('a', 'btn-icon btn-download', '⬇️ Download');
        download.href = `${frame.url}?download=1`;
        const view = element('a', 'btn-icon btn-view', '👁️ View');
        view.href = frame.url;
        view.target = '_blank';
        actions.append(download, view);

        info.append(badges, actions);
        card.append(image, info);
        $('frames-container').append(card);
    });
    $('download-all-btn').href = `/download-all/${data.job_id}`;
    $('frames-container').classList.remove('hidden');
    $('actions-section').classList.remove('hidden');
}

function clearResults() {
    $('frames-container').replaceChildren();
    $('result-count').textContent = '0';
    ['results-section', 'actions-section', 'error-section'].forEach((id) => $(id).classList.add('hidden'));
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
