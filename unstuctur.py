import os
import asyncio
import logging
import sys
import json
from typing import List, Dict, Any, Optional, Tuple, Set, Union
import uuid
from datetime import datetime, timezone
from contextlib import asynccontextmanager
from enum import Enum
from dataclasses import dataclass
import io

# FastAPI
from fastapi import FastAPI, HTTPException, status, UploadFile, File, Form, Path, BackgroundTasks, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel

# External Libraries
try:
    from dotenv import load_dotenv
    _dotenv_available = True
except ImportError:
    _dotenv_available = False

import google.generativeai as genai
from qdrant_client import QdrantClient, models
import fitz  # PyMuPDF
from PIL import Image
import requests
import httpx
import aiofiles
from urllib.parse import urljoin

# S3 (optional)
try:
    import aioboto3
    _s3_available = True
except ImportError:
    _s3_available = False
import aiohttp

# Unstructured (optional)
try:
    from unstructured.partition.pdf import partition_pdf
    _unstructured_available = True
except Exception:
    _unstructured_available = False
    logging.warning("unstructured.partition.pdf ไม่พร้อมใช้งาน จะใช้ PyMuPDF/ pdftext แทนในการดึงภาพ/โครงสร้าง")

# pdftext (optional; layout/ROI extractor)
try:
    import pdftext  # ปรับตามแพ็กเกจที่ติดตั้งจริง
    _pdftext_available = True
except Exception:
    _pdftext_available = False
    logging.warning("pdftext package ไม่พร้อมใช้งาน จะ fallback เป็น PyMuPDF rawdict")

# Typhoon OCR (เป็น optional)
try:
    from typhoon_ocr import ocr_document  # type: ignore
    _typhoon_ocr_available = True
except ImportError:
    _typhoon_ocr_available = False
    logging.warning("typhoon-ocr package ไม่ได้ติดตั้ง, จะใช้เฉพาะ Gemini")

# --- Logging Configuration ---
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# --- Environment Variable Loading ---
dotenv_path_key = os.path.join(os.path.dirname(__file__), 'key.env')
if os.path.exists(dotenv_path_key):
    load_dotenv(dotenv_path=dotenv_path_key)
    logger.info("โหลดตัวแปรสภาพแวดล้อมจาก key.env แล้ว")
else:
    load_dotenv()

# API Keys และ URLs
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
TYPHOON_API_KEY = os.getenv("TYPHOON_API_KEY")
QDRANT_URL = os.getenv("QDRANT_URL")
QDRANT_API_KEY = os.getenv("QDRANT_API_KEY")
LIBRARY_API_TOKEN = os.getenv("LIBRARY_API_TOKEN")
LIBRARY_API_BASE_URL = os.getenv("LIBRARY_API_BASE_URL", "https://library-storage.agilesoftgroup.com")
N8N_WEBHOOK_URL = os.getenv("N8N_WEBHOOK_URL")

# S3 Configuration
S3_UPLOAD_ENABLED = os.getenv("S3_UPLOAD_ENABLED", "false").lower() in ("1", "true", "yes")
AWS_ACCESS_KEY_ID = os.getenv("AWS_ACCESS_KEY_ID")
AWS_SECRET_ACCESS_KEY = os.getenv("AWS_SECRET_ACCESS_KEY")
AWS_REGION = os.getenv("AWS_REGION")
S3_BUCKET_NAME = os.getenv("S3_BUCKET_NAME")
S3_DIRECTORY = os.getenv("S3_DIRECTORY", "Library")

# --- Global Settings ---
CONCURRENCY = int(os.getenv("CONCURRENCY", "30"))
PAGE_CONCURRENCY = int(os.getenv("PAGE_CONCURRENCY", "30"))
OCR_DPI = int(os.getenv("OCR_DPI", "600"))
CHUNK_SIZE = int(os.getenv("CHUNK_SIZE", "1000"))
CHUNK_OVERLAP = int(os.getenv("CHUNK_OVERLAP", "300"))
QDRANT_VECTOR_SIZE = int(os.getenv("QDRANT_VECTOR_SIZE", "1024"))

# เพิ่ม semaphore แยกสำหรับ unstructured
UNSTRUCTURED_WORKERS = int(os.getenv("UNSTRUCTURED_WORKERS", "2"))
unstructured_semaphore = asyncio.Semaphore(UNSTRUCTURED_WORKERS)

# Worker Pool Settings
TYPHOON_WORKERS = int(os.getenv("TYPHOON_WORKERS", "20"))
GEMINI_WORKERS = int(os.getenv("GEMINI_WORKERS", "10"))

OLLAMA_EMBEDDING_URL = os.getenv("OLLAMA_EMBEDDING_URL")
OLLAMA_EMBEDDING_MODEL_NAME = os.getenv("OLLAMA_EMBEDDING_MODEL_NAME")
FALLBACK_EMBEDDING_URL = os.getenv("FALLBACK_EMBEDDING_URL")
FALLBACK_EMBEDDING_MODEL_NAME = os.getenv("FALLBACK_EMBEDDING_MODEL_NAME")

JOB_STATUS_FILE = os.getenv("JOB_STATUS_FILE", "job_status.json")
job_status_lock = asyncio.Lock()

# --- Markdown export settings ---
MD_OUTPUT_DIR = os.getenv("MD_OUTPUT_DIR", "md_outputs")
SAVE_MD_ENABLED = os.getenv("SAVE_MD_ENABLED", "true").lower() in ("1", "true", "yes")
os.makedirs(MD_OUTPUT_DIR, exist_ok=True)

# Image file export
SAVE_IMAGES_ENABLED = os.getenv("SAVE_IMAGES_ENABLED", "true").lower() in ("1", "true", "yes")
IMAGES_OUTPUT_DIR = os.path.join(MD_OUTPUT_DIR, "images")
os.makedirs(IMAGES_OUTPUT_DIR, exist_ok=True)

# Image extraction/description settings
USE_UNSTRUCTURED_IMAGES = os.getenv("USE_UNSTRUCTURED_IMAGES", "true").lower() in ("1", "true", "yes")
IMAGE_DESC_ENABLED = os.getenv("IMAGE_DESC_ENABLED", "true").lower() in ("1", "true", "yes")

# NEW: เปิดคำอธิบายภาพสำหรับรูปทุกชนิด (รวม chart/diagram/table)
IMAGE_DESC_FOR_ALL = os.getenv("IMAGE_DESC_FOR_ALL", "true").lower() in ("1", "true", "yes")

# Vision table fallback settings
VISION_TABLE_FULLPAGE_FALLBACK = os.getenv("VISION_TABLE_FULLPAGE_FALLBACK", "true").lower() in ("1", "true", "yes")

# --- Idle Monitor Settings ---
IDLE_THRESHOLD_SECONDS = int(os.getenv("IDLE_THRESHOLD_SECONDS", "1800"))
IDLE_CHECK_INTERVAL_SECONDS = int(os.getenv("IDLE_CHECK_INTERVAL_SECONDS", "60"))

# Idle state
LAST_ACTIVITY_AT = datetime.now(timezone.utc)
last_activity_lock = asyncio.Lock()
idle_notified = False
idle_watchdog_task: Optional[asyncio.Task] = None

# --- OCR System Classes ---
class OCRProvider(Enum):
    TYPHOON = "typhoon"
    GEMINI = "gemini"

@dataclass
class OCRTask:
    task_id: str
    page_num: int
    image: Image.Image
    file_name: str
    collection_name: str
    retry_count: int = 0
    max_retries: int = 3
    preferred_provider: Optional[OCRProvider] = None
    temp_image_path: Optional[str] = None

@dataclass
class OCRResult:
    task_id: str
    success: bool
    text: str = ""
    provider_used: Optional[OCRProvider] = None
    error: Optional[str] = None

class DualOCRManager:
    def __init__(self):
        self.typhoon_queue: asyncio.Queue[OCRTask] = asyncio.Queue()
        self.gemini_queue: asyncio.Queue[OCRTask] = asyncio.Queue()
        self.pending: Dict[str, asyncio.Future] = {}
        self.typhoon_workers: List[asyncio.Task] = []
        self.gemini_workers: List[asyncio.Task] = []
        self.typhoon_success_count = 0
        self.typhoon_error_count = 0
        self.gemini_success_count = 0
        self.gemini_error_count = 0
        self.vision_model: Optional[genai.GenerativeModel] = None
        self.running = False
        self.temp_dir = os.path.join(os.path.dirname(__file__), "temp_ocr_images")
        os.makedirs(self.temp_dir, exist_ok=True)

    async def _enqueue_by_preference(self, task: OCRTask):
        if task.preferred_provider == OCRProvider.GEMINI:
            await self.gemini_queue.put(task)
            return
        if task.preferred_provider == OCRProvider.TYPHOON:
            if _typhoon_ocr_available:
                await self.typhoon_queue.put(task)
            else:
                await self.gemini_queue.put(task)
            return
        if _typhoon_ocr_available:
            await self.typhoon_queue.put(task)
        else:
            await self.gemini_queue.put(task)

    async def initialize(self):
        global _typhoon_ocr_available
        try:
            genai.configure(api_key=GEMINI_API_KEY)
            self.vision_model = genai.GenerativeModel('gemini-2.5-flash')
            response = await asyncio.to_thread(self.vision_model.generate_content, "test vision model connectivity")
            if not response.text:
                raise Exception("Gemini Vision model test returned no text.")
            logger.info("เชื่อมต่อ Gemini Vision Model สำเร็จ")
        except Exception as e:
            logger.error(f"เชื่อมต่อ Gemini Vision Model ล้มเหลว: {e}")
            raise

        if _typhoon_ocr_available:
            try:
                if TYPHOON_API_KEY:
                    os.environ["TYPHOON_OCR_API_KEY"] = TYPHOON_API_KEY

                async def _test_typhoon_ocr():
                    test_image = Image.new('RGB', (100, 100), color='white')
                    temp_path = os.path.join(self.temp_dir, f"test_{uuid.uuid4().hex}.png")
                    try:
                        test_image.save(temp_path)
                        result = await asyncio.to_thread(ocr_document, pdf_or_image_path=temp_path, task_type="default")
                        if not isinstance(result, str):
                            raise Exception(f"Unexpected result type: {type(result)}")
                        logger.info("Typhoon OCR test สำเร็จ")
                    finally:
                        if os.path.exists(temp_path):
                            os.remove(temp_path)

                await _test_typhoon_ocr()
                logger.info("Typhoon OCR Package พร้อมใช้งาน")
            except Exception as e:
                logger.error(f"Typhoon OCR Package เกิดข้อผิดพลาด: {e}")
                _typhoon_ocr_available = False
        else:
            logger.warning("Typhoon OCR Package ไม่พร้อมใช้งาน, จะใช้เฉพาะ Gemini")

    async def start_workers(self):
        if self.running:
            return
        self.running = True
        if _typhoon_ocr_available:
            for i in range(TYPHOON_WORKERS):
                task = asyncio.create_task(self._typhoon_worker(f"typhoon-{i}"))
                self.typhoon_workers.append(task)
        for i in range(GEMINI_WORKERS):
            task = asyncio.create_task(self._gemini_worker(f"gemini-{i}"))
            self.gemini_workers.append(task)
        logger.info(f"เริ่ม OCR Workers: {len(self.typhoon_workers)} Typhoon, {len(self.gemini_workers)} Gemini")

    async def stop_workers(self):
        if not self.running:
            return
        self.running = False
        all_workers = self.typhoon_workers + self.gemini_workers
        for worker in all_workers:
            worker.cancel()
        await asyncio.gather(*all_workers, return_exceptions=True)
        try:
            import shutil
            if os.path.exists(self.temp_dir):
                shutil.rmtree(self.temp_dir)
        except Exception as e:
            logger.warning(f"ไม่สามารถลบโฟลเดอร์ temp: {e}")
        logger.info("หยุด OCR Workers แล้ว")

    async def _finalize_failure(self, task: OCRTask, provider: OCRProvider, error_msg: str):
        result = OCRResult(task_id=task.task_id, success=False, error=error_msg, provider_used=provider)
        fut = self.pending.pop(task.task_id, None)
        if fut and not fut.done():
            fut.set_result(result)

    async def _typhoon_worker(self, worker_id: str):
        logger.info(f"เริ่ม Typhoon Worker: {worker_id}")
        while self.running:
            try:
                task = await self.typhoon_queue.get()
                await mark_activity(f"worker:{worker_id}:got_task")
                logger.info(f"[{worker_id}] รับ task {task.task_id} (หน้า {task.page_num})")
                result = await self._perform_typhoon_ocr(task, worker_id)
                if result is not None:
                    fut = self.pending.pop(task.task_id, None)
                    if fut and not fut.done():
                        fut.set_result(result)
                    await mark_activity(f"worker:{worker_id}:done_task")
                self.typhoon_queue.task_done()
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"[{worker_id}] เกิดข้อผิดพลาด: {e}")
                if 'task' in locals():
                    await self._finalize_failure(task, OCRProvider.TYPHOON, str(e))
                    self.typhoon_queue.task_done()

    async def _gemini_worker(self, worker_id: str):
        logger.info(f"เริ่ม Gemini Worker: {worker_id}")
        while self.running:
            try:
                task = await self.gemini_queue.get()
                await mark_activity(f"worker:{worker_id}:got_task")
                logger.info(f"[{worker_id}] รับ task {task.task_id} (หน้า {task.page_num})")
                result = await self._perform_gemini_ocr(task, worker_id)
                if result is not None:
                    fut = self.pending.pop(task.task_id, None)
                    if fut and not fut.done():
                        fut.set_result(result)
                    await mark_activity(f"worker:{worker_id}:done_task")
                self.gemini_queue.task_done()
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"[{worker_id}] เกิดข้อผิดพลาด: {e}")
                if 'task' in locals():
                    await self._finalize_failure(task, OCRProvider.GEMINI, str(e))
                    self.gemini_queue.task_done()

    async def _perform_typhoon_ocr(self, task: OCRTask, worker_id: str) -> Optional[OCRResult]:
        try:
            temp_path = os.path.join(self.temp_dir, f"{task.task_id}.png")
            task.image.save(temp_path)
            task.temp_image_path = temp_path
            extracted_text = await asyncio.to_thread(ocr_document, pdf_or_image_path=temp_path, task_type="default")
            self.typhoon_success_count += 1
            logger.info(f"[{worker_id}] Typhoon OCR สำเร็จ สำหรับ {task.task_id}")
            return OCRResult(task_id=task.task_id, success=True, text=extracted_text, provider_used=OCRProvider.TYPHOON)
        except Exception as e:
            self.typhoon_error_count += 1
            logger.error(f"[{worker_id}] Typhoon OCR ล้มเหลว {task.task_id}: {e}")
            if task.retry_count < task.max_retries:
                task.retry_count += 1
                task.preferred_provider = OCRProvider.GEMINI
                await self.gemini_queue.put(task)
                logger.info(f"[{worker_id}] ส่ง {task.task_id} ไป retry ด้วย Gemini (retry={task.retry_count})")
                return None
            return OCRResult(task_id=task.task_id, success=False, error=str(e), provider_used=OCRProvider.TYPHOON)
        finally:
            if task.temp_image_path and os.path.exists(task.temp_image_path):
                try:
                    os.remove(task.temp_image_path)
                except Exception as e:
                    logger.warning(f"ไม่สามารถลบไฟล์ temp {task.temp_image_path}: {e}")

    async def _perform_gemini_ocr(self, task: OCRTask, worker_id: str) -> Optional[OCRResult]:
        try:
            ocr_prompt = [
                task.image,
                """Extract all text from this image and reproduce it as close to the original layout as possible.
- Preserve reading order, line breaks, spacing, indentation, headings, lists, numbering, and bullet points.
- If any part is a table, render it as GitHub-Flavored Markdown (GFM) with header row(s) and --- separators.
  Repeat merged header/content as needed; do not summarize or infer.
- Keep mathematical expressions, symbols, units, superscripts/subscripts, and footnotes as they appear.
- Return only the reconstructed content. No extra explanations. No code fences."""
            ]
            response = await asyncio.to_thread(self.vision_model.generate_content, ocr_prompt)
            extracted_text = response.text or ""
            self.gemini_success_count += 1
            logger.info(f"[{worker_id}] Gemini OCR สำเร็จ สำหรับ {task.task_id}")
            return OCRResult(task_id=task.task_id, success=True, text=extracted_text, provider_used=OCRProvider.GEMINI)
        except Exception as e:
            self.gemini_error_count += 1
            logger.error(f"[{worker_id}] Gemini OCR ล้มเหลว {task.task_id}: {e}")
            if task.retry_count < task.max_retries and _typhoon_ocr_available:
                task.retry_count += 1
                task.preferred_provider = OCRProvider.TYPHOON
                await self.typhoon_queue.put(task)
                logger.info(f"[{worker_id}] ส่ง {task.task_id} ไป retry ด้วย Typhoon (retry={task.retry_count})")
                return None
            return OCRResult(task_id=task.task_id, success=False, error=str(e), provider_used=OCRProvider.GEMINI)

    async def submit_ocr_task(self, task: OCRTask) -> OCRResult:
        loop = asyncio.get_running_loop()
        fut = loop.create_future()
        self.pending[task.task_id] = fut
        await self._enqueue_by_preference(task)
        await mark_activity("ocr:submit_task")
        return await fut

    def get_stats(self) -> Dict[str, Any]:
        return {
            "typhoon": {
                "success": self.typhoon_success_count,
                "error": self.typhoon_error_count,
                "active_workers": len([w for w in self.typhoon_workers if not w.done()]),
                "available": _typhoon_ocr_available
            },
            "gemini": {
                "success": self.gemini_success_count,
                "error": self.gemini_error_count,
                "active_workers": len([w for w in self.gemini_workers if not w.done()])
            },
            "queue_size": self.typhoon_queue.qsize() + self.gemini_queue.qsize()
        }

