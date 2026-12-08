"""Media download, validation, de-duplication, thumbnails and category heuristics."""
from __future__ import annotations

import hashlib
import io
import logging
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass

from PIL import Image, ImageFilter, ImageOps, UnidentifiedImageError

from ..config import get_settings
from .safe_http import FetchError, SafeHttpClient, media_host_policy

log = logging.getLogger(__name__)
Image.MAX_IMAGE_PIXELS = 120_000_000  # decompression-bomb guard

ALLOWED_IMAGE_FORMATS = {"JPEG": ("jpg", "image/jpeg"), "PNG": ("png", "image/png"), "GIF": ("gif", "image/gif"),
                         "WEBP": ("webp", "image/webp")}


@dataclass
class DownloadedImage:
    url: str
    data: bytes
    ext: str
    content_type: str
    width: int
    height: int
    sha256: str
    dhash: str
    thumbnail: bytes
    auto_category: str


def dhash(img: Image.Image, size: int = 8) -> str:
    g = ImageOps.grayscale(img).resize((size + 1, size), Image.LANCZOS)
    px = list(g.tobytes())
    bits = 0
    for row in range(size):
        for col in range(size):
            left = px[row * (size + 1) + col]
            right = px[row * (size + 1) + col + 1]
            bits = (bits << 1) | (1 if left > right else 0)
    return f"{bits:016x}"


def hamming(a: str, b: str) -> int:
    return bin(int(a, 16) ^ int(b, 16)).count("1")


def make_thumbnail(img: Image.Image, size: int) -> bytes:
    t = img.copy()
    if t.mode not in ("RGB", "RGBA"):
        t = t.convert("RGBA" if "transparency" in t.info or t.mode in ("LA", "P") else "RGB")
    t.thumbnail((size, size * 2), Image.LANCZOS)
    buf = io.BytesIO()
    t.save(buf, "WEBP", quality=82, method=4)
    return buf.getvalue()


def classify_gallery_image(img: Image.Image, variant: str | None, alt: str | None) -> str:
    """Heuristic category for gallery images. Users can move images between categories.

    * MAIN variant -> main_gallery
    * size charts / text-heavy graphics -> infographics
    * photographic, non-white background -> lifestyle
    * white-background product shots -> product_details
    """
    if (variant or "").upper() == "MAIN":
        return "main_gallery"
    text = (alt or "").lower()
    if any(w in text for w in ("size chart", "sizing", "infographic", "dimension", "comparison")):
        return "infographics"
    small = img.convert("RGB").resize((128, 128))
    px = small.load()
    border = [px[x, y] for x in range(128) for y in (0, 1, 2, 125, 126, 127)] + [
        px[x, y] for y in range(128) for x in (0, 1, 2, 125, 126, 127)
    ]
    white_border = sum(1 for r, g, b in border if r > 232 and g > 232 and b > 232) / len(border)
    edges = ImageOps.grayscale(small).filter(ImageFilter.FIND_EDGES)
    edge_density = sum(1 for v in edges.tobytes() if v > 60) / (128 * 128)
    raw = small.tobytes()
    quant = [(raw[i] >> 4, raw[i + 1] >> 4, raw[i + 2] >> 4) for i in range(0, len(raw), 3)]
    counts: dict = {}
    for q in quant:
        counts[q] = counts.get(q, 0) + 1
    top5 = sum(sorted(counts.values(), reverse=True)[:5]) / len(quant)
    if white_border > 0.85:
        return "infographics" if edge_density > 0.16 else "product_details"
    if top5 > 0.55 and edge_density > 0.10:
        return "infographics"
    return "lifestyle"


