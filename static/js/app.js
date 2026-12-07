// Video Frame Extractor - Frontend JavaScript



// DOM Elements

const videoInput = document.getElementById('video-input');

const dropZone = document.getElementById('drop-zone');

const urlInput = document.getElementById('video-url');

const formatSelect = document.getElementById('format-select');

const qualityInput = document.getElementById('quality-input');

const resultsSection = document.getElementById('results-section');

const resultCount = document.getElementById('result-count');

const processingStatus = document.getElementById('processing-status');

const framesContainer = document.getElementById('frames-container');

const actionsSection = document.getElementById('actions-section');

const errorSection = document.getElementById('error-section');

const progressText = document.getElementById('progress-text');



// State

let lastResults = null;



// Configuration from backend

let DETECT_CARS = true;

let DETECT_AIRPLANES = true;

let MIN_CONFIDENCE = 0.25;



// Initialize event listeners

function init() {

    // File input changes

    videoInput.addEventListener('change', handleFileSelect);

    

    // Drag and drop handling

    ['dragenter', 'dragover', 'dragleave', 'drop'].forEach(eventName => {

        dropZone.addEventListener(eventName, preventDefaults, false);

    });

    

    ['dragenter', 'dragover'].forEach(eventName => {

        dropZone.addEventListener(eventName, () => dropZone.classList.add('dragover'), false);

    });

    

    ['dragleave', 'drop'].forEach(eventName => {

        dropZone.addEventListener(eventName, () => dropZone.classList.remove('dragover'), false);

    });

    

    dropZone.addEventListener('drop', handleDrop, false);

    

    // Checkbox toggles for detection types

    document.getElementById('detect-cars').addEventListener('change', (e) => {

        DETECT_CARS = e.target.checked;

    });

    

    document.getElementById('detect-airplanes').addEventListener('change', (e) => {

        DETECT_AIRPLANES = e.target.checked;

    });

    

    console.log('App initialized');

}



// Prevent default drag behaviors

function preventDefaults(e) {

    e.preventDefault();

    e.stopPropagation();

}



// Handle dropped files

function handleDrop(e) {

    const dt = e.dataTransfer;

    const files = dt.files;

    handleFiles(files);

}



// Handle selected files

function handleFileSelect(e) {

    const files = videoInput.files;

    if (files.length > 0) {

        handleFiles(files);

    }

}



// Process uploaded files

async function handleFiles(files) {

    if (files.length === 0) return;

    

    const file = files[0];

    

    // Validate file type

    if (!file.name.match(/\.(mp4|avi|mov|mkv|webm|flv|m4v|wmv|jpg|jpeg|png)$/i)) {

        showError('Invalid file type. Please upload a video or image file.');

        return;

    }

    

    // Validate file size (max 500MB)

    if (file.size > 500 * 1024 * 1024) {

        showError('File is too large (max 500MB).');

        return;

    }

    

    // Show processing status

    showProcessing(true);

    progressText.textContent = `Uploading ${file.name}...`;

    

    try {

        // Create FormData

        const formData = new FormData();

        formData.append('video', file);

        

        // Show upload progress

        progressText.textContent = 'Preparing for processing...';

        

        // Upload and process

        const response = await fetch('/upload', {

            method: 'POST',

            body: formData

        });

        

        if (!response.ok) {

            throw new Error('Server error');

        }

        

        // Check content-type before parsing as JSON

        const contentType = response.headers.get('content-type');

        if (!contentType || !contentType.includes('application/json')) {

            console.error('Unexpected response type:', contentType);

            const text = await response.text();

            throw new Error('Server returned invalid response: ' + text.substring(0, 100));

        }

        

        const result = await response.json();

        

        showProcessing(false);

        displayResults(result.results);

        

    } catch (error) {

        console.error('Upload error:', error);

        

        // Check if response exists and is not empty

        if (response.bodyUsed || !response.ok) {

            try {

                const text = await response.text();

                console.log('Response status:', response.status, 'Content-Type:', response.headers.get('content-type'));

                console.log('Response text preview:', text.substring(0, 100));

                

                // Try to parse as JSON if available

                if (text && response.headers.get('content-type')?.includes('application/json')) {

                    const jsonError = JSON.parse(text);

                    throw new Error(jsonError.error || 'Upload failed');

                } else {

                    throw new Error('Server returned non-JSON error. Status: ' + response.status);

                }

            } catch (e) {

                throw new Error(`Upload failed with status ${response.status}: ${error.message}`);

            }

        }

        

        showProcessing(false);

        showError(error.message || 'An error occurred during processing.');

    }

}