# --- Global Client Instances ---
vision_model: Optional[genai.GenerativeModel] = None
qdrant_client: Optional[QdrantClient] = None
semaphore_embedding_call: Optional[asyncio.Semaphore] = None
page_processing_semaphore: Optional[asyncio.Semaphore] = None

# OCR Manager Instance
ocr_manager: Optional[DualOCRManager] = None

# Embedding HTTP session (aiohttp)
embedding_http_session: Optional[aiohttp.ClientSession] = None

# --- Activity / Webhook / Idle ---
async def notify_startup():
    if not N8N_WEBHOOK_URL:
        logger.warning("[Startup] ไม่ได้ตั้งค่า N8N_WEBHOOK_URL, ข้ามการส่ง notification")
        return
    startup_webhook_url = f"{N8N_WEBHOOK_URL}"
    logger.info(f"กำลังส่ง Startup Webhook notification ไปที่: {startup_webhook_url}")
    payload = {
        "status": "online",
        "message": "PDF Processing Service has started successfully.",
        "timestamp": datetime.now(timezone.utc).isoformat()
    }
    try:
        async with httpx.AsyncClient() as client:
            response = await client.post(startup_webhook_url, json=payload, timeout=30)
            response.raise_for_status()
            logger.info(f"ส่ง Startup Webhook notification สำเร็จ! Status: {response.status_code}")
    except httpx.RequestError as e:
        logger.error(f"เกิดข้อผิดพลาดในการเชื่อมต่อเพื่อส่ง Startup Webhook: {e}")
    except httpx.HTTPStatusError as e:
        logger.error(f"Startup Webhook URL ตอบกลับด้วยสถานะผิดพลาด: {e.response.status_code} - {e.response.text}")

async def mark_activity(source: str = ""):
    global LAST_ACTIVITY_AT, idle_notified
    async with last_activity_lock:
        LAST_ACTIVITY_AT = datetime.now(timezone.utc)
        idle_notified = False

async def idle_watchdog():
    global idle_notified
    logger.info(f"[Idle] Idle watchdog เริ่มทำงาน (threshold={IDLE_THRESHOLD_SECONDS}s, interval={IDLE_CHECK_INTERVAL_SECONDS}s)")
    while True:
        try:
            await asyncio.sleep(IDLE_CHECK_INTERVAL_SECONDS)
            now = datetime.now(timezone.utc)
            async with last_activity_lock:
                last_ts = LAST_ACTIVITY_AT
            idle_secs = int((now - last_ts).total_seconds())
            queue_empty = True
            pending_tasks = 0
            if ocr_manager is not None:
                stats = ocr_manager.get_stats()
                pending_tasks = len(ocr_manager.pending)
                queue_empty = (stats.get("queue_size", 0) == 0) and (pending_tasks == 0)
            if queue_empty and idle_secs >= IDLE_THRESHOLD_SECONDS and not idle_notified:
                await notify_startup()
                idle_notified = True
                logger.info(f"[Idle] ส่ง Webhook แบบ startup เนื่องจากว่างงาน {idle_secs} วินาที")
        except asyncio.CancelledError:
            logger.info("[Idle] Idle watchdog ถูกยกเลิก")
            break
        except Exception as e:
            logger.error(f"[Idle] Idle watchdog error: {e}", exc_info=True)

# --- Markdown/Structured helpers ---
def _safe_filename(name: str) -> str:
    keep = "-_.() []"
    cleaned = "".join(c for c in (name or "") if c.isalnum() or c in keep).strip()
    return cleaned or f"doc_{uuid.uuid4().hex}"

def _strip_code_fences(s: str) -> str:
    if not isinstance(s, str):
        return ""
    s = s.strip()
    if s.startswith("```"):
        s = s.strip("`").strip()
        if "\n" in s:
            s = s.split("\n", 1)[1]
        s = s.strip("`").strip()
    return s

def reconstruct_page_text_from_blocks(page: fitz.Page) -> str:
    try:
        blocks = page.get_text("blocks") or []
        blocks_sorted = sorted(blocks, key=lambda b: (round(b[1], 1), round(b[0], 1)))
        texts = []
        for b in blocks_sorted:
            t = (b[4] or "").rstrip()
            if t:
                texts.append(t)
        return "\n\n".join(texts).strip()
    except Exception:
        return page.get_text() or ""

def format_tables_to_markdown(text: str) -> str:
    if not text:
        return text
    lines = text.splitlines()
    out_lines = []
    block = []

    def flush_block():
        nonlocal out_lines, block
        if len(block) < 2:
            out_lines.extend(block)
            block = []
            return
        cols_count = []
        cols_rows = []
        for ln in block:
            parts = [p for p in ln.split("\t") if p.strip()] if "\t" in ln else []
            if len(parts) < 2:
                parts = [p for p in ln.replace("\t", "    ").split("  ") if p.strip()]
            cols_rows.append([p.strip() for p in parts])
            cols_count.append(len(parts))
        if cols_count and min(cols_count) >= 2:
            header = cols_rows[0]
            out_lines.append("| " + " | ".join(header) + " |")
            out_lines.append("| " + " | ".join(["---"] * len(header)) + " |")
            for row in cols_rows[1:]:
                if len(row) < len(header):
                    row = row + [""] * (len(header) - len(row))
                out_lines.append("| " + " | ".join(row) + " |")
        else:
            out_lines.extend(block)
        block = []

    for ln in lines:
        if ("\t" in ln) or ("  " in ln):
            block.append(ln)
        else:
            if block:
                flush_block()
            out_lines.append(ln)
    if block:
        flush_block()
    return "\n".join(out_lines)

def canonicalize_chart_for_embedding(chart_json: Dict[str, Any]) -> str:
    ctype = (chart_json.get("chart_type") or "chart").strip()
    title = (chart_json.get("title") or "").strip()
    cats = ",".join((chart_json.get("x_axis") or {}).get("categories") or [])
    series_texts = []
    for s in chart_json.get("series") or []:
        name = s.get("name") or ""
        ys = [str(p.get("y", 0) or 0) for p in (s.get("points") or [])]
        series_texts.append(f"{name}=[{','.join(ys)}]")
    series_join = "; ".join(series_texts)
    return f"chart: type={ctype}; title={title}; x={cats}; {series_join}"

async def async_create_point_with_custom_pagecontent(
    embedding_text: str,
    pagecontent_text: str,
    metadata: Dict[str, Any]
) -> Optional[models.PointStruct]:
    chunk_id = metadata.get("chunk_id") or str(uuid.uuid4())
    try:
        uuid.UUID(str(chunk_id))
        chunk_id_str = str(chunk_id)
    except Exception:
        chunk_id_str = str(uuid.uuid5(uuid.NAMESPACE_URL, str(chunk_id)))
        metadata["chunk_id"] = chunk_id_str
    emb = await async_generate_embedding([embedding_text])
    if not (emb and emb[0]):
        return None
    payload = {"pageContent": pagecontent_text, "metadata": metadata}
    return models.PointStruct(id=chunk_id_str, vector=emb[0], payload=payload)

