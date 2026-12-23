from __future__ import annotations

import logging
import math
import os
import re
import shutil
import subprocess
import tempfile
from io import BytesIO
from typing import Any, Dict, Optional, Tuple

import cv2
import numpy as np
import pytesseract
from PIL import Image, ImageOps

from app.config import get_settings

logger = logging.getLogger(__name__)

_WINDOWS_OCR_PS = r"""
param([string]$ImagePath)
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType=WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine, Windows.Media.Ocr, ContentType=WindowsRuntime]
function Await($WinRtTask, $ResultType) {
    $asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
        $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
    })[0].MakeGenericMethod($ResultType)
    $netTask = $asTask.Invoke($null, @($WinRtTask))
    $netTask.Wait()
    return $netTask.Result
}
$fs = [System.IO.File]::OpenRead($ImagePath)
try {
    $stream = [System.IO.WindowsRuntimeStreamExtensions]::AsRandomAccessStream($fs)
    $decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
    $bitmap = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
    $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
    $ocrResult = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
    if ($ocrResult -and $ocrResult.Lines) {
        $ocrResult.Lines | ForEach-Object { $_.Text }
    }
} finally {
    $fs.Dispose()
}
""".strip()


def _configure_tesseract() -> Optional[str]:
    settings = get_settings()
    candidates = [
        settings.TESSERACT_CMD,
        shutil.which("tesseract"),
        os.path.expandvars(r"%LOCALAPPDATA%\Programs\Tesseract-OCR\tesseract.exe"),
        r"C:\Program Files\Tesseract-OCR\tesseract.exe",
        r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
    ]
    for candidate in candidates:
        if candidate and os.path.exists(candidate):
            pytesseract.pytesseract.tesseract_cmd = candidate
            return candidate
    return None


def _windows_builtin_ocr(img_array: np.ndarray) -> Optional[str]:
    """Uses built-in Windows.Media.Ocr as fallback or supplement on Windows."""
    if os.name != "nt":
        return None
    img_path = None
    ps_path = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tf:
            img_path = tf.name
        cv2.imwrite(img_path, img_array)

        with tempfile.NamedTemporaryFile(suffix=".ps1", mode="w", encoding="utf-8", delete=False) as sf:
            sf.write(_WINDOWS_OCR_PS)
            ps_path = sf.name

        proc = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", ps_path, img_path],
            capture_output=True,
            text=True,
            timeout=20,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return proc.stdout.strip()
    except Exception as exc:
        logger.debug("Windows built-in OCR fallback failed: %s", exc)
    finally:
        for p in (img_path, ps_path):
            if p and os.path.exists(p):
                try:
                    os.remove(p)
                except OSError:
                    pass
    return None


def _grayscale_upscaled(image_bytes: bytes) -> np.ndarray:
    gray: Optional[np.ndarray] = None
    try:
        with Image.open(BytesIO(image_bytes)) as pil_img:
            transposed = ImageOps.exif_transpose(pil_img)
            gray = np.array(transposed.convert("L"), dtype=np.uint8)
    except Exception:
        gray = None

    if gray is None:
        arr = np.frombuffer(image_bytes, dtype=np.uint8)
        img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if img is None:
            raise ValueError("Unable to decode image file for OCR")
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

    _, w = gray.shape[:2]
    if w < 1100:
        scale = min(3.0, 2100.0 / max(w, 1))
        gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    elif w < 1400:
        scale = min(2.0, 1400.0 / max(w, 1))
        gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    return gray