class MediaDownloader:
    def __init__(self, http: SafeHttpClient):
        self.http = http
        self.s = get_settings()

    def download_image(self, urls: list[str], section: str, variant: str | None, alt: str | None) -> DownloadedImage:
        last: Exception | None = None
        for url in urls:
            try:
                res = self.http.get(url, media_host_policy, self.s.max_image_bytes, self.s.media_min_interval_seconds, accept="image/*")
            except FetchError as exc:
                last = exc
                continue
            if res.status != 200 or not res.content:
                last = FetchError("http_error", f"HTTP {res.status} for {url}", res.status)
                continue
            try:
                img = Image.open(io.BytesIO(res.content))
                img.load()
            except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
                last = FetchError("invalid_image", f"Not a valid image: {exc}")
                continue
            fmt = (img.format or "").upper()
            if fmt not in ALLOWED_IMAGE_FORMATS:
                last = FetchError("invalid_image", f"Unsupported image format {fmt}")
                continue
            ext, ctype = ALLOWED_IMAGE_FORMATS[fmt]
            if section == "gallery":
                category = classify_gallery_image(img, variant, alt)
            elif section == "description":
                category = "description"
            else:
                category = "aplus"
            return DownloadedImage(
                url=res.url, data=res.content, ext=ext, content_type=ctype, width=img.width, height=img.height,
                sha256=hashlib.sha256(res.content).hexdigest(), dhash=dhash(img),
                thumbnail=make_thumbnail(img, self.s.thumbnail_size), auto_category=category,
            )
        raise last or FetchError("download_failed", "Image could not be downloaded")

    def download_thumbnail(self, url: str) -> tuple[bytes, int, int] | None:
        try:
            res = self.http.get(url, media_host_policy, self.s.max_image_bytes, self.s.media_min_interval_seconds, accept="image/*")
            img = Image.open(io.BytesIO(res.content))
            img.load()
            return make_thumbnail(img, self.s.thumbnail_size), img.width, img.height
        except Exception:  # thumbnails are best-effort
            return None

    def download_video(self, url: str) -> tuple[str, str, int] | None:
        """Download a video to a temp file. Returns (path, ext, size) or None if only the URL can be kept.

        * Progressive MP4: downloaded directly (size-capped).
        * HLS (.m3u8): remuxed with ffmpeg *only* when the playlist is unencrypted
          (no EXT-X-KEY / SAMPLE-AES / DRM). Encrypted or DRM streams are never downloaded.
        """
        if not self.s.download_videos:
            return None
        path_part = url.split("?")[0].lower()
        if path_part.endswith(".mp4"):
            res = self.http.get(url, media_host_policy, self.s.max_video_bytes, self.s.media_min_interval_seconds, accept="video/*")
            if res.status != 200 or not res.content:
                raise FetchError("http_error", f"HTTP {res.status}")
            fd, tmp = tempfile.mkstemp(suffix=".mp4")
            with os.fdopen(fd, "wb") as fh:
                fh.write(res.content)
            return tmp, "mp4", len(res.content)
        if path_part.endswith(".m3u8"):
            playlist = self.http.get(url, media_host_policy, 2 * 1024 * 1024, self.s.media_min_interval_seconds)
            text = playlist.text
            if "#EXTM3U" not in text:
                raise FetchError("invalid_video", "Not an HLS playlist")
            variant_url = self._best_variant(url, text)
            if variant_url != url:
                text = self.http.get(variant_url, media_host_policy, 2 * 1024 * 1024, self.s.media_min_interval_seconds).text
            if re.search(r"#EXT-X-(SESSION-)?KEY:(?!.*METHOD=NONE)", text) or "SAMPLE-AES" in text:
                raise FetchError("drm_protected", "Stream is encrypted / DRM-protected; only the URL is stored")
            ffmpeg = self.s.ffmpeg_path and shutil.which(self.s.ffmpeg_path)
            if not ffmpeg and self.s.ffmpeg_path == "ffmpeg":
                try:
                    from imageio_ffmpeg import get_ffmpeg_exe
                except ImportError:
                    pass
                else:
                    ffmpeg = get_ffmpeg_exe()
            if not ffmpeg:
                raise FetchError("ffmpeg_missing", "FFmpeg is required to download HLS videos; the source URL is retained.")
            for seg in re.findall(r"^(?!#)(\S+)$", text, re.M):
                from urllib.parse import urljoin, urlsplit

                if not media_host_policy(urlsplit(urljoin(variant_url, seg)).hostname or ""):
                    raise FetchError("blocked_url", "HLS segment on a non-Amazon host")
            fd, tmp = tempfile.mkstemp(suffix=".mp4")
            os.close(fd)
            cmd = [ffmpeg, "-y", "-loglevel", "error", "-protocol_whitelist", "https,tls,tcp,crypto,hls",
                   "-i", variant_url, "-c", "copy", "-bsf:a", "aac_adtstoasc", "-fs", str(self.s.max_video_bytes), tmp]
            proc = subprocess.run(cmd, capture_output=True, timeout=600)
            if proc.returncode != 0 or os.path.getsize(tmp) == 0:
                os.remove(tmp)
                raise FetchError("video_remux_failed", proc.stderr.decode(errors="replace")[:300])
            return tmp, "mp4", os.path.getsize(tmp)
        return None

    @staticmethod
    def _best_variant(base: str, text: str) -> str:
        from urllib.parse import urljoin

        best, best_bw = base, -1
        lines = text.splitlines()
        for i, line in enumerate(lines):
            if line.startswith("#EXT-X-STREAM-INF"):
                m = re.search(r"BANDWIDTH=(\d+)", line)
                bw = int(m.group(1)) if m else 0
                if i + 1 < len(lines) and bw > best_bw:
                    best, best_bw = urljoin(base, lines[i + 1].strip()), bw
        return best