def _is_table_like_text(text: str) -> bool:
    if not text:
        return False
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if len(lines) < 2:
        return False
    hits = sum(1 for ln in lines if ("\t" in ln) or ("  " in ln))
    return hits >= max(2, len(lines)//2)

def _rect_from_bbox(bbox: List[float]) -> fitz.Rect:
    x0, y0, x1, y1 = bbox
    return fitz.Rect(x0, y0, x1, y1)

async def _crop_region_to_image(page: fitz.Page, rect: fitz.Rect, scale: float = 3.5, pad: float = 10.0) -> Image.Image:
    page_rect = page.rect
    r = fitz.Rect(rect)
    r.x0 = max(page_rect.x0, r.x0 - pad)
    r.y0 = max(page_rect.y0, r.y0 - pad)
    r.x1 = min(page_rect.x1, r.x1 + pad)
    r.y1 = min(page_rect.y1, r.y1 + pad)
    pix = await asyncio.to_thread(page.get_pixmap, matrix=fitz.Matrix(scale, scale), clip=r)
    img_bytes = await asyncio.to_thread(pix.tobytes, "png")
    return Image.open(io.BytesIO(img_bytes)).convert("RGB")

# ==== Gemini JSON helpers ====
async def gemini_json_from_image(image: Image.Image, system_instruction: str, user_instruction: str) -> Optional[Dict[str, Any]]:
    global ocr_manager
    model = ocr_manager.vision_model if (ocr_manager and ocr_manager.vision_model) else None
    if model is None:
        logger.warning("Gemini model is not available for structured extraction.")
        return None
    prompt = [image, f"{system_instruction}\n\n{user_instruction}\n\nReturn only JSON. No extra text."]
    try:
        resp = await asyncio.to_thread(model.generate_content, prompt)
        txt = _strip_code_fences(resp.text or "")
        try:
            return json.loads(txt)
        except Exception:
            start = txt.find("{"); end = txt.rfind("}")
            if start != -1 and end != -1 and end > start:
                candidate = txt[start:end+1]
                try:
                    return json.loads(candidate)
                except Exception:
                    pass
        return None
    except Exception as e:
        logger.warning(f"gemini_json_from_image failed: {e}")
        return None

# ==== Gemini Markdown Table from Image (relaxed validator + auto header) ====
def _normalize_markdown_tables(md: str) -> Optional[str]:
    lines = [ln.rstrip() for ln in (md or "").splitlines() if ln.strip()]
    if not lines:
        return None
    blocks = []
    cur = []
    for ln in lines:
        if "|" in ln:
            cur.append(ln)
        else:
            if cur:
                blocks.append(cur)
                cur = []
    if cur:
        blocks.append(cur)
    if not blocks:
        return None
    cleaned_blocks = []
    for tb in blocks:
        if len(tb) < 1:
            continue
        cols = [c.strip() for c in tb[0].strip().strip("|").split("|")]
        ncols = max(1, len(cols))
        sep = "| " + " | ".join(["---"] * ncols) + " |"
        if len(tb) == 1:
            tb_out = [tb[0], sep]
        else:
            second = tb[1]
            if ("---" not in second) or (second.count("|") < 2):
                tb_out = [tb[0], sep] + tb[1:]
            else:
                tb_out = tb
        cleaned_blocks.append("\n".join(tb_out))
    return "\n\n".join(cleaned_blocks) if cleaned_blocks else None

async def gemini_markdown_table_from_image(image: Image.Image) -> Optional[str]:
    global ocr_manager
    model = ocr_manager.vision_model if (ocr_manager and ocr_manager.vision_model) else None
    if model is None:
        return None
    system_inst = (
        "You are an expert at extracting tabular data from document images. "
        "Identify ALL tables and output them as GitHub-Flavored Markdown (GFM) tables. "
        "If there are multiple tables, separate them by a blank line. "
        "Preserve headers; if cells are merged, repeat header text as needed. "
        "Keep all cell content exactly as shown. Do not summarize."
    )
    user_inst = (
        "Return ONLY the Markdown table(s). No explanation, no code fences. "
        "If no table is present, return an empty string."
    )
    prompt = [image, f"{system_inst}\n\n{user_inst}"]
    try:
        resp = await asyncio.to_thread(model.generate_content, prompt)
        md = (resp.text or "").strip()
        md = _strip_code_fences(md)
        if "|" not in md:
            return None
        normalized = _normalize_markdown_tables(md)
        return normalized
    except Exception as e:
        logger.warning(f"gemini_markdown_table_from_image failed: {e}")
        return None

# ==== Extractors required by process_and_upsert_single_page ====
def extract_key_values_from_text(text: str) -> List[Dict[str, Any]]:
    if not text:
        return []
    import re
    kvs: List[Dict[str, Any]] = []
    pattern = re.compile(r"^\s*([A-Za-zก-๙0-9()./\-_%\s]{2,80})\s*[:=\-]\s*(.+?)\s*$")
    for line in text.splitlines():
        m = pattern.match(line)
        if m:
            key = m.group(1).strip()
            val = m.group(2).strip()
            if key and val:
                kvs.append({"key": key, "value": val})
    return kvs

async def classify_image_kind(image: Image.Image) -> str:
    system_inst = (
        "You are a document image classifier. "
        "Classify the image into one of: ['chart', 'diagram', 'table', 'photo', 'other']."
    )
    user_inst = "Respond JSON: {\"type\": \"chart|diagram|table|photo|other\", \"confidence\": 0-1}."
    data = await gemini_json_from_image(image, system_inst, user_inst)
    if isinstance(data, dict) and isinstance(data.get("type"), str):
        return data["type"].strip().lower()
    return "other"

async def extract_chart_structure(image: Image.Image) -> Optional[Dict[str, Any]]:
    system_inst = (
        "You are a chart data extractor. "
        "Extract precise structured data from charts (bar, line, pie, area, scatter)."
    )
    user_inst = (
        "Return JSON: {"
        "\"chart_type\": \"bar|line|pie|area|scatter|other\", "
        "\"title\": \"\", "
        "\"x_axis\": {\"label\": \"\", \"unit\": \"\", \"categories\": [\"...\"]}, "
        "\"y_axis\": {\"label\": \"\", \"unit\": \"\"}, "
        "\"series\": [{\"name\": \"\", \"points\": [{\"x\": \"cat-or-number\", \"y\": number, \"label\": \"\"}]}], "
        "\"legend\": [\"...\"], "
        "\"notes\": \"\", "
        "\"confidence\": 0-1}"
    )
    return await gemini_json_from_image(image, system_inst, user_inst)

async def extract_diagram_structure(image: Image.Image) -> Optional[Dict[str, Any]]:
    system_inst = (
        "You are a diagram/flowchart extractor. "
        "Extract nodes and edges with labels and types from the image."
    )
    user_inst = (
        "Return JSON: {"
        "\"nodes\": [{\"id\": \"n1\", \"label\": \"...\", \"type\": \"process|decision|terminator|data|entity|other\"}], "
        "\"edges\": [{\"source\": \"n1\", \"target\": \"n2\", \"label\": \"\"}], "
        "\"title\": \"\", "
        "\"notes\": \"\", "
        "\"confidence\": 0-1}"
    )
    return await gemini_json_from_image(image, system_inst, user_inst)

# --- pdftext integration helpers ---
@dataclass
class TextBlock:
    bbox: Tuple[float, float, float, float]
    text: str

@dataclass
class ImageROI:
    bbox: Tuple[float, float, float, float]
    image: Image.Image

def _join_blocks_to_text(blocks: List[TextBlock]) -> str:
    if not blocks:
        return ""
    blocks_sorted = sorted(blocks, key=lambda b: (round(b.bbox[1], 1), round(b.bbox[0], 1)))
    parts = []
    for b in blocks_sorted:
        t = (b.text or "").strip()
        if t:
            parts.append(t)
    return "\n\n".join(parts)

def _looks_like_table_block(tb: TextBlock) -> bool:
    return _is_table_like_text(tb.text)

async def _crop_bbox_to_image_pymupdf(page: fitz.Page, bbox: Tuple[float, float, float, float], scale: float = 3.0, pad: float = 8.0) -> Optional[Image.Image]:
    rect = fitz.Rect(*bbox)
    try:
        return await _crop_region_to_image(page, rect, scale=scale, pad=pad)
    except Exception:
        return None

async def extract_layout_via_pdftext(
    file_bytes: bytes,
    page_num: int,
    pymupdf_page: fitz.Page
) -> Tuple[List[TextBlock], List[ImageROI], List[Tuple[float, float, float, float]]]:
    text_blocks: List[TextBlock] = []
    image_rois: List[ImageROI] = []
    candidate_table_rois: List[Tuple[float, float, float, float]] = []
    # Fallback: ใช้ PyMuPDF rawdict
    try:
        rawdict = pymupdf_page.get_text("rawdict")
        blocks = rawdict.get("blocks") if isinstance(rawdict, dict) else []
        for b in blocks or []:
            btype = b.get("type", 0)
            bbox = tuple(b.get("bbox", [0, 0, 0, 0]))
            if btype == 0:
                lines = b.get("lines") or []
                txt = "\n".join("".join(s.get("text", "") for s in (ln.get("spans") or [])) for ln in lines).strip()
                text_blocks.append(TextBlock(bbox=bbox, text=txt))
            elif btype == 1:
                pil = await _crop_bbox_to_image_pymupdf(pymupdf_page, bbox, scale=3.0, pad=8.0)
                if pil is not None:
                    image_rois.append(ImageROI(bbox=bbox, image=pil))
        for tb in text_blocks:
            if _looks_like_table_block(tb):
                candidate_table_rois.append(tb.bbox)
    except Exception as e:
        logger.warning(f"[rawdict] อ่าน rawdict ล้มเหลว: {e}")
    return text_blocks, image_rois, candidate_table_rois

# --- Helper Functions for Job Status / Webhook ---
async def _read_job_statuses() -> Dict[str, Any]:
    async with job_status_lock:
        if not os.path.exists(JOB_STATUS_FILE):
            return {}
        async with aiofiles.open(JOB_STATUS_FILE, mode='r') as f:
            content = await f.read()
            if not content:
                return {}
            return json.loads(content)

async def _write_job_statuses(statuses: Dict[str, Any]):
    async with job_status_lock:
        async with aiofiles.open(JOB_STATUS_FILE, mode='w') as f:
            await f.write(json.dumps(statuses, indent=2))

async def update_job_status(file_path: str, status: str, details: Optional[Dict[str, Any]] = None):
    statuses = await _read_job_statuses()
    now_utc = datetime.now(timezone.utc).isoformat()
    if file_path not in statuses:
        statuses[file_path] = {"created_at": now_utc}
    statuses[file_path]["status"] = status
    statuses[file_path]["updated_at"] = now_utc
    if details:
        statuses[file_path].update(details)
    await _write_job_statuses(statuses)

async def notify_webhook(result_data: 'ProcessingResponse'):
    if not N8N_WEBHOOK_URL:
        logger.warning("[BG] ไม่ได้ตั้งค่า N8N_WEBHOOK_URL, ข้ามการส่ง notification")
        return
    logger.info(f"[BG] กำลังส่ง Webhook notification ไปที่: {N8N_WEBHOOK_URL}")
    try:
        async with httpx.AsyncClient() as client:
            response = await client.post(
                N8N_WEBHOOK_URL,
                json=json.loads(result_data.model_dump_json()),
                timeout=30
            )
            response.raise_for_status()
            logger.info(f"[BG] ส่ง Webhook notification สำเร็จ! Status: {response.status_code}")
    except httpx.RequestError as e:
        logger.error(f"[BG] เกิดข้อผิดพลาดในการเชื่อมต่อเพื่อส่ง Webhook: {e}")
    except httpx.HTTPStatusError as e:
        logger.error(f"[BG] Webhook URL ตอบกลับด้วยสถานะผิดพลาด: {e.response.status_code} - {e.response.text}")

# --- Other Helper Functions ---

# Helper: สร้าง PDF หน้าเดียวเป็น bytes
async def _single_page_pdf_bytes(doc: fitz.Document, page_index: int) -> bytes:
    def _make_bytes():
        tmp = fitz.open()
        try:
            tmp.insert_pdf(doc, from_page=page_index, to_page=page_index)
            return tmp.tobytes()
        finally:
            tmp.close()
    return await asyncio.to_thread(_make_bytes)

def parse_page_string(page_str: Optional[str]) -> Set[int]:
    if not page_str:
        return set()
    page_numbers = set()
    parts = page_str.split(',')
    for part in parts:
        part = part.strip()
        if not part:
            continue
        try:
            if '-' in part:
                start, end = map(int, part.split('-'))
                if start > end:
                    start, end = end, start
                page_numbers.update(range(start, end + 1))
            else:
                page_numbers.add(int(part))
        except ValueError:
            logger.warning(f"ไม่สามารถแปลงค่าหน้า '{part}' ได้ จะข้ามส่วนนี้ไป")
    return page_numbers

async def get_existing_page_numbers(collection_name: str, source_file_name: str) -> Set[int]:
    global qdrant_client
    if qdrant_client is None:
        return set()
    existing_pages = set()
    try:
        source_filter = models.Filter(
            must=[
                models.FieldCondition(key="metadata.source", match=models.MatchValue(value=source_file_name)),
                models.FieldCondition(key="metadata.content_type", match=models.MatchValue(value="text")),
            ]
        )
        next_offset = None
        while True:
            response, next_offset = await asyncio.to_thread(
                qdrant_client.scroll,
                collection_name=collection_name,
                scroll_filter=source_filter,
                limit=250,
                offset=next_offset,
                with_payload=True,
                with_vectors=False
            )
            for point in response:
                payload = point.payload or {}
                page_num = (payload.get("metadata") or {}).get("loc", {}).get("pageNumber")
                if page_num is not None:
                    existing_pages.add(page_num)
            if next_offset is None:
                break
        return existing_pages
    except Exception as e:
        logger.warning(f"เกิดข้อผิดพลาดขณะดึงข้อมูลหน้าที่มีอยู่: {e}. จะถือว่ายังไม่มีหน้าใดๆ")
        return set()

# --- Library Document Info Helpers ---
async def fetch_document_info(doc_id: Union[str, int]) -> Optional[Dict[str, Any]]:
    if not LIBRARY_API_TOKEN:
        logger.warning("LIBRARY_API_TOKEN ไม่ถูกตั้งค่า ไม่สามารถเรียกดูข้อมูลเอกสารได้")
        return None
    info_path = f"api/documents/{doc_id}"
    url = urljoin(LIBRARY_API_BASE_URL, info_path)
    headers = {"Authorization": f"Bearer {LIBRARY_API_TOKEN}"}
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.get(url, headers=headers)
            resp.raise_for_status()
            data = resp.json()
            if isinstance(data, dict):
                return data
            return None
    except httpx.HTTPError as e:
        logger.warning(f"เรียกดูข้อมูลเอกสาร {doc_id} ล้มเหลว: {e}")
        return None

def make_source_label_from_doc_info(doc_info: Dict[str, Any]) -> Optional[str]:
    if not doc_info:
        return None
    title = (doc_info.get("title") or "").strip()
    authors = doc_info.get("authors") or []
    first_author = (authors[0].strip() if authors else "")
    if title and first_author:
        return f"{title} - {first_author}"
    if title:
        return title
    return None

# --- Search/Download from Library ---
async def search_library_for_book(query: str) -> Optional[List[Dict[str, Any]]]:
    if not LIBRARY_API_BASE_URL:
        logger.error("LIBRARY_API_BASE_URL ไม่ถูกตั้งค่า")
        return None
    headers = {"Authorization": f"Bearer {LIBRARY_API_TOKEN}"} if LIBRARY_API_TOKEN else {}
    params = {"q": query}
    url = f"{LIBRARY_API_BASE_URL}/search"
    try:
        def _do():
            r = requests.get(url, headers=headers, params=params, timeout=30)
            r.raise_for_status()
            return r.json()
        data = await asyncio.to_thread(_do)
        if isinstance(data, dict) and "files" in data:
            return data["files"]
        return []
    except Exception as e:
        logger.error(f"ค้นหา Library ล้มเหลว: {e}")
        return None

async def download_book_from_library(file_path: str) -> Optional[Tuple[str, bytes]]:
    """ดาวน์โหลดไฟล์จาก Library API แบบทนทาน: retry, backoff, ตรวจสอบ Content-Length"""
    if not LIBRARY_API_BASE_URL:
        logger.error("LIBRARY_API_BASE_URL ไม่ถูกตั้งค่า")
        return None
    file_id = file_path
    download_path = f"api/documents/{file_id}/download"
    download_url = urljoin(LIBRARY_API_BASE_URL, download_path)
    headers = {"Authorization": f"Bearer {LIBRARY_API_TOKEN}"} if LIBRARY_API_TOKEN else {}
    logger.info(f"กำลังเริ่มดาวน์โหลดไฟล์ id '{file_id}' จาก URL: {download_url}")

    def _blocking_download_with_retries():
        import time
        from requests.adapters import HTTPAdapter
        from urllib3.util.retry import Retry

        max_attempts = 3
        session = requests.Session()
        retry_strategy = Retry(
            total=2,
            status_forcelist=[429, 500, 502, 503, 504],
            allowed_methods=["GET"],
            backoff_factor=1
        )
        adapter = HTTPAdapter(max_retries=retry_strategy)
        session.mount("http://", adapter)
        session.mount("https://", adapter)

        for attempt in range(1, max_attempts + 1):
            try:
                with session.get(download_url, headers=headers, stream=True, timeout=300) as r:
                    r.raise_for_status()
                    content_disp = r.headers.get('Content-Disposition', '')
                    filename = file_id
                    if 'filename=' in content_disp:
                        # support forms like: attachment; filename="name.pdf"
                        try:
                            filename = content_disp.split('filename=')[-1].strip().strip('"')
                        except Exception:
                            filename = file_id

                    total_expected = None
                    try:
                        if r.headers.get('Content-Length'):
                            total_expected = int(r.headers.get('Content-Length'))
                    except Exception:
                        total_expected = None

                    file_buf = io.BytesIO()
                    bytes_read = 0
                    chunk_size = 8192
                    last_log = -10
                    for chunk in r.iter_content(chunk_size=chunk_size):
                        if not chunk:
                            continue
                        file_buf.write(chunk)
                        bytes_read += len(chunk)
                        if total_expected:
                            pct = int((bytes_read / total_expected) * 100)
                            if pct >= last_log + 10:
                                logger.info(f"Downloading '{filename}': {pct}%")
                                last_log = pct

                    # verify length when header provided
                    if total_expected is not None and bytes_read != total_expected:
                        raise IOError(f"IncompleteRead({bytes_read} bytes read, {total_expected} expected)")

                    data = file_buf.getvalue()
                    logger.info(f"ดาวน์โหลดไฟล์ '{filename}' สำเร็จ ({bytes_read} bytes)")
                    return filename, data

            except Exception as e:
                logger.warning(f"ดาวน์โหลด attempt {attempt}/{max_attempts} ล้มเหลวสำหรับ id '{file_id}': {e}")
                if attempt < max_attempts:
                    sleep_seconds = 2 ** attempt
                    logger.info(f"รอ {sleep_seconds}s ก่อน retry...")
                    time.sleep(sleep_seconds)
                    continue
                logger.error(f"ดาวน์โหลดไฟล์ id '{file_id}' ล้มเหลวหลังจาก {max_attempts} attempts: {e}")
                return None
        return None

    return await asyncio.to_thread(_blocking_download_with_retries)

# --- Chunking and Embeddings ---
def chunk_text(text: str, chunk_size: int, chunk_overlap: int) -> List[str]:
    if not text:
        return []
    chunks = []
    start = 0
    while start < len(text):
        end = start + chunk_size
        chunks.append(text[start:end])
        if end >= len(text):
            break
        start += (chunk_size - chunk_overlap)
        start = max(0, start)
    return chunks

async def async_generate_embedding(input_data: List[str]) -> Optional[List[List[float]]]:
    if not input_data:
        return None
    global embedding_http_session
    if embedding_http_session is None:
        embedding_http_session = aiohttp.ClientSession(
            connector=aiohttp.TCPConnector(limit=CONCURRENCY)
        )
    timeout_seconds = 2048
    max_retries = 3

    def _extract_embedding_from_json(data: Dict[str, Any]) -> Optional[List[float]]:
        if isinstance(data, dict):
            if isinstance(data.get("embedding"), list):
                return data["embedding"]
            if isinstance(data.get("data"), list) and data["data"]:
                first = data["data"][0]
                if isinstance(first, dict) and isinstance(first.get("embedding"), list):
                    return first["embedding"]
        return None

    async def _embed_one_with(url: str, model: str, text_to_embed: str, label: str) -> Optional[List[float]]:
        for attempt in range(max_retries + 1):
            try:
                timeout = aiohttp.ClientTimeout(total=timeout_seconds)
                payload = {"model": model, "prompt": text_to_embed}
                async with embedding_http_session.post(url, json=payload, timeout=timeout) as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        emb = _extract_embedding_from_json(data)
                        if isinstance(emb, list):
                            return emb
                        logger.error(f"[{label}] รูปแบบข้อมูล embedding ไม่ถูกต้อง: {str(data)[:400]}")
                        return None
                    elif resp.status in (502, 503, 504):
                        wait_time = 5 * attempt if attempt > 0 else 1
                        logger.warning(f"[{label}] {resp.status}, retry ใน {wait_time}s (ครั้งที่ {attempt}/{max_retries})")
                        await asyncio.sleep(wait_time)
                        continue
                    else:
                        txt = (await resp.text())[:400]
                        logger.error(f"[{label}] Embedding API status {resp.status}: {txt}")
                        return None
            except (aiohttp.ClientConnectionError, asyncio.TimeoutError) as e:
                wait_time = 5 * attempt if attempt > 0 else 1
                if attempt < max_retries:
                    logger.warning(f"[{label}] connection error: {e}, retry ใน {wait_time}s")
                    await asyncio.sleep(wait_time)
                    continue
            except Exception as e:
                logger.error(f"[{label}] unexpected error: {e}", exc_info=True)
                return None
        return None

    async def _embed_one(text_to_embed: str) -> Optional[List[float]]:
        primary = await _embed_one_with(
            OLLAMA_EMBEDDING_URL,
            OLLAMA_EMBEDDING_MODEL_NAME,
            text_to_embed,
            label="primary"
        )
        if primary is not None:
            return primary
        if FALLBACK_EMBEDDING_URL and FALLBACK_EMBEDDING_MODEL_NAME:
            logger.warning("Primary embedding ล้มเหลว → ใช้ fallback")
            return await _embed_one_with(
                FALLBACK_EMBEDDING_URL,
                FALLBACK_EMBEDDING_MODEL_NAME,
                text_to_embed,
                label="fallback"
            )
        return None

    tasks = [_embed_one(text) for text in input_data]
    results = await asyncio.gather(*tasks, return_exceptions=False)
    valid_embeddings = [e for e in results if e is not None]
    return valid_embeddings if valid_embeddings else None

async def async_process_text_chunk(
    chunk_text: str,
    chunk_metadata: Dict[str, Any]
) -> Optional[models.PointStruct]:
    global semaphore_embedding_call
    if semaphore_embedding_call is None:
        return None
    async with semaphore_embedding_call:
        chunk_id = chunk_metadata.get('chunk_id')
        if not chunk_id:
            logger.error("ไม่พบ chunk_id (UUID) ใน metadata")
            return None
        try:
            uuid.UUID(str(chunk_id))
            chunk_id_str = str(chunk_id)
        except Exception:
            fixed_uuid = uuid.uuid5(uuid.NAMESPACE_URL, str(chunk_id))
            chunk_id_str = str(fixed_uuid)
            chunk_metadata["chunk_id"] = chunk_id_str
        embedding_results = await async_generate_embedding([chunk_text])
        if not (embedding_results and embedding_results[0]):
            logger.warning(f"สร้าง embedding สำหรับ chunk '{chunk_id_str}' ล้มเหลว")
            return None
        payload = {"pageContent": chunk_text, "metadata": chunk_metadata}
        return models.PointStruct(id=chunk_id_str, vector=embedding_results[0], payload=payload)

# --- Qdrant helpers ---
async def ensure_qdrant_collection(collection_name: str):
    global qdrant_client
    if qdrant_client is None:
        raise RuntimeError("Qdrant client not initialized")
    try:
        await asyncio.to_thread(qdrant_client.get_collection, collection_name=collection_name)
    except Exception:
        logger.info(f"ไม่พบ Collection '{collection_name}' กำลังสร้าง...")
        await asyncio.to_thread(
            qdrant_client.create_collection,
            collection_name=collection_name,
            vectors_config=models.VectorParams(
                size=QDRANT_VECTOR_SIZE,
                distance=models.Distance.COSINE
            ),
        )
        logger.info(f"Collection '{collection_name}' สร้างสำเร็จแล้ว.")
        await asyncio.to_thread(
            qdrant_client.create_payload_index,
            collection_name=collection_name,
            field_name="metadata.source",
            field_schema=models.PayloadSchemaType.KEYWORD
        )
        await asyncio.to_thread(
            qdrant_client.create_payload_index,
            collection_name=collection_name,
            field_name="metadata.loc.pageNumber",
            field_schema=models.PayloadSchemaType.INTEGER
        )
        await asyncio.to_thread(
            qdrant_client.create_payload_index,
            collection_name=collection_name,
            field_name="metadata.loc.chunkIndex",
            field_schema=models.PayloadSchemaType.INTEGER
        )
        await asyncio.to_thread(
            qdrant_client.create_payload_index,
            collection_name=collection_name,
            field_name="pageContent",
            field_schema=models.TextIndexParams(
                type=models.TextIndexType.TEXT,
                tokenizer=models.TokenizerType.WHITESPACE,
                min_token_len=2,
                max_token_len=15,
                lowercase=True
            )
        )
        await asyncio.to_thread(
            qdrant_client.create_payload_index,
            collection_name=collection_name,
            field_name="metadata.book_id",
            field_schema=models.PayloadSchemaType.KEYWORD
        )
        await asyncio.to_thread(
            qdrant_client.create_payload_index,
            collection_name=collection_name,
            field_name="metadata.content_type",
            field_schema=models.PayloadSchemaType.KEYWORD
        )
        logger.info(f"สร้าง Payload Index ทั้งหมดสำหรับ collection '{collection_name}' สำเร็จแล้ว.")

async def list_unique_sources_in_collection(collection_name: str) -> List[Dict[str, Optional[str]]]:
    global qdrant_client
    if qdrant_client is None:
        raise HTTPException(status_code=503, detail="Qdrant client is not available.")
    unique_sources: Dict[str, Optional[str]] = {}
    try:
        next_offset = None
        while True:
            response, next_offset = await asyncio.to_thread(
                qdrant_client.scroll,
                collection_name=collection_name,
                limit=250,
                offset=next_offset,
                with_payload=True,
                with_vectors=False
            )
            for point in response:
                payload = point.payload or {}
                metadata = (payload.get("metadata") or {}) if isinstance(payload, dict) else {}
                source = metadata.get("source")
                book_id = metadata.get("book_id") if isinstance(metadata, dict) else None
                if source:
                    # keep first seen book_id or prefer a non-empty book_id when available
                    existing = unique_sources.get(source)
                    if existing is None and book_id:
                        unique_sources[source] = str(book_id)
                    elif source not in unique_sources:
                        unique_sources[source] = str(book_id) if book_id else None
            if next_offset is None:
                break
        # convert to list of dicts sorted by source
        out = [{"source": s, "book_id": unique_sources.get(s)} for s in sorted(unique_sources.keys())]
        return out
    except Exception as e:
        logger.error(f"เกิดข้อผิดพลาดขณะ list sources จาก collection '{collection_name}': {e}")
        raise HTTPException(status_code=404, detail=f"Collection '{collection_name}' not found or an error occurred.")

# --- ฟังก์ชันประมวลผลหน้าเดียว (pdftext + Gemini) ---
async def process_and_upsert_single_page(
    doc: fitz.Document,
    page_num: int,
    file_name: str,
    collection_name: str,
    book_id: Optional[str] = None,
    file_bytes: Optional[bytes] = None
) -> Tuple[int, int, str]:
    global qdrant_client, ocr_manager
    page_index = page_num - 1
    logger.info(f"--- [BG] เริ่มประมวลผลหน้า {page_num} ---")
    page_md_lines: List[str] = [f"## Page {page_num}", ""]
    artifacts_points: List[models.PointStruct] = []
    charts_count = 0
    diagrams_count = 0
    charts_md: List[str] = []
    diagrams_md: List[str] = []
    img_desc_md: List[str] = []
    table_found_on_page = False
    try:
        page = await asyncio.to_thread(doc.load_page, page_index)
        page_text_raw = await asyncio.to_thread(page.get_text)

        # ใช้ pdftext (หรือ fallback rawdict) เพื่อดึง layout/ROI ก่อน
        text_blocks, image_rois, candidate_table_rois = await extract_layout_via_pdftext(
            file_bytes or b"", page_num, page
        )
        page_text = ""
        if text_blocks:
            joined = _join_blocks_to_text(text_blocks)
            if len(joined.strip()) >= 20:
                page_text = joined

        # ถ้ายังไม่มีข้อความ หรือข้อความน้อยมาก ให้พิจารณา OCR
        if not page_text:
            # ใช้กฎเดิมเพื่อ OCR ทั้งหน้า
            if len((page_text_raw or "").strip()) < 50 and len(await asyncio.to_thread(page.get_text, "words")) < 10:
                logger.info(f"[BG] ใช้ Gemini OCR ทั้งหน้า {page_num} (เนื้อหาน้อย)")
                pix = await asyncio.to_thread(page.get_pixmap, dpi=OCR_DPI)
                img_bytes = await asyncio.to_thread(pix.tobytes, "png")
                img = Image.open(io.BytesIO(img_bytes)).convert("RGB")
                task_id = f"{file_name}_page_{page_num}_{uuid.uuid4().hex[:8]}"
                ocr_task = OCRTask(
                    task_id=task_id,
                    page_num=page_num,
                    image=img,
                    file_name=file_name,
                    collection_name=collection_name,
                    preferred_provider=OCRProvider.GEMINI
                )
                result = await ocr_manager.submit_ocr_task(ocr_task)
                if result.success:
                    page_text = result.text or ""
                    page_md_lines += [f"> OCR provider: {result.provider_used.value}", ""]
                else:
                    logger.warning(f"[BG] OCR ล้มเหลว (หน้า {page_num}): {result.error}")
                    page_text = ""
            logger.info(f"[BG] ใช้ Gemini OCR ทั้งหน้า {page_num} (ไม่มีข้อความที่สกัดได้จาก layout)")
            pix = await asyncio.to_thread(page.get_pixmap, dpi=OCR_DPI)
            img_bytes = await asyncio.to_thread(pix.tobytes, "png")
            img = Image.open(io.BytesIO(img_bytes)).convert("RGB")
            task_id = f"{file_name}_page_{page_num}_{uuid.uuid4().hex[:8]}"
            ocr_task = OCRTask(
                task_id=task_id,
                page_num=page_num,
                image=img,
                file_name=file_name,
                collection_name=collection_name,
                preferred_provider=OCRProvider.GEMINI
            )
            result = await ocr_manager.submit_ocr_task(ocr_task)
            if result.success:
                page_text = result.text or ""
                page_md_lines += [f"> OCR provider: {result.provider_used.value}", ""]
            else:
                page_text = reconstruct_page_text_from_blocks(page)
                logger.warning(f"[BG] OCR ล้มเหลว (หน้า {page_num}): {result.error}")
                page_text = "" # ยังคงเป็นค่าว่าง

        # จัดรูปแบบตารางในข้อความให้เป็น Markdown ก่อน (heuristic)
        page_text = format_tables_to_markdown(page_text or "")

        # Text section
        if page_text.strip():
            page_md_lines += ["### Text", "", page_text.strip(), ""]
        else:
            page_md_lines += ["> (หน้านี้ไม่มีข้อความ)", ""]

        # Key-Values
        kvs = extract_key_values_from_text(page_text)
        if kvs:
            page_md_lines += ["### Key-Values", ""]
            for kv in kvs:
                page_md_lines.append(f"- {kv['key']}: {kv['value']}")
            page_md_lines += [""]

        # สกัดตารางจาก candidate_table_rois (จาก pdftext/heuristic)
        if candidate_table_rois:
            table_idx = 0
            for bbox in candidate_table_rois:
                try:
                    table_img = await _crop_bbox_to_image_pymupdf(page, bbox, scale=3.5, pad=12.0)
                except Exception as e:
                    logger.warning(f"[table-ROI] crop failed (page {page_num}): {e}")
                    continue
                if table_img is None:
                    continue
                md_table = await gemini_markdown_table_from_image(table_img)
                if not md_table:
                    continue
                table_found_on_page = True
                table_idx += 1
                page_md_lines += [f"### Table (text-ROI) #{table_idx}", ""]
                if SAVE_IMAGES_ENABLED:
                    saved_rel_path = await save_image_and_get_path(
                        table_img, 
                        file_name, 
                        page_num, 
                        1000 + table_idx,
                        "table-roi"
                    )
                    if saved_rel_path:
                        page_md_lines += [f"![Table (text-ROI) #{table_idx}]({saved_rel_path})", ""]
                page_md_lines += [md_table, ""]
                meta = {
                    "source": file_name,
                    "loc": {"pageNumber": page_num, "roi": "text_block", "blockIndex": table_idx, "bbox": bbox},
                    "content_type": "table",
                    "chunk_id": str(uuid.uuid5(
                        uuid.NAMESPACE_URL,
                        json.dumps({"p": page_num, "t": "table_text_roi", "i": table_idx}, sort_keys=True, ensure_ascii=False)
                    ))
                }
                if book_id:
                    meta["book_id"] = book_id
                pt = await async_process_text_chunk(md_table, meta)
                if pt:
                    artifacts_points.append(pt)

        # เตรียม images_for_page: รวมจาก pdftext ROI และ PyMuPDF/Unstructured
        images_for_page: List[Image.Image] = []
        if image_rois:
            for ir in image_rois:
                try:
                    images_for_page.append(ir.image)
                except Exception:
                    continue

        if _unstructured_available and USE_UNSTRUCTURED_IMAGES and file_bytes:
            try:
                if not images_for_page:
                    page_pdf_bytes = await _single_page_pdf_bytes(doc, page_index)
                    async with unstructured_semaphore:
                        elements = await asyncio.to_thread(
                            partition_pdf,
                            file=io.BytesIO(page_pdf_bytes),
                            strategy="hi_res",
                            extract_images_in_pdf=True,
                            # ไม่ต้องส่ง pages เพราะไฟล์มีแค่หน้าเดียว
                        )
                    for el in elements or []:
                        if getattr(el, "category", None) == "Image":
                            img_b64 = getattr(el, "image_base64", None)
                            if not img_b64:
                                continue
                            raw = __import__("base64").b64decode(img_b64)
                            pil = Image.open(io.BytesIO(raw)).convert("RGB")
                            images_for_page.append(pil)
            except Exception as e:
                logger.warning(f"[BG] Unstructured image extraction error (page {page_num}): {e}")

        # วิเคราะห์ภาพทั้งหมด (chart -> table -> diagram -> description)
        if images_for_page:
            for idx, pil_img in enumerate(images_for_page):
                saved_rel_path: Optional[str] = None
                if SAVE_IMAGES_ENABLED or S3_UPLOAD_ENABLED:
                    saved_rel_path = await save_image_and_get_path(pil_img, file_name, page_num, idx, f"img{idx}")

                handled = False

                # 1) Chart
                try:
                    chart_json = await extract_chart_structure(pil_img) or {}
                    if chart_json.get("series"):
                        charts_count += 1
                        charts_md += [f"#### Chart #{charts_count}", ""]
                        if saved_rel_path:
                            charts_md += [f"![Chart #{charts_count}]({saved_rel_path})", ""]
                        charts_md += [
                            f"- Type: {chart_json.get('chart_type')}",
                            f"- Title: {chart_json.get('title') or '-'}",
                            f"- Series: {len(chart_json.get('series') or [])}",
                            "",
                            "```json",
                            json.dumps(chart_json, ensure_ascii=False, indent=2),
                            "```",
                            ""
                        ]
                        meta = {
                            "source": file_name,
                            "loc": {"pageNumber": page_num, "imageIndex": idx},
                            "content_type": "chart_json",
                            "structured": chart_json,
                            "chunk_id": str(uuid.uuid5(uuid.NAMESPACE_URL, json.dumps({
                                "p": page_num, "i": idx, "t": "chart_json", "title": chart_json.get('title')
                            }, sort_keys=True, ensure_ascii=False)))
                        }
                        if saved_rel_path:
                            meta["image_path"] = saved_rel_path
                        if book_id:
                            meta["book_id"] = book_id
                        chart_json_text = json.dumps(chart_json, ensure_ascii=False)
                        chart_embed_text = canonicalize_chart_for_embedding(chart_json)
                        pt = await async_create_point_with_custom_pagecontent(
                            embedding_text=chart_embed_text,
                            pagecontent_text=chart_json_text,
                            metadata=meta
                        )
                        if pt:
                            artifacts_points.append(pt)

                        # NEW: อธิบายภาพสำหรับ Chart ด้วย (ถ้าเปิด)
                        if IMAGE_DESC_ENABLED and IMAGE_DESC_FOR_ALL:
                            try:
                                desc = await generate_detailed_image_description(pil_img)
                                if desc and desc.strip():
                                    charts_md += ["**Description:**", "", desc.strip(), ""]
                                    meta_desc = {
                                        "source": file_name,
                                        "loc": {"pageNumber": page_num, "imageIndex": idx},
                                        "content_type": "image_description",
                                        "chunk_id": str(uuid.uuid5(
                                            uuid.NAMESPACE_URL,
                                            json.dumps({"p": page_num, "i": idx, "t": "image_desc_for_all_chart"}, sort_keys=True, ensure_ascii=False)
                                        ))
                                    }
                                    if saved_rel_path:
                                        meta_desc["image_path"] = saved_rel_path
                                    if book_id:
                                        meta_desc["book_id"] = book_id
                                    pt_desc = await async_process_text_chunk(desc.strip(), meta_desc)
                                    if pt_desc:
                                        artifacts_points.append(pt_desc)
                            except Exception:
                                pass

                        handled = True
                except Exception as e:
                    logger.debug(f"[chart-extract] skip error: {e}")

                # 2) Table (จากภาพ)
                if not handled:
                    md_table = await gemini_markdown_table_from_image(pil_img)
                    if md_table:
                        table_found_on_page = True
                        page_md_lines += [f"### Table #{idx+1}", ""]
                        if saved_rel_path:
                            page_md_lines += [f"![Table #{idx+1}]({saved_rel_path})", ""]
                        page_md_lines += [md_table, ""]
                        meta = {
                            "source": file_name,
                            "loc": {"pageNumber": page_num, "imageIndex": idx},
                            "content_type": "table",
                            "chunk_id": str(uuid.uuid5(
                                uuid.NAMESPACE_URL,
                                json.dumps({"p": page_num, "i": idx, "t": "table"}, sort_keys=True, ensure_ascii=False)
                            ))
                        }
                        if saved_rel_path:
                            meta["image_path"] = saved_rel_path
                        if book_id:
                            meta["book_id"] = book_id
                        pt = await async_process_text_chunk(md_table, meta)
                        if pt:
                            artifacts_points.append(pt)

                        # NEW: อธิบายภาพสำหรับ Table ด้วย (ถ้าเปิด)
                        if IMAGE_DESC_ENABLED and IMAGE_DESC_FOR_ALL:
                            try:
                                desc = await generate_detailed_image_description(pil_img)
                                if desc and desc.strip():
                                    page_md_lines += ["**Description:**", "", desc.strip(), ""]
                                    meta_desc = {
                                        "source": file_name,
                                        "loc": {"pageNumber": page_num, "imageIndex": idx},
                                        "content_type": "image_description",
                                        "chunk_id": str(uuid.uuid5(
                                            uuid.NAMESPACE_URL,
                                            json.dumps({"p": page_num, "i": idx, "t": "image_desc_for_all_table"}, sort_keys=True, ensure_ascii=False)
                                        ))
                                    }
                                    if saved_rel_path:
                                        meta_desc["image_path"] = saved_rel_path
                                    if book_id:
                                        meta_desc["book_id"] = book_id
                                    pt_desc = await async_process_text_chunk(desc.strip(), meta_desc)
                                    if pt_desc:
                                        artifacts_points.append(pt_desc)
                            except Exception:
                                pass

                        handled = True

                # 3) Diagram
                if not handled:
                    try:
                        diagram_json = await extract_diagram_structure(pil_img) or {}
                        if diagram_json.get("nodes") or diagram_json.get("edges"):
                            diagrams_count += 1
                            diagrams_md += [f"#### Diagram #{diagrams_count}", ""]
                            if saved_rel_path:
                                diagrams_md += [f"![Diagram #{diagrams_count}]({saved_rel_path})", ""]
                            diagrams_md += [
                                f"- Title: {diagram_json.get('title') or '-'}",
                                f"- Nodes: {len(diagram_json.get('nodes') or [])}",
                                f"- Edges: {len(diagram_json.get('edges') or [])}",
                                "",
                                "```json",
                                json.dumps(diagram_json, ensure_ascii=False, indent=2),
                                "```",
                                ""
                            ]
                            summary = f"Diagram(nodes={len(diagram_json.get('nodes') or [])}, edges={len(diagram_json.get('edges') or [])}, title={diagram_json.get('title')})"
                            meta = {
                                "source": file_name,
                                "loc": {"pageNumber": page_num, "imageIndex": idx},
                                "content_type": "diagram",
                                "structured": diagram_json,
                                "chunk_id": str(uuid.uuid5(uuid.NAMESPACE_URL, json.dumps({
                                    "p": page_num, "i": idx, "t": "diagram", "title": diagram_json.get('title')
                                }, sort_keys=True, ensure_ascii=False)))
                            }
                            if saved_rel_path:
                                meta["image_path"] = saved_rel_path
                            if book_id:
                                meta["book_id"] = book_id
                            pt = await async_process_text_chunk(summary, meta)
                            if pt:
                                artifacts_points.append(pt)

                            # NEW: อธิบายภาพสำหรับ Diagram ด้วย (ถ้าเปิด)
                            if IMAGE_DESC_ENABLED and IMAGE_DESC_FOR_ALL:
                                try:
                                    desc = await generate_detailed_image_description(pil_img)
                                    if desc and desc.strip():
                                        diagrams_md += ["**Description:**", "", desc.strip(), ""]
                                        meta_desc = {
                                            "source": file_name,
                                            "loc": {"pageNumber": page_num, "imageIndex": idx},
                                            "content_type": "image_description",
                                            "chunk_id": str(uuid.uuid5(
                                                uuid.NAMESPACE_URL,
                                                json.dumps({"p": page_num, "i": idx, "t": "image_desc_for_all_diagram"}, sort_keys=True, ensure_ascii=False)
                                            ))
                                        }
                                        if saved_rel_path:
                                            meta_desc["image_path"] = saved_rel_path
                                        if book_id:
                                            meta_desc["book_id"] = book_id
                                        pt_desc = await async_process_text_chunk(desc.strip(), meta_desc)
                                        if pt_desc:
                                            artifacts_points.append(pt_desc)
                                except Exception:
                                    pass

                            handled = True
                    except Exception as e:
                        logger.debug(f"[diagram-extract] skip error: {e}")

                # 4) Description fallback (เฉพาะกรณียังไม่เข้า chart/table/diagram)
                if not handled and IMAGE_DESC_ENABLED:
                    desc = await generate_detailed_image_description(pil_img)
                    if desc and desc.strip():
                        if saved_rel_path:
                            page_md_lines += [f"![Image #{idx+1}]({saved_rel_path})", ""]
                        page_md_lines += [desc, ""]
                        meta = {
                            "source": file_name,
                            "loc": {"pageNumber": page_num, "imageIndex": idx},
                            "content_type": "image_description",
                            "chunk_id": str(uuid.uuid5(
                                uuid.NAMESPACE_URL,
                                json.dumps({"p": page_num, "i": idx, "t": "image_desc"}, sort_keys=True, ensure_ascii=False)
                            ))
                        }
                        if saved_rel_path:
                            meta["image_path"] = saved_rel_path
                        if book_id:
                            meta["book_id"] = book_id
                        pt = await async_process_text_chunk(desc, meta)
                        if pt:
                            artifacts_points.append(pt)

        # Full-page table fallback
        if VISION_TABLE_FULLPAGE_FALLBACK and not table_found_on_page:
            try:
                pix = await asyncio.to_thread(page.get_pixmap, matrix=fitz.Matrix(2.0, 2.0))
                full_img_bytes = await asyncio.to_thread(pix.tobytes, "png")
                full_img = Image.open(io.BytesIO(full_img_bytes)).convert("RGB")
                md_full = await gemini_markdown_table_from_image(full_img)
                if md_full:
                    table_found_on_page = True
                    page_md_lines += [f"### Table (full-page fallback)", "", md_full, ""]
                    meta = {
                        "source": file_name,
                        "loc": {"pageNumber": page_num, "mode": "fullpage"},
                        "content_type": "table",
                        "chunk_id": str(uuid.uuid5(
                            uuid.NAMESPACE_URL,
                            json.dumps({"p": page_num, "t": "table_fullpage"}, sort_keys=True, ensure_ascii=False)
                        ))
                    }
                    if book_id:
                        meta["book_id"] = book_id
                    pt = await async_process_text_chunk(md_full, meta)
                    if pt:
                        artifacts_points.append(pt)
            except Exception as e:
                logger.debug(f"[table-fullpage] fallback error: {e}")

        # Append charts/diagrams sections
        if charts_md:
            page_md_lines += ["### Charts", ""] + charts_md
        if diagrams_md:
            page_md_lines += ["### Diagrams", ""] + diagrams_md
        if img_desc_md:
            page_md_lines += img_desc_md

        # Text chunks + structured (kvs)
        text_points: List[models.PointStruct] = []
        expected_text_chunks = 0
        if page_text.strip():
            page_chunks = chunk_text(page_text, CHUNK_SIZE, CHUNK_OVERLAP)
            expected_text_chunks = len(page_chunks)
            page_tasks = []
            for chunk_index_on_page, chunk in enumerate(page_chunks):
                chunk_metadata = {
                    "source": file_name,
                    "loc": {"pageNumber": page_num, "chunkIndex": chunk_index_on_page},
                    "content_type": "text",
                    "chunk_id": str(uuid.uuid4())
                }
                if book_id:
                    chunk_metadata["book_id"] = book_id
                if chunk_index_on_page == 0 and kvs:
                    chunk_metadata["structured"] = {"key_values": kvs}
                page_tasks.append(asyncio.create_task(async_process_text_chunk(chunk, chunk_metadata)))
            results = await asyncio.gather(*page_tasks, return_exceptions=True)
            text_points = [r for r in results if r is not None and not isinstance(r, Exception)]

        # รวม points ทั้งหมด (text + artifacts)
        all_points = (text_points or []) + (artifacts_points or [])
        failed_count = max(0, expected_text_chunks - len(text_points))

        if all_points:
            try:
                await asyncio.to_thread(
                    qdrant_client.upsert,
                    collection_name=collection_name,
                    wait=True,
                    points=all_points
                )
                await mark_activity("qdrant:upsert")
                logger.info(f"[BG] บันทึก {len(all_points)} points จากหน้า {page_num} ลง Qdrant สำเร็จ")
            except Exception as upsert_err:
                logger.error(f"[BG] Qdrant upsert พัง (หน้า {page_num}): {upsert_err}", exc_info=True)

        return len(all_points), max(0, failed_count), ("\n".join(page_md_lines) + "\n")

    except Exception as e:
        logger.error(f"เกิดข้อผิดพลาดรุนแรงขณะประมวลผลหน้า {page_num}: {e}", exc_info=True)
        return 0, 1, (f"## Page {page_num}\n\n> (เกิดข้อผิดพลาด)\n\n")

async def page_worker_with_semaphore(
    doc: fitz.Document,
    page_num: int,
    file_name: str,
    collection_name: str,
    book_id: Optional[str] = None,
    file_bytes: Optional[bytes] = None
) -> Tuple[int, int, str]:
    global page_processing_semaphore
    if page_processing_semaphore is None:
        raise RuntimeError("Page processing semaphore is not initialized.")
    async with page_processing_semaphore:
        return await process_and_upsert_single_page(
            doc, page_num, file_name, collection_name, book_id, file_bytes
        )

# --- Background processing ---
async def process_pdf_in_background(
    file_path_key: str,
    file_bytes: bytes,
    file_name: str,
    pages_str: Optional[str] = None,
    custom_collection_name: Optional[str] = None
):
    original_file_name = file_name.strip()
    cleaned_source_name = os.path.splitext(original_file_name)[0]
    source_label = cleaned_source_name
    book_id: Optional[str] = None
    try:
        doc_info = await fetch_document_info(file_path_key)
        label = make_source_label_from_doc_info(doc_info) if doc_info else None
        if label:
            source_label = label
            logger.info(f"[BG] ใช้ source_label จาก Library: '{source_label}' (เดิม: '{cleaned_source_name}')")
        else:
            logger.info(f"[BG] ใช้ source_label จากชื่อไฟล์: '{source_label}'")
        if doc_info and "id" in doc_info:
            book_id = str(doc_info["id"])
        elif str(file_path_key).isdigit():
            book_id = str(file_path_key)
    except Exception as e:
        logger.warning(f"[BG] ไม่สามารถดึงข้อมูลเอกสารเพื่อสร้าง source_label/book_id ได้: {e}. ใช้ชื่อไฟล์และไม่ใส่ book_id")

    if custom_collection_name:
        collection_name = custom_collection_name.strip().lower()
    else:
        collection_name = "".join(
            c for c in cleaned_source_name
            if c.isalnum() or c in ['-', '_']
        ).lower()
        if not collection_name:
            collection_name = f"pdf_doc_{uuid.uuid4().hex}"

    await update_job_status(
        file_path_key,
        "processing",
        {
            "file_path": original_file_name,
            "collection_name": collection_name
        }
    )
    final_response = None
    doc = None
    md_output_path: Optional[str] = None
    try:
        await ensure_qdrant_collection(collection_name)
        requested_pages = parse_page_string(pages_str)
        existing_pages = await get_existing_page_numbers(collection_name, source_label)
        if existing_pages:
            logger.info(f"[BG] พบหน้าที่ประมวลผลแล้วสำหรับ source นี้: {sorted(list(existing_pages))}")

        doc = await asyncio.to_thread(fitz.open, stream=file_bytes, filetype="pdf")
        total_pages_in_doc = len(doc)

        if requested_pages:
            pages_to_process = requested_pages - existing_pages
        else:
            all_doc_pages = set(range(1, total_pages_in_doc + 1))
            pages_to_process = all_doc_pages - existing_pages

        if not pages_to_process:
            logger.warning(
                f"[BG] หน้าที่ร้องขอทั้งหมดสำหรับไฟล์ '{cleaned_source_name}' มีอยู่แล้วใน collection. ข้ามการประมวลผล"
            )
            final_response = ProcessingResponse(
                collection_name=collection_name,
                status="skipped",
                processed_chunks=0,
                failed_chunks=0,
                message="หน้าที่ร้องขอทั้งหมดมีอยู่แล้วใน collection",
                file_name=original_file_name
            )
        else:
            pages_to_iterate = sorted([p for p in pages_to_process if 1 <= p <= total_pages_in_doc])
            logger.info(
                f"[BG] จะทำการประมวลผลหน้าใหม่ {len(pages_to_iterate)} หน้า (สูงสุด {PAGE_CONCURRENCY} หน้าพร้อมกัน): {pages_to_iterate}"
            )
            page_processing_tasks = []
            for page_num in pages_to_iterate:
                task = asyncio.create_task(
                    page_worker_with_semaphore(doc, page_num, source_label, collection_name, book_id, file_bytes)
                )
                page_processing_tasks.append(task)
            results = await asyncio.gather(*page_processing_tasks)
            doc.close()
            doc = None

            total_successful_chunks = sum(res[0] for res in results)
            total_failed_chunks = sum(res[1] for res in results)
            if SAVE_MD_ENABLED or S3_UPLOAD_ENABLED:
                try:
                    doc_title = _safe_filename(source_label or original_file_name)
                    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
                    md_filename = f"{doc_title}_{ts}.md"
                    combined_md = [f"# {source_label or original_file_name}", ""]
                    for (_, _, page_md) in results:
                        combined_md.append(page_md)

                    md_bytes = "\n".join(combined_md).encode('utf-8')

                    # Attempt to upload to S3 first
                    if S3_UPLOAD_ENABLED:
                        s3_key = f"md_outputs/{md_filename}"
                        md_output_path = await upload_to_s3(md_bytes, s3_key, "text/markdown")
                        if md_output_path:
                            logger.info(f"[BG] อัปโหลด Markdown ไปยัง S3: {md_output_path}")

                    # Fallback to local if S3 fails or is disabled but local save is enabled
                    if not md_output_path and SAVE_MD_ENABLED:
                        md_output_path = os.path.join(MD_OUTPUT_DIR, md_filename)
                        async with aiofiles.open(md_output_path, "wb") as f:
                            await f.write(md_bytes)
                        logger.info(f"[BG] บันทึก Markdown: {md_output_path}")

                except Exception as e:
                    logger.warning(f"[BG] บันทึก Markdown ล้มเหลว: {e}")
                    md_output_path = None

            if total_successful_chunks > 0:
                message = (
                    f"ประมวลผลและเพิ่ม {total_successful_chunks} chunks ใหม่ ลงใน Qdrant collection '{collection_name}' สำเร็จแล้ว"
                )
                if md_output_path:
                    message += f" | Markdown saved: {md_output_path}"
                status_code = "success"
            else:
                message = f"ไม่มี chunks ใหม่ใดๆ ถูกประมวลผลสำเร็จสำหรับ {original_file_name}."
                if md_output_path:
                    message += f" | Markdown saved: {md_output_path}"
                status_code = "warning" if total_failed_chunks == 0 else "error"

            final_response = ProcessingResponse(
                collection_name=collection_name,
                status=status_code,
                processed_chunks=total_successful_chunks,
                failed_chunks=total_failed_chunks,
                message=message,
                file_name=original_file_name
            )

        await update_job_status(file_path_key, "completed", {"result": json.loads(final_response.model_dump_json())})
    except Exception as e:
        logger.error(f"[BG Task] เกิดข้อผิดพลาดรุนแรงที่ไม่สามารถจัดการได้: {e}", exc_info=True)
        error_message = f"เกิดข้อผิดพลาดรุนแรงระหว่างการประมวลผล: {e}"
        final_response = ProcessingResponse(
            collection_name=collection_name,
            status="failed",
            processed_chunks=0,
            failed_chunks=0,
            message=error_message,
            file_name=original_file_name
        )
        await update_job_status(file_path_key, "failed", {"error": error_message})
    finally:
        if doc is not None:
            doc.close()
            logger.info(f"[BG] ปิดเอกสาร '{original_file_name}' เรียบร้อยแล้ว")
        if final_response:
            await notify_webhook(final_response)

# --- Cleanup Helpers for book_id ---
async def _qdrant_build_book_filter(book_id: str) -> models.Filter:
    return models.Filter(
        must=[models.FieldCondition(key="metadata.book_id", match=models.MatchValue(value=book_id))]
    )

async def _qdrant_count_by_filter(collection_name: str, qfilter: models.Filter) -> int:
    global qdrant_client
    def _count():
        try:
            res = qdrant_client.count(collection_name=collection_name, count_filter=qfilter, exact=True)
        except TypeError:
            try:
                res = qdrant_client.count(collection_name=collection_name, query_filter=qfilter, exact=True)
            except TypeError:
                res = qdrant_client.count(collection_name=collection_name, filter=qfilter, exact=True)
        return int(getattr(res, "count", 0))
    return await asyncio.to_thread(_count)

async def _qdrant_delete_by_filter(collection_name: str, qfilter: models.Filter) -> None:
    global qdrant_client
    def _delete():
        qdrant_client.delete(
            collection_name=collection_name,
            points_selector=models.FilterSelector(filter=qfilter),
            wait=True
        )
    return await asyncio.to_thread(_delete)

async def _list_all_collections() -> List[str]:
    global qdrant_client
    def _list_names():
        cols = qdrant_client.get_collections()
        return [c.name for c in getattr(cols, "collections", [])]
    return await asyncio.to_thread(_list_names)

# --- Qdrant helpers: build filter by source ---
async def _qdrant_build_source_filter(source: str) -> models.Filter:
    # Filter points where metadata.source == source
    return models.Filter(
        must=[models.FieldCondition(key="metadata.source", match=models.MatchValue(value=source))]
    )

async def _qdrant_delete_by_source(collection_name: str, source: str) -> None:
    qfilter = await _qdrant_build_source_filter(source)
    return await _qdrant_delete_by_filter(collection_name, qfilter)

# --- S3 Upload Helper ---
async def upload_to_s3(data: bytes, s3_key: str, content_type: str) -> Optional[str]:
    """Uploads data to S3 and returns the object URL."""
    global s3_session
    if not S3_UPLOAD_ENABLED or not _s3_available or s3_session is None:
        logger.warning("S3 upload called but S3 is not enabled or configured.")
        return None

    full_s3_key = os.path.join(S3_DIRECTORY, s3_key).replace("\\", "/")

    try:
        async with s3_session.client("s3", region_name=AWS_REGION) as s3:
            await s3.put_object(
                Bucket=S3_BUCKET_NAME,
                Key=full_s3_key,
                Body=data,
                ContentType=content_type
            )
        return f"s3://{S3_BUCKET_NAME}/{full_s3_key}"
    except Exception as e:
        logger.error(f"Failed to upload to S3 key {full_s3_key}: {e}", exc_info=True)
        return None

# --- Pydantic Models ---
class ProcessingResponse(BaseModel):
    collection_name: str
    status: str
    processed_chunks: int
    failed_chunks: int
    message: str
    file_name: str

class LibrarySearchRequest(BaseModel):
    query: str
    pages: Optional[str] = None
    collection_name: Optional[str] = None

class ProcessByPathRequest(BaseModel):
    file_path: str
    pages: Optional[str] = None
    collection_name: Optional[str] = None

class SourceItem(BaseModel):
    source: str
    book_id: Optional[str] = None

class SourceListResponse(BaseModel):
    collection_name: str
    source_count: int
    sources: List[SourceItem]

class AcknowledgementResponse(BaseModel):
    message: str
    file_path: str
    task_status: str

class JobStatus(BaseModel):
    status: str
    file_path: str
    created_at: str
    updated_at: str
    result: Optional[ProcessingResponse] = None
    error: Optional[str] = None

class JobStatusResponse(BaseModel):
    file_path: str
    details: JobStatus

class OCRStatsResponse(BaseModel):
    typhoon_success: int
    typhoon_errors: int
    typhoon_active_workers: int
    gemini_success: int
    gemini_errors: int
    gemini_active_workers: int
    queue_size: int

class CleanupByBookIdRequest(BaseModel):
    book_id: str
    collection_name: Optional[str] = None
    dry_run: bool = False

class CleanupByBookIdResponse(BaseModel):
    total_matched: int
    total_deleted: int
    dry_run: bool
    details: List[Dict[str, Any]]

class CleanupBySourceRequest(BaseModel):
    source: str
    collection_name: Optional[str] = None
    dry_run: bool = False

class CleanupBySourceResponse(BaseModel):
    total_matched: int
    total_deleted: int
    dry_run: bool
    details: List[Dict[str, Any]]

# --- Lifespan ---
@asynccontextmanager
async def lifespan(app: FastAPI):
    global vision_model, qdrant_client, semaphore_embedding_call, page_processing_semaphore, ocr_manager, embedding_http_session
    global idle_watchdog_task, s3_session
    logger.info("Application startup initiated...")
    required_vars = [GEMINI_API_KEY, TYPHOON_API_KEY, QDRANT_URL, QDRANT_API_KEY, LIBRARY_API_TOKEN]
    if not all(required_vars):
        logger.critical("ไม่พบตัวแปร Environment ที่จำเป็น. บริการไม่สามารถเริ่มต้นได้")
        sys.exit(1)

    s3_session = None
    if S3_UPLOAD_ENABLED:
        if not all([_s3_available, AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY, AWS_REGION, S3_BUCKET_NAME]):
            logger.critical("S3_UPLOAD_ENABLED is true, but some S3 environment variables are missing (AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY, AWS_REGION, S3_BUCKET_NAME) or aioboto3 is not installed. S3 uploads will be disabled.")
            sys.exit(1)
        s3_session = aioboto3.Session(aws_access_key_id=AWS_ACCESS_KEY_ID, aws_secret_access_key=AWS_SECRET_ACCESS_KEY)
        logger.info(f"S3 uploads enabled. Target bucket: '{S3_BUCKET_NAME}', Region: '{AWS_REGION}'")

    try:
        qdrant_client = QdrantClient(url=QDRANT_URL, api_key=QDRANT_API_KEY,prefer_grpc=False,timeout=60,port=443,https=True)
        await asyncio.to_thread(qdrant_client.get_collections)
        logger.info("เชื่อมต่อกับ Qdrant Cloud Client สำเร็จแล้ว")
    except Exception as e:
        logger.critical(f"เชื่อมต่อกับ Qdrant Cloud Client ล้มเหลว: {e}", exc_info=True)
        sys.exit(1)
    try:
        ocr_manager = DualOCRManager()
        await ocr_manager.initialize()
        await ocr_manager.start_workers()
        logger.info("OCR Manager เริ่มต้นสำเร็จ")
    except Exception as e:
        logger.critical(f"OCR Manager เริ่มต้นล้มเหลว: {e}", exc_info=True)
        sys.exit(1)

    semaphore_embedding_call = asyncio.Semaphore(CONCURRENCY)
    page_processing_semaphore = asyncio.Semaphore(PAGE_CONCURRENCY)
    embedding_http_session = aiohttp.ClientSession(connector=aiohttp.TCPConnector(limit=CONCURRENCY))
    logger.info(f"การเริ่มต้นบริการเสร็จสมบูรณ์. API Concurrency: {CONCURRENCY}, Page Concurrency: {PAGE_CONCURRENCY}.")
    await mark_activity("startup")
    asyncio.create_task(notify_startup())
    idle_watchdog_task = asyncio.create_task(idle_watchdog())

    yield

    if idle_watchdog_task:
        idle_watchdog_task.cancel()
        await asyncio.gather(idle_watchdog_task, return_exceptions=True)
    if ocr_manager:
        await ocr_manager.stop_workers()
    if embedding_http_session:
        await embedding_http_session.close()
    logger.info("Application shutdown.")

# --- FastAPI Application ---
app = FastAPI(
    title="บริการประมวลผล PDF (pdftext + Gemini Vision + Dual OCR)",
    description="ใช้ pdftext เพื่อดึง layout/ROI และใช้ Gemini สำหรับ OCR/ตาราง/กราฟ/ไดอะแกรม พร้อมบันทึก Markdown และอัปเซิร์ต Qdrant",
    version="3.4.0",
    lifespan=lifespan
)

# --- Endpoints ---
@app.post("/process_pdf/", response_model=AcknowledgementResponse, status_code=status.HTTP_202_ACCEPTED)
async def process_pdf_file(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    pages: Optional[str] = Form(None),
    collection_name: Optional[str] = Form(None)
):
    await mark_activity("endpoint:process_pdf")
    file_path_key = file.filename
    logger.info(f"ได้รับไฟล์: {file_path_key}, กำลังเพิ่ม Task เข้าสู่เบื้องหลัง...")
    file_bytes = await file.read()
    await update_job_status(file_path_key, "queued", {"file_path": file_path_key})
    background_tasks.add_task(
        process_pdf_in_background,
        file_path_key=file_path_key,
        file_bytes=file_bytes,
        file_name=file.filename,
        pages_str=pages,
        custom_collection_name=collection_name
    )
    return AcknowledgementResponse(
        message="Task accepted. Use the file_path to check status.",
        file_path=file_path_key,
        task_status="queued"
    )

@app.get("/collections/{collection_name}/sources", response_model=SourceListResponse)
async def get_sources_in_collection(
    collection_name: str = Path(..., description="ชื่อของ Collection ที่ต้องการตรวจสอบ"),
    limit: int = Query(50, ge=1, le=10000, description="จำกัดจำนวนแหล่งที่ส่งกลับ (Default=50)")
):
    await mark_activity("endpoint:get_sources_in_collection")
    global qdrant_client
    if qdrant_client is None:
        raise HTTPException(status_code=503, detail="Qdrant client is not available.")

    sources = await list_unique_sources_in_collection(collection_name)
    if limit:
        sources = sources[:limit]

    return SourceListResponse(
        collection_name=collection_name,
        source_count=len(sources),
        sources=sources
    )

@app.post("/process_from_library/", response_model=AcknowledgementResponse, status_code=status.HTTP_202_ACCEPTED)
async def process_from_library(request: LibrarySearchRequest, background_tasks: BackgroundTasks):
    await mark_activity("endpoint:process_from_library")
    logger.info(f"ได้รับคำขอจาก Library: '{request.query}', กำลังดาวน์โหลด...")
    found_files = await search_library_for_book(request.query)
    if not found_files:
        raise HTTPException(status_code=404, detail=f"ไม่พบหนังสือใน Library: '{request.query}'")
    file_to_process = found_files[0]
    file_id = file_to_process.get('id') or file_to_process.get('path')
    if not file_id:
        raise HTTPException(status_code=500, detail="ข้อมูลจาก Library API ไม่มี 'id' หรือ 'path' ของไฟล์")
    download_result = await download_book_from_library(file_id)
    if download_result is None:
        raise HTTPException(status_code=500, detail=f"ดาวน์โหลดไฟล์ id '{file_id}' จาก Library ล้มเหลว")
    file_name, file_bytes = download_result
    await update_job_status(file_id, "queued", {"file_path": file_name})
    background_tasks.add_task(
        process_pdf_in_background,
        file_path_key=file_id,
        file_bytes=file_bytes,
        file_name=file_name,
        pages_str=request.pages,
        custom_collection_name=request.collection_name
    )
    return AcknowledgementResponse(
        message="Task accepted. Use the file_path to check status.",
        file_path=file_id,
        task_status="queued"
    )

@app.post("/process_by_id/", response_model=AcknowledgementResponse, status_code=status.HTTP_202_ACCEPTED)
async def process_by_file_path(request: ProcessByPathRequest, background_tasks: BackgroundTasks):
    await mark_activity("endpoint:process_by_id")
    file_id = request.file_path
    logger.info(f"ได้รับคำขอจาก Path/ID: '{file_id}', กำลังเพิ่ม Task...")
    download_result = await download_book_from_library(file_id)
    if download_result is None:
        raise HTTPException(status_code=500, detail=f"ดาวน์โหลดไฟล์ id '{file_id}' จาก Library ล้มเหลว")
    file_name, file_bytes = download_result
    await update_job_status(file_id, "queued", {"file_path": file_name})
    background_tasks.add_task(
        process_pdf_in_background,
        file_path_key=file_id,
        file_bytes=file_bytes,
        file_name=file_name,
        pages_str=request.pages,
        custom_collection_name=request.collection_name
    )
    return AcknowledgementResponse(
        message="Task accepted. Use the file_path to check status.",
        file_path=file_id,
        task_status="queued"
    )

@app.get("/status", response_model=JobStatusResponse)
async def get_job_status(file_path: str = Query(..., description="File Path ที่ได้รับจากการส่งไฟล์ (ต้อง URL Encoded)")):
    await mark_activity("endpoint:get_status")
    statuses = await _read_job_statuses()
    job_details = statuses.get(file_path)
    if not job_details:
        raise HTTPException(status_code=404, detail=f"Status for file_path '{file_path}' not found.")
    return JobStatusResponse(file_path=file_path, details=job_details)

@app.get("/ocr_stats", response_model=OCRStatsResponse)
async def get_ocr_statistics():
    global ocr_manager
    if ocr_manager is None:
        raise HTTPException(status_code=503, detail="OCR Manager is not available.")
    await mark_activity("endpoint:get_ocr_statistics")
    stats = ocr_manager.get_stats()
    return OCRStatsResponse(
        typhoon_success=stats["typhoon"]["success"],
        typhoon_errors=stats["typhoon"]["error"],
        typhoon_active_workers=stats["typhoon"]["active_workers"],
        gemini_success=stats["gemini"]["success"],
        gemini_errors=stats["gemini"]["error"],
        gemini_active_workers=stats["gemini"]["active_workers"],
        queue_size=stats["queue_size"]
    )

@app.delete("/cleanup/by_book_id", response_model=CleanupByBookIdResponse)
async def cleanup_by_book_id(request: CleanupByBookIdRequest):
    global qdrant_client
    if qdrant_client is None:
        raise HTTPException(status_code=503, detail="Qdrant client is not available.")
    await mark_activity("endpoint:cleanup_by_book_id")
    if not request.book_id or not str(request.book_id).strip():
        raise HTTPException(status_code=400, detail="ต้องระบุ book_id")
    if request.collection_name:
        collections = [request.collection_name.strip()]
    else:
        try:
            collections = await _list_all_collections()
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"ไม่สามารถดึงรายชื่อ collections: {e}")
    if not collections:
        return CleanupByBookIdResponse(total_matched=0, total_deleted=0, dry_run=request.dry_run, details=[])
    qfilter = await _qdrant_build_book_filter(request.book_id)
    total_matched = 0
    total_deleted = 0
    details: List[Dict[str, Any]] = []
    for col in collections:
        try:
            matched = await _qdrant_count_by_filter(col, qfilter)
        except Exception as e:
            details.append({"collection": col, "matched": 0, "deleted": 0, "status": "error", "error": str(e)})
            continue
        deleted = 0
        if not request.dry_run and matched > 0:
            try:
                await _qdrant_delete_by_filter(col, qfilter)
                deleted = matched
                await mark_activity(f"cleanup:deleted:{col}")
            except Exception as e:
                details.append({"collection": col, "matched": matched, "deleted": 0, "status": "error", "error": str(e)})
                total_matched += matched
                continue
        total_matched += matched
        total_deleted += deleted
        details.append({
            "collection": col,
            "matched": matched,
            "deleted": deleted if not request.dry_run else 0,
            "status": "ok" if (request.dry_run or deleted == matched) else "partial"
        })
    return CleanupByBookIdResponse(
        total_matched=total_matched,
        total_deleted=total_deleted if not request.dry_run else 0,
        dry_run=request.dry_run,
        details=details
    )