// Process video from URL

async function processUrl() {

    const url = urlInput.value.trim();

    

    if (!url) {

        showError('Please enter a video URL.');

        return;

    }

    

    const format = formatSelect.value;

    const quality = qualityInput.value;

    

    try {

        showProcessing(true);

        progressText.textContent = 'Fetching video from URL...';

        

        // Validate URL

        if (!isValidUrl(url)) {

            throw new Error('Invalid URL format');

        }

        

        // Check if URL is accessible (basic check)

        progressText.textContent = 'Validating URL...';

        

        const response = await fetch('/process-url', {

            method: 'POST',

            headers: {

                'Content-Type': 'application/json'

            },

            body: JSON.stringify({

                url: url,

                format: format,

                quality: quality

            })

        });

        

        if (!response.ok) {

            const errorText = await response.text();

            console.error('URL error status:', response.status, 'Content-Type:', response.headers.get('content-type'));

            console.error('Error text:', errorText.substring(0, 200));

            

            try {

                if (response.headers.get('content-type')?.includes('application/json')) {

                    const error = await response.json();

                    throw new Error(error.error || 'URL processing failed');

                } else {

                    throw new Error(`Server returned non-JSON: ${errorText.substring(0, 80)}`);

                }

            } catch (e) {

                throw new Error('Failed to process URL');

            }

        }

        

        const result = await response.json();

        

        showProcessing(false);

        

        // Display initial status

        progressText.textContent = `Processing ${Math.round(result.results_count)} frames...`;

        

        setTimeout(() => {

            displayResults(result.results);

        }, 1000);

        

    } catch (error) {

        console.error('URL processing error:', error);

        

        // Check if it's an unsupported platform URL

        if (error.message && ('youtube.com' in error.message || 'youtu.be' in error.message)) {

            showError('❌ This video platform (YouTube/Vimeo/etc.) is not supported directly. ' +

                      'Please download the video first and upload the file, or use a direct .mp4 URL.');

        } else if ('HTML page' in error.message || 'redirect' in error.message) {

            showError('⚠️  URL returned HTML page (not video). This might be a redirect, login-required page, or embed link. ' +

                      'Please use a direct video file download link instead.');

        } else if ('Access forbidden' in error.message || '403' in error.message) {

            showError('🔒 Access forbidden. This video may require authentication or is protected.');

        } else if ('not found' in error.message || '404' in error.message) {

            showError('📹 Video not found at this URL.');

        } else {

            showError(error.message || 'An error occurred while processing the URL. Please try a different source.');

        }

    }

}



// Validate URL format

function isValidUrl(string) {

    try {

        new URL(string);

        return true;

    } catch (_) {

        return false;

    }

}



// Display extraction results

