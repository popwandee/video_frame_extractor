# video_frame_extractor

Flask app; usage and behaviour are in `README.md`. `app.py` is the app, `fetch.py` the restricted URL downloader.
Frontend: `templates/index.html`, `static/js/app.js`, `static/css/style.css` (bump the `?v=` on the CSS/JS links when they change).

- Test: `.venv/bin/python -m unittest discover -s tests -t .` (models are faked; on Windows use `.venv/Scripts/python.exe`)
- Never commit `.env`. `models/` (weights) is git-ignored.
- Two methods, `objects` (cars/airplanes, `models/yolov8n.pt`) and `plate` (`models/license_plate.pt`), keep their results in separate folders (`AREAS` in `app.py`). `TrackSelector` keeps one best frame per tracked object.
- Pushing to `main` deploys to the self-hosted runner `imagery-cmig` (`.github/workflows/python-ci.yml`, `update_project.sh`). Only commit and push when asked.