@app.delete("/cleanup/by_source", response_model=CleanupBySourceResponse)
async def cleanup_by_source(request: CleanupBySourceRequest):
    global qdrant_client
    if qdrant_client is None:
        raise HTTPException(status_code=503, detail="Qdrant client is not available.")
    await mark_activity("endpoint:cleanup_by_source")
    if not request.source or not str(request.source).strip():
        raise HTTPException(status_code=400, detail="ต้องระบุ source (metadata.source)")
    if request.collection_name:
        collections = [request.collection_name.strip()]
    else:
        try:
            collections = await _list_all_collections()
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"ไม่สามารถดึงรายชื่อ collections: {e}")
    if not collections:
        return CleanupBySourceResponse(total_matched=0, total_deleted=0, dry_run=request.dry_run, details=[])
    total_matched = 0
    total_deleted = 0
    details: List[Dict[str, Any]] = []
    for col in collections:
        try:
            qfilter = await _qdrant_build_source_filter(request.source)
            matched = await _qdrant_count_by_filter(col, qfilter)
        except Exception as e:
            details.append({"collection": col, "matched": 0, "deleted": 0, "status": "error", "error": str(e)})
            continue
        deleted = 0
        if not request.dry_run and matched > 0:
            try:
                await _qdrant_delete_by_filter(col, qfilter)
                deleted = matched
                await mark_activity(f"cleanup:deleted_by_source:{col}")
            except Exception as e:
                details.append({"collection": col, "matched": matched, "deleted": 0, "status": "error", "error": str(e)})
                total_matched += matched
                continue
        total_matched += matched
        total_deleted += deleted
        details.append({
            "collection": col,
            "matched": matched,
            "deleted": deleted if not request.dry_run else 0,
            "status": "ok" if (request.dry_run or deleted == matched) else "partial"
        })
    return CleanupBySourceResponse(
        total_matched=total_matched,
        total_deleted=total_deleted if not request.dry_run else 0,
        dry_run=request.dry_run,
        details=details
    )