function displayResults(frames) {

    if (!frames || frames.length === 0) {

        showError('No frames containing cars or airplanes were found in this video.');

        return;

    }

    

    lastResults = frames;

    resultCount.textContent = frames.length;

    

    // Clear existing frames

    framesContainer.innerHTML = '';

    

    // Create frame cards

    frames.forEach((frame, index) => {

        const card = document.createElement('div');

        card.className = 'frame-card';

        

        // Determine class badges

        let classesHtml = '';

        if (frame.detected_classes && frame.detected_classes.length > 0) {

            classesHtml = `<div class="frame-classes">

                ${frame.detected_classes.map(cls => 

                    `<span class="class-badge">${cls}</span>`

                ).join('')}

            </div>`;

        } else {

            classesHtml = `<div class="frame-classes">

                <span class="class-badge">🚗 Car</span>

                <span class="class-badge">✈️ Airplane</span>

            </div>`;

        }

        

        // Determine file extension

        const ext = frame.output_path.match(/\.(png|jpg|jpeg)$/i) ? 

                    (frame.output_path.match(/\.png$/i) ? 'png' : 'jpeg') : 

                    'png';

        

        card.innerHTML = `

            <img src="/outputs/${frame.output_path}" class="frame-image" alt="Frame ${index + 1}">

            <div class="frame-info">

                <div class="frame-number">Frame #${frame.frame_number}</div>

                <div class="frame-classes" style="margin-top: 0;">

                    <span style="font-size: 0.85rem; color: #6b7280;">${classesHtml}</span>

                </div>

                ${frame.timestamp > 0 ? `<div style="font-size: 0.8rem; color: #9ca3af; margin-top: 5px;">

                    Time: ${frame.timestamp.toFixed(2)}s

                </div>` : ''}

                <div class="frame-actions">

                    <button class="btn-icon btn-download" onclick="downloadFrame('${frame.output_path}', Frame ${index + 1})">

                        ⬇️ Download

                    </button>

                    <a href="/outputs/${frame.output_path}" download="frame_${frame.frame_number}.png" 

                       style="flex: 1; text-align: center;">

                        <button class="btn-icon btn-view">👁️ View</button>

                    </a>

                </div>

            </div>

        `;

        

        framesContainer.appendChild(card);

    });

    

    // Update download all button

    const allFramesPath = lastResults[0].output_path.split('_').slice(0, -1).join('_');

    document.getElementById('download-all-btn').href = `/download-all/${encodeURIComponent(allFramesPath)}`;

    

    actionsSection.classList.remove('hidden');

    resultsSection.classList.remove('hidden');

}



// Download a single frame

function downloadFrame(filename, label) {

    window.open(`/outputs/${filename}`, '_blank');

}



// Download all frames (placeholder - uses first frame as indicator)

document.getElementById('download-all-btn').addEventListener('click', function(e) {

    e.preventDefault();

    

    if (!lastResults || lastResults.length === 0) return;

    

    const files = [];

    const baseName = lastResults[0].output_path.split('_').slice(0, -1).join('_');

    

    // Try to download all frames from this video

    fetch(`/download-all/${encodeURIComponent(baseName)}`)

        .then(response => response.json())

        .then(data => {

            if (data.files && data.files.length > 0) {

                // Trigger downloads for all files

                data.files.forEach((file, i) => {

                    setTimeout(() => {

                        window.open(`/outputs/${baseName}_${file}`, '_blank');

                    }, i * 100);

                });

            } else {

                alert('No additional frames found. Displaying the extracted frame.');

                window.open(`/outputs/${lastResults[0].output_path}`, '_blank');

            }

        })

        .catch(error => {

            console.error('Download error:', error);

            window.open(`/outputs/${lastResults[0].output_path}`, '_blank');

        });

});



// Clear results

function clearResults() {

    lastResults = null;

    resultsSection.classList.add('hidden');

    framesContainer.innerHTML = '';

    resultCount.textContent = '0';

    actionsSection.classList.add('hidden');

    errorSection.classList.add('hidden');

    videoInput.value = '';

    urlInput.value = '';

}



// Show error message

function showError(message) {

    errorSection.classList.remove('hidden');

    const errorText = document.querySelector('.error-text');

    

    if (errorText) {

        errorText.textContent = `⚠️ ${message}`;

    }

    

    setTimeout(() => {

        errorSection.classList.add('hidden');

    }, 10000); // Auto-hide after 10 seconds

}



// Show/hide processing status

function showProcessing(isProcessing) {

    if (isProcessing) {

        processingStatus.classList.remove('hidden');

    } else {

        processingStatus.classList.add('hidden');

    }

}



// Initialize app when DOM is ready
document.addEventListener('DOMContentLoaded', init);
// ===================================================== FALLBACK INITIALIZATION

// Run once more in case DOMContentLoaded wasn't triggered

console.log('[VideoExtractor] Finalizing app initialization...');

try {

    if (typeof init === 'function') {

        init();

        console.log('[VideoExtractor] App initialized successfully');

    } else {

        console.error('[VideoExtractor ERROR] init function not found!');

    }

} catch (e) {

    console.error('[VideoExtractor INIT ERROR]', e.message || e);

}

// =====================================================

// ===================================================== FINAL INITIALIZATION GUARANTEE
console.log('[VideoExtractor] App setup complete');
// =====================================================
