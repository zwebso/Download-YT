#!/usr/bin/env python3
"""
Local YouTube video downloader using yt-dlp.

Usage:
    python download.py <youtube_url> [options]

Examples:
    python download.py "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    python download.py "https://www.youtube.com/watch?v=dQw4w9WgXcQ" --audio-only
    python download.py "https://www.youtube.com/watch?v=dQw4w9WgXcQ" --resolution 720
    python download.py "https://www.youtube.com/watch?v=dQw4w9WgXcQ" --output ~/Movies
"""

import argparse
import os
import shutil
import sys
from pathlib import Path

import certifi
import yt_dlp

os.environ.setdefault("SSL_CERT_FILE", certifi.where())

DEFAULT_OUTPUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "downloads")

OUTPUT_TEMPLATE = "%(title)s [%(id)s].%(ext)s"

HAS_FFMPEG = shutil.which("ffmpeg") is not None


def get_video_info(url: str) -> dict:
    """Fetch video metadata without downloading."""
    opts = {"quiet": True, "no_warnings": True, "skip_download": True}
    with yt_dlp.YoutubeDL(opts) as ydl:
        return ydl.extract_info(url, download=False)


def download_video(url: str, output_dir: str, resolution: int | None = None, audio_only: bool = False) -> str:
    """Download a YouTube video to the specified directory.

    Returns the path of the downloaded file.
    """
    os.makedirs(output_dir, exist_ok=True)

    opts: dict = {
        "outtmpl": os.path.join(output_dir, OUTPUT_TEMPLATE),
        "noplaylist": True,
        "progress_hooks": [_progress_hook],
    }

    if audio_only:
        if not HAS_FFMPEG:
            print("  WARNING: ffmpeg not found — downloading raw audio (no MP3 conversion)")
            opts["format"] = "bestaudio/best"
        else:
            opts["format"] = "bestaudio/best"
            opts["postprocessors"] = [
                {
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": "mp3",
                    "preferredquality": "192",
                }
            ]
    elif HAS_FFMPEG:
        opts["merge_output_format"] = "mp4"
        if resolution:
            opts["format"] = f"bestvideo[height<={resolution}]+bestaudio/best[height<={resolution}]"
        else:
            opts["format"] = "bestvideo+bestaudio/best"
    else:
        # No ffmpeg — use best single stream that already contains video+audio
        print("  NOTE: ffmpeg not found — downloading best single-stream format (install ffmpeg for higher quality)")
        if resolution:
            opts["format"] = f"best[height<={resolution}]"
        else:
            opts["format"] = "best"

    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=True)
        filename = ydl.prepare_filename(info)
        if audio_only and HAS_FFMPEG:
            filename = Path(filename).with_suffix(".mp3").as_posix()
        return filename


def _progress_hook(d: dict) -> None:
    if d["status"] == "downloading":
        pct = d.get("_percent_str", "N/A")
        speed = d.get("_speed_str", "N/A")
        eta = d.get("_eta_str", "N/A")
        print(f"\r  Downloading: {pct}  Speed: {speed}  ETA: {eta}", end="", flush=True)
    elif d["status"] == "finished":
        print("\n  Download complete, processing...")


def main() -> None:
    parser = argparse.ArgumentParser(description="Download YouTube videos locally.")
    parser.add_argument("url", help="YouTube video URL")
    parser.add_argument("--output", "-o", default=DEFAULT_OUTPUT_DIR, help="Output directory (default: ./downloads)")
    parser.add_argument("--resolution", "-r", type=int, choices=[360, 480, 720, 1080, 1440, 2160], help="Max video resolution")
    parser.add_argument("--audio-only", "-a", action="store_true", help="Download audio only (MP3)")
    parser.add_argument("--info", action="store_true", help="Show video info without downloading")
    args = parser.parse_args()

    print(f"Fetching info for: {args.url}\n")

    if args.info:
        info = get_video_info(args.url)
        print(f"  Title:    {info.get('title')}")
        print(f"  Channel:  {info.get('channel')}")
        print(f"  Duration: {info.get('duration_string', 'N/A')}")
        print(f"  Views:    {info.get('view_count', 'N/A'):,}")
        formats = {f.get("height") for f in info.get("formats", []) if f.get("height")}
        print(f"  Available resolutions: {sorted(formats)}")
        return

    mode = "audio (MP3)" if args.audio_only else f"video (max {args.resolution}p)" if args.resolution else "video (best quality)"
    print(f"  Mode: {mode}")
    print(f"  Saving to: {os.path.abspath(args.output)}\n")

    try:
        filepath = download_video(args.url, args.output, resolution=args.resolution, audio_only=args.audio_only)
        print(f"\n  Saved: {filepath}")
    except yt_dlp.utils.DownloadError as e:
        print(f"\n  Download failed: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