@app.get("/")
async def root():
    await mark_activity("endpoint:root")
    return {"message": "บริการประมวลผล PDF (pdftext + Gemini + Dual OCR + MD Export) กำลังทำงาน. ใช้ /docs สำหรับเอกสาร API."}

@app.get("/health")
async def health_check():
    global ocr_manager, qdrant_client
    await mark_activity("endpoint:health")
    health_status = {"status": "healthy", "timestamp": datetime.now(timezone.utc).isoformat(), "components": {}}
    if ocr_manager and ocr_manager.running:
        stats = ocr_manager.get_stats()
        health_status["components"]["ocr_manager"] = {
            "status": "healthy",
            "typhoon_workers": stats["typhoon"]["active_workers"],
            "gemini_workers": stats["gemini"]["active_workers"],
            "queue_size": stats["queue_size"]
        }
    else:
        health_status["components"]["ocr_manager"] = {"status": "unhealthy", "reason": "OCR Manager not running"}
        health_status["status"] = "degraded"
    try:
        if qdrant_client:
            await asyncio.to_thread(qdrant_client.get_collections)
            health_status["components"]["qdrant"] = {"status": "healthy"}
        else:
            health_status["components"]["qdrant"] = {"status": "unhealthy", "reason": "Qdrant client not initialized"}
            health_status["status"] = "unhealthy"
    except Exception as e:
        health_status["components"]["qdrant"] = {"status": "unhealthy", "reason": str(e)}
        health_status["status"] = "unhealthy"
    missing_vars = []
    required_vars = {
        "GEMINI_API_KEY": GEMINI_API_KEY,
        "TYPHOON_API_KEY": TYPHOON_API_KEY,
        "QDRANT_URL": QDRANT_URL,
        "QDRANT_API_KEY": QDRANT_API_KEY,
        "LIBRARY_API_TOKEN": LIBRARY_API_TOKEN
    }
    for var_name, var_value in required_vars.items():
        if not var_value:
            missing_vars.append(var_name)
    if missing_vars:
        health_status["components"]["environment"] = {"status": "unhealthy", "missing_variables": missing_vars}
        health_status["status"] = "unhealthy"
    else:
        health_status["components"]["environment"] = {"status": "healthy"}
    status_code = 200 if health_status["status"] == "healthy" else 503
    return JSONResponse(content=health_status, status_code=status_code)

