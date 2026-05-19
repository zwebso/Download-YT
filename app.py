#!/usr/bin/env python3
"""Flask web UI for the YouTube downloader."""

import os
import shutil
import threading
import uuid

import certifi
from flask import Flask, jsonify, render_template, request, send_from_directory

import yt_dlp

os.environ.setdefault("SSL_CERT_FILE", certifi.where())

app = Flask(__name__)

DOWNLOAD_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "downloads")
OUTPUT_TEMPLATE = "%(title)s [%(id)s].%(ext)s"
HAS_FFMPEG = shutil.which("ffmpeg") is not None

jobs: dict[str, dict] = {}


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/info", methods=["POST"])
def video_info():
    url = request.json.get("url", "").strip()
    if not url:
        return jsonify({"error": "No URL provided"}), 400

    try:
        opts = {"quiet": True, "no_warnings": True, "skip_download": True}
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)

        resolutions = sorted(
            {f.get("height") for f in info.get("formats", []) if f.get("height")},
            reverse=True,
        )

        return jsonify({
            "title": info.get("title"),
            "channel": info.get("channel"),
            "duration": info.get("duration_string", "N/A"),
            "thumbnail": info.get("thumbnail"),
            "view_count": info.get("view_count", 0),
            "resolutions": resolutions,
            "has_ffmpeg": HAS_FFMPEG,
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 400


@app.route("/api/download", methods=["POST"])
def start_download():
    url = request.json.get("url", "").strip()
    resolution = request.json.get("resolution")
    audio_only = request.json.get("audio_only", False)

    if not url:
        return jsonify({"error": "No URL provided"}), 400

    job_id = str(uuid.uuid4())
    jobs[job_id] = {"status": "starting", "progress": 0, "filename": None, "error": None}

    thread = threading.Thread(target=_run_download, args=(job_id, url, resolution, audio_only), daemon=True)
    thread.start()

    return jsonify({"job_id": job_id})


@app.route("/api/status/<job_id>")
def job_status(job_id):
    job = jobs.get(job_id)
    if not job:
        return jsonify({"error": "Job not found"}), 404
    return jsonify(job)


@app.route("/api/file/<job_id>")
def serve_file(job_id):
    job = jobs.get(job_id)
    if not job or job["status"] != "done" or not job["filename"]:
        return jsonify({"error": "File not ready"}), 404

    filepath = job["filename"]
    directory = os.path.dirname(filepath)
    filename = os.path.basename(filepath)
    return send_from_directory(directory, filename, as_attachment=True)


@app.route("/api/history")
def download_history():
    if not os.path.isdir(DOWNLOAD_DIR):
        return jsonify([])

    files = []
    for name in sorted(os.listdir(DOWNLOAD_DIR), key=lambda n: os.path.getmtime(os.path.join(DOWNLOAD_DIR, n)), reverse=True):
        path = os.path.join(DOWNLOAD_DIR, name)
        if os.path.isfile(path):
            size = os.path.getsize(path)
            files.append({"name": name, "size": _human_size(size)})
    return jsonify(files)


def _run_download(job_id: str, url: str, resolution: int | None, audio_only: bool):
    os.makedirs(DOWNLOAD_DIR, exist_ok=True)

    def progress_hook(d):
        if d["status"] == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            downloaded = d.get("downloaded_bytes", 0)
            pct = (downloaded / total * 100) if total else 0
            jobs[job_id].update({
                "status": "downloading",
                "progress": round(pct, 1),
                "speed": d.get("_speed_str", ""),
                "eta": d.get("_eta_str", ""),
            })
        elif d["status"] == "finished":
            jobs[job_id].update({"status": "processing", "progress": 100})

    opts: dict = {
        "outtmpl": os.path.join(DOWNLOAD_DIR, OUTPUT_TEMPLATE),
        "noplaylist": True,
        "progress_hooks": [progress_hook],
        "quiet": True,
        "no_warnings": True,
    }

    if audio_only:
        if HAS_FFMPEG:
            opts["format"] = "bestaudio/best"
            opts["postprocessors"] = [{"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "192"}]
        else:
            opts["format"] = "bestaudio/best"
    elif HAS_FFMPEG:
        opts["merge_output_format"] = "mp4"
        opts["format"] = f"bestvideo[height<={resolution}]+bestaudio/best[height<={resolution}]" if resolution else "bestvideo+bestaudio/best"
    else:
        opts["format"] = f"best[height<={resolution}]" if resolution else "best"

    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=True)
            filename = ydl.prepare_filename(info)
            if audio_only and HAS_FFMPEG:
                from pathlib import Path
                filename = Path(filename).with_suffix(".mp3").as_posix()

        jobs[job_id].update({"status": "done", "progress": 100, "filename": filename})
    except Exception as e:
        jobs[job_id].update({"status": "error", "error": str(e)})


def _human_size(nbytes: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if nbytes < 1024:
            return f"{nbytes:.1f} {unit}"
        nbytes /= 1024
    return f"{nbytes:.1f} TB"


if __name__ == "__main__":
    app.run(debug=True, port=5000)