def _min_channel_upscaled(image_bytes: bytes) -> Optional[np.ndarray]:
    """Converts RGB to minimum channel so colored (blue) hyperlinks stay dark ink."""
    try:
        with Image.open(BytesIO(image_bytes)) as pil_img:
            transposed = ImageOps.exif_transpose(pil_img)
            rgb = np.array(transposed.convert("RGB"), dtype=np.uint8)
        dark_ink = np.min(rgb, axis=2)
        _, w = dark_ink.shape[:2]
        if w < 1100:
            scale = min(3.0, 2100.0 / max(w, 1))
            dark_ink = cv2.resize(dark_ink, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
        elif w < 1400:
            scale = min(2.0, 1400.0 / max(w, 1))
            dark_ink = cv2.resize(dark_ink, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
        return dark_ink
    except Exception:
        return None


def _correct_orientation_osd(gray: np.ndarray) -> Tuple[np.ndarray, int]:
    """Correct 90/180/270-degree rotation using Tesseract OSD when confident."""
    h, w = gray.shape[:2]
    if h < 120 or w < 120 or float(np.std(gray)) < 5.0:
        return gray, 0

    try:
        osd = pytesseract.image_to_osd(gray, output_type=pytesseract.Output.DICT)
        rotate_deg = int(osd.get("rotate", 0) or 0)
        conf = float(osd.get("orientation_conf", 0.0) or 0.0)
        if conf < 1.5 or rotate_deg not in (90, 180, 270):
            return gray, 0
        if rotate_deg == 90:
            return cv2.rotate(gray, cv2.ROTATE_90_CLOCKWISE), 90
        if rotate_deg == 180:
            return cv2.rotate(gray, cv2.ROTATE_180), 180
        return cv2.rotate(gray, cv2.ROTATE_90_COUNTERCLOCKWISE), 270
    except Exception:
        return gray, 0


def _deskew_small_angle(gray: np.ndarray) -> Tuple[np.ndarray, float]:
    """Estimate small document skew from horizontal text lines and deskew cleanly."""
    if float(np.std(gray)) < 5.0:
        return gray, 0.0

    try:
        blurred = cv2.GaussianBlur(gray, (5, 5), 0)
        _, binary_inv = cv2.threshold(
            blurred, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU
        )
        # Merge adjacent characters along reading lines so fitLine measures line slope.
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (25, 3))
        dilated = cv2.dilate(binary_inv, kernel, iterations=1)
        contours, _ = cv2.findContours(dilated, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        angles = []
        for cnt in contours:
            _, _, bw, bh = cv2.boundingRect(cnt)
            if bw < 60 or bh < 6 or bw < bh * 2.0:
                continue
            vx, vy, _, _ = cv2.fitLine(cnt, cv2.DIST_L2, 0, 0.01, 0.01)
            angle = math.degrees(math.atan2(float(vy[0]), float(vx[0])))
            if angle > 45.0:
                angle -= 90.0
            elif angle < -45.0:
                angle += 90.0
            if -15.0 <= angle <= 15.0:
                angles.append(angle)

        if len(angles) < 3:
            return gray, 0.0

        median_angle = float(np.median(angles))
        if abs(median_angle) < 0.5:
            return gray, 0.0

        h, w = gray.shape[:2]
        center = (w / 2.0, h / 2.0)
        rot_mat = cv2.getRotationMatrix2D(center, median_angle, 1.0)
        cos_v = abs(rot_mat[0, 0])
        sin_v = abs(rot_mat[0, 1])
        new_w = int((h * sin_v) + (w * cos_v))
        new_h = int((h * cos_v) + (w * sin_v))
        rot_mat[0, 2] += (new_w / 2.0) - center[0]
        rot_mat[1, 2] += (new_h / 2.0) - center[1]

        deskewed = cv2.warpAffine(
            gray,
            rot_mat,
            (new_w, new_h),
            flags=cv2.INTER_CUBIC,
            borderMode=cv2.BORDER_CONSTANT,
            borderValue=255,
        )
        return deskewed, round(median_angle, 2)
    except Exception:
        return gray, 0.0


def preprocess_image_for_ocr(image_bytes: bytes) -> np.ndarray:
    gray = _grayscale_upscaled(image_bytes)
    gray, _ = _deskew_small_angle(gray)
    denoised = cv2.medianBlur(gray, 3)
    thresh = cv2.adaptiveThreshold(
        denoised, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 31, 11
    )
    return thresh


def extract_text_from_image_bytes(image_bytes: bytes) -> Dict[str, Any]:
    _configure_tesseract()
    result: Dict[str, Any] = {
        "text": "",
        "method": "ocr",
        "extraction_method": "ocr",
        "ocr_available": True,
        "error": None,
        "image_info": {},
        "metadata": {},
        "rotation_corrected_deg": 0.0,
    }
    try:
        with Image.open(BytesIO(image_bytes)) as pil_img:
            info = {
                "format": pil_img.format,
                "width": pil_img.width,
                "height": pil_img.height,
                "mode": pil_img.mode,
            }
            result["image_info"] = info
            result["metadata"] = info
    except Exception as exc:
        result["error"] = f"Invalid image header: {exc}"
        return result

    gray_img: Optional[np.ndarray] = None
    best_text = ""

    try:
        gray_img = _grayscale_upscaled(image_bytes)
        gray_img, osd_deg = _correct_orientation_osd(gray_img)
        gray_img, skew_deg = _deskew_small_angle(gray_img)
        result["rotation_corrected_deg"] = round(float(osd_deg) + float(skew_deg), 2)

        # Pass 1: Clean grayscale with auto page segmentation (best for screenshots & clean scans)
        best_text = (pytesseract.image_to_string(gray_img, config="--psm 3") or "").strip()

        # Pass 1b: Color-ink pass when email/URL missing or low-res JPEG (keeps blue underlined links crisp)
        has_email = bool(re.search(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}", best_text))
        has_url = bool(re.search(r"(?:https?://|www\.)[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}", best_text))
        img_w = int((result.get("image_info") or {}).get("width") or 1200)
        if (not has_email or not has_url or img_w < 1000) and float(np.std(gray_img)) >= 5.0:
            min_ink = _min_channel_upscaled(image_bytes)
            if min_ink is not None:
                if osd_deg == 90:
                    min_ink = cv2.rotate(min_ink, cv2.ROTATE_90_CLOCKWISE)
                elif osd_deg == 180:
                    min_ink = cv2.rotate(min_ink, cv2.ROTATE_180)
                elif osd_deg == 270:
                    min_ink = cv2.rotate(min_ink, cv2.ROTATE_90_COUNTERCLOCKWISE)
                ink_text = (pytesseract.image_to_string(min_ink, config="--psm 3") or "").strip()
                if ink_text:
                    extra_contact_lines = [
                        ln.strip()
                        for ln in ink_text.splitlines()
                        if ln.strip()
                        and ("@" in ln or ".com" in ln.lower() or ".in" in ln.lower() or "www." in ln.lower())
                        and ln.strip().lower() not in best_text.lower()
                    ]
                    if extra_contact_lines and best_text:
                        best_text = f"{best_text}\n" + "\n".join(extra_contact_lines)
                    elif len(ink_text) > len(best_text):
                        best_text = ink_text

        # Pass 2: Adaptive threshold with noise removal for noisy/low-contrast photos
        if len(best_text) < 80:
            denoised = cv2.medianBlur(gray_img, 3)
            thresh = cv2.adaptiveThreshold(
                denoised, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 31, 11
            )
            alt_text = (pytesseract.image_to_string(thresh, config="--psm 6") or "").strip()
            if len(alt_text) > len(best_text):
                best_text = alt_text

        # Pass 3: Supplement with Windows OCR if Tesseract output is still sparse
        if len(best_text) < 30:
            win_text = _windows_builtin_ocr(gray_img)
            if win_text and len(win_text) > len(best_text):
                best_text = win_text
                result["method"] = "windows_ocr"
                result["extraction_method"] = "windows_ocr"

        result["text"] = best_text
        if not result["text"]:
            result["error"] = "OCR completed but no readable text was detected in the image."
    except pytesseract.TesseractNotFoundError:
        target = gray_img if gray_img is not None else preprocess_image_for_ocr(image_bytes)
        win_text = _windows_builtin_ocr(target)
        if win_text:
            result["text"] = win_text
            result["method"] = "windows_ocr"
            result["extraction_method"] = "windows_ocr"
            result["ocr_available"] = True
        else:
            result["ocr_available"] = False
            result["error"] = (
                "Tesseract OCR binary is not installed or not configured in TESSERACT_CMD."
            )
            logger.warning(result["error"])
    except Exception as exc:
        result["error"] = f"OCR extraction failed: {exc}"
        logger.exception("Image OCR failed")

    return result


def extract_text_from_image_file(file_path: str) -> Dict[str, Any]:
    with open(file_path, "rb") as f:
        return extract_text_from_image_bytes(f.read())