# --- Worker/Config Endpoints ---
@app.post("/ocr_queue/clear")
async def clear_ocr_queue():
    global ocr_manager
    if ocr_manager is None:
        raise HTTPException(status_code=503, detail="OCR Manager is not available.")
    cleared_typhoon = 0
    cleared_gemini = 0
    try:
        while True:
            ocr_manager.typhoon_queue.get_nowait()
            cleared_typhoon += 1
    except asyncio.QueueEmpty:
        pass
    try:
        while True:
            ocr_manager.gemini_queue.get_nowait()
            cleared_gemini += 1
    except asyncio.QueueEmpty:
        pass
    await mark_activity("endpoint:ocr_queue_clear")
    return {"message": f"Cleared {cleared_typhoon} Typhoon tasks and {cleared_gemini} Gemini tasks from OCR queues", "cleared_tasks": cleared_typhoon + cleared_gemini}

@app.get("/ocr_queue/status")
async def get_ocr_queue_status():
    global ocr_manager
    if ocr_manager is None:
        raise HTTPException(status_code=503, detail="OCR Manager is not available.")
    stats = ocr_manager.get_stats()
    await mark_activity("endpoint:ocr_queue_status")
    return {
        "queue_size": stats["queue_size"],
        "typhoon": {
            "total_success": stats["typhoon"]["success"],
            "total_errors": stats["typhoon"]["error"],
            "active_workers": stats["typhoon"]["active_workers"],
            "total_workers": TYPHOON_WORKERS,
            "success_rate": (
                stats["typhoon"]["success"] /
                (stats["typhoon"]["success"] + stats["typhoon"]["error"])
                if (stats["typhoon"]["success"] + stats["typhoon"]["error"]) > 0
                else 0
            )
        },
        "gemini": {
            "total_success": stats["gemini"]["success"],
            "total_errors": stats["gemini"]["error"],
            "active_workers": stats["gemini"]["active_workers"],
            "total_workers": GEMINI_WORKERS,
            "success_rate": (
                stats["gemini"]["success"] /
                (stats["gemini"]["success"] + stats["gemini"]["error"])
                if (stats["gemini"]["success"] + stats["gemini"]["error"]) > 0
                else 0
            )
        },
        "overall": {
            "total_processed": (
                stats["typhoon"]["success"] + stats["typhoon"]["error"] +
                stats["gemini"]["success"] + stats["gemini"]["error"]
            ),
            "total_success": stats["typhoon"]["success"] + stats["gemini"]["success"],
            "total_errors": stats["typhoon"]["error"] + stats["gemini"]["error"]
        }
    }

@app.post("/workers/restart")
async def restart_workers():
    global ocr_manager
    if ocr_manager is None:
        raise HTTPException(status_code=503, detail="OCR Manager is not available.")
    logger.info("กำลังรีสตาร์ท OCR Workers...")
    await ocr_manager.stop_workers()
    await asyncio.sleep(2)
    await ocr_manager.start_workers()
    await mark_activity("endpoint:workers_restart")
    logger.info("รีสตาร์ท OCR Workers สำเร็จ")
    return {"message": "OCR Workers restarted successfully", "typhoon_workers": TYPHOON_WORKERS, "gemini_workers": GEMINI_WORKERS}

@app.get("/config")
async def get_current_config():
    await mark_activity("endpoint:get_config")
    config_data = {
        "workers": {
            "typhoon_workers": TYPHOON_WORKERS,
            "gemini_workers": GEMINI_WORKERS,
            "page_concurrency": PAGE_CONCURRENCY,
            "embedding_concurrency": CONCURRENCY
        },
        "processing": {
            "ocr_dpi": OCR_DPI,
            "chunk_size": CHUNK_SIZE,
            "chunk_overlap": CHUNK_OVERLAP
        },
        "storage": {
            "qdrant_url": QDRANT_URL,
            "qdrant_vector_size": QDRANT_VECTOR_SIZE
        },
        "apis": {
            "ollama_embedding_url": OLLAMA_EMBEDDING_URL,
            "ollama_embedding_model": OLLAMA_EMBEDDING_MODEL_NAME,
            "fallback_embedding_url": FALLBACK_EMBEDDING_URL,
            "fallback_embedding_model": FALLBACK_EMBEDDING_MODEL_NAME,
            "library_api_base_url": LIBRARY_API_BASE_URL,
            "n8n_webhook_enabled": bool(N8N_WEBHOOK_URL)
        },
        "output": {
            "save_markdown_enabled": SAVE_MD_ENABLED,
            "markdown_output_dir": MD_OUTPUT_DIR,
            "save_images_enabled": SAVE_IMAGES_ENABLED,
            "images_output_dir": IMAGES_OUTPUT_DIR,
            "s3_upload_enabled": S3_UPLOAD_ENABLED,
            "s3_bucket": S3_BUCKET_NAME if S3_UPLOAD_ENABLED else None,
            "s3_region": AWS_REGION if S3_UPLOAD_ENABLED else None,
            "s3_directory": S3_DIRECTORY if S3_UPLOAD_ENABLED else None,
        }
    }
    return config_data

# --- Image Processing Helpers ---
async def extract_images_via_unstructured(file_bytes: bytes, page_num: int) -> List[Image.Image]:
    if not (_unstructured_available and USE_UNSTRUCTURED_IMAGES and file_bytes):
        return []
    try:
        elements = await asyncio.to_thread(
            partition_pdf,
            file=io.BytesIO(file_bytes),
            strategy="hi_res",
            extract_images_in_pdf=True,
            pages=[page_num],
        )
        out: List[Image.Image] = []
        for el in elements or []:
            if getattr(el, "category", None) == "Image":
                img_b64 = getattr(el, "image_base64", None)
                if not img_b64:
                    continue
                raw = __import__("base64").b64decode(img_b64)
                img = Image.open(io.BytesIO(raw)).convert("RGB")
                out.append(img)
        return out
    except Exception as e:
        logger.warning(f"Unstructured extract images ล้มเหลว (page {page_num}): {e}")
        return []

async def save_image_and_get_path(
    pil_img: Image.Image,
    file_name: str,
    page_num: int,
    idx: int,
    img_type: str
) -> Optional[str]:
    img_filename = f"{os.path.splitext(file_name or "doc")[0]}_p{page_num}_i{idx+1}_{img_type}.png"

    output_path: Optional[str] = None

    if S3_UPLOAD_ENABLED:
        s3_key = f"images/{img_filename}"
        with io.BytesIO() as buffer:
            pil_img.save(buffer, format="PNG")
            img_bytes = buffer.getvalue()
        
        output_path = await upload_to_s3(img_bytes, s3_key, "image/png")
        if output_path:
            logger.debug(f"[IMG] อัปโหลดภาพไปยัง S3 สำเร็จ: {output_path}")

    # Fallback to local saving if S3 is disabled or failed
    if not output_path and SAVE_IMAGES_ENABLED:
        os.makedirs(IMAGES_OUTPUT_DIR, exist_ok=True)
        saved_path = os.path.join(IMAGES_OUTPUT_DIR, img_filename)
        try:
            await asyncio.to_thread(pil_img.save, saved_path, format="PNG")
            output_path = os.path.relpath(saved_path, MD_OUTPUT_DIR)
            logger.debug(f"[IMG] บันทึกภาพลง local สำเร็จ: {output_path}")
        except Exception as e:
            logger.warning(f"[IMG] บันทึกภาพลง local ไม่สำเร็จ (page {page_num}, idx {idx}): {e}")

    return output_path

async def generate_detailed_image_description(image: Image.Image) -> str:
    global ocr_manager
    model = ocr_manager.vision_model if (ocr_manager and ocr_manager.vision_model) else None
    if model is None:
        return "(image description unavailable: Gemini model not initialized)"
    system_inst = (
        "You are an expert visual explainer. Describe the image comprehensively: "
        "objects, text, layout, relationships, actions"
        "and any charts/diagrams present"
        "description in natural language."
    )
    prompt = [
        image,
        f"{system_inst}\nReturn a detailed description in natural language. Avoid JSON. Use bullet points if suitable."
    ]
    try:
        resp = await asyncio.to_thread(model.generate_content, prompt)
        desc = (resp.text or "").strip()
        return desc or "(no description)"
    except Exception as e:
        logger.warning(f"Gemini image description failed: {e}")
        return "(image description failed)"

# ---------- Main ----------
if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8080)