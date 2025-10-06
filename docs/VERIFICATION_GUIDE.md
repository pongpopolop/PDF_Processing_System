# 🔍 PDF Verification Pipeline Guide

## ภาพรวมระบบ

ระบบนี้รวมการประมวลผล PDF (`unstuctur.py`) เข้ากับ CrewAI Verification Pipeline เพื่อตรวจสอบความถูกต้องและครบถ้วนของเนื้อหาที่ดึงออกมา

---

## 📊 Architecture Diagram

```
┌──────────────────────────────────────────────────────────────────┐
│                    INPUT: PDF Document                           │
└───────────────────────┬──────────────────────────────────────────┘
                        │
                        ▼
┌──────────────────────────────────────────────────────────────────┐
│  PHASE 1: PDF Processing (unstuctur.py)                          │
├──────────────────────────────────────────────────────────────────┤
│                                                                   │
│  1. Upload PDF → FastAPI endpoint                                │
│  2. Parse PDF with PyMuPDF                                       │
│  3. Extract Layout (pdftext/unstructured)                        │
│  4. Concurrent Page Processing:                                  │
│     ┌─────────────────────────────────────┐                     │
│     │ - Text Extraction                    │                     │
│     │ - OCR (Typhoon/Gemini Vision)        │                     │
│     │ - Table Detection & Conversion       │                     │
│     │ - Chart/Diagram Analysis             │                     │
│     │ - Image Extraction & Description     │                     │
│     └─────────────────────────────────────┘                     │
│  5. Generate Embeddings                                          │
│  6. Upsert to Qdrant (verified=false)                           │
│  7. Save Markdown + Images                                       │
│                                                                   │
│  OUTPUT: markdown_content, image_paths, point_ids               │
└───────────────────────┬──────────────────────────────────────────┘
                        │
                        ▼
┌──────────────────────────────────────────────────────────────────┐
│  PHASE 2: Verification (CrewAI Pipeline)                         │
├──────────────────────────────────────────────────────────────────┤
│                                                                   │
│  ┌────────────────────────────────────────────┐                 │
│  │  Verifier Agent                            │                 │
│  │  (content_verifier_tool)                   │                 │
│  ├────────────────────────────────────────────┤                 │
│  │                                             │                 │
│  │  1. Load Original PDF                      │                 │
│  │  2. Load Extracted Markdown                │                 │
│  │                                             │                 │
│  │  3. Check Completeness:                    │                 │
│  │     • Word coverage (original vs extracted)│                 │
│  │     • Missing content detection            │                 │
│  │     Score: 0.0 - 1.0                       │                 │
│  │                                             │                 │
│  │  4. Check Accuracy (Gemini Vision):        │                 │
│  │     • Compare page image vs markdown       │                 │
│  │     • Identify discrepancies               │                 │
│  │     Score: 0.0 - 1.0                       │                 │
│  │                                             │                 │
│  │  5. Check Structure:                       │                 │
│  │     • Heading preservation                 │                 │
│  │     • Document hierarchy                   │                 │
│  │     Score: 0.0 - 1.0                       │                 │
│  │                                             │                 │
│  │  6. Check Tables/Charts:                   │                 │
│  │     • Table detection vs markdown tables   │                 │
│  │     • Chart/graph preservation             │                 │
│  │     Score: 0.0 - 1.0                       │                 │
│  │                                             │                 │
│  │  7. Calculate Confidence Score:            │                 │
│  │     = 0.35×Completeness                    │                 │
│  │     + 0.35×Accuracy                        │                 │
│  │     + 0.15×Structure                       │                 │
│  │     + 0.15×Tables                          │                 │
│  │                                             │                 │
│  │  OUTPUT: VerificationResult                │                 │
│  └────────────────────────────────────────────┘                 │
│                                                                   │
└───────────────────────┬──────────────────────────────────────────┘
                        │
                        ▼
┌──────────────────────────────────────────────────────────────────┐
│  PHASE 3: Decision Making (Supervisor Agent)                     │
├──────────────────────────────────────────────────────────────────┤
│                                                                   │
│  IF Confidence Score >= Threshold (default: 0.85):              │
│  ┌────────────────────────────────────────┐                     │
│  │  ✓ PASS                                │                     │
│  │  • Update Qdrant (verified=true)       │                     │
│  │  • Send success webhook                │                     │
│  │  • Job status: "completed_verified"    │                     │
│  └────────────────────────────────────────┘                     │
│                                                                   │
│  ELSE IF Retry Count < Max Retries (default: 2):                │
│  ┌────────────────────────────────────────┐                     │
│  │  ⚠️ RETRY                               │                     │
│  │  • Analyze issues                       │                     │
│  │  • Adjust procedure parameters          │                     │
│  │  • Reprocess with unstuctur.py          │                     │
│  │  • Increment retry counter              │                     │
│  └────────────────────────────────────────┘                     │
│                                                                   │
│  ELSE:                                                            │
│  ┌────────────────────────────────────────┐                     │
│  │  ❌ ESCALATE                            │                     │
│  │  • Mark as "needs_manual_review"        │                     │
│  │  • Log all issues                       │                     │
│  │  • Send notification to human reviewer │                     │
│  │  • Keep in Qdrant (verified=false)     │                     │
│  └────────────────────────────────────────┘                     │
│                                                                   │
└──────────────────────────────────────────────────────────────────┘
```

---

## 🚀 การติดตั้งและตั้งค่า

### 1. ติดตั้ง Dependencies

```bash
# ติดตั้ง packages เพิ่มเติม
pip install crewai crewai-tools
pip install google-generativeai
pip install qdrant-client
pip install PyMuPDF pillow
```

### 2. ตั้งค่า Environment Variables

เพิ่มใน `key.env`:

```bash
# Existing variables
GEMINI_API_KEY=your_gemini_key
TYPHOON_API_KEY=your_typhoon_key
QDRANT_URL=your_qdrant_url
QDRANT_API_KEY=your_qdrant_key
LIBRARY_API_TOKEN=your_library_token

# NEW: Verification Settings
VERIFICATION_ENABLED=true
VERIFICATION_THRESHOLD=0.85      # คะแนนขั้นต่ำที่ถือว่าผ่าน (0.0-1.0)
MAX_VERIFICATION_RETRIES=2       # จำนวนครั้งที่ลองใหม่ได้
VERIFICATION_TIMEOUT=300         # timeout (วินาที)
```

### 3. ไฟล์ที่สำคัญ

```
test_craw/
├── unstuctur.py                 # FastAPI PDF processing service
├── verification_pipeline.py     # Verification orchestrator
├── unstuctur_integration.py     # Integration code & examples
├── src/test_craw/
│   ├── crew.py                  # CrewAI configuration
│   ├── config/
│   │   ├── agents.yaml          # Agent definitions
│   │   └── tasks.yaml           # Task definitions
│   └── tools/
│       ├── content_verifier_tool.py  # Verification tool
│       ├── marker_tool.py
│       ├── procedure_tool.py
│       └── vector_memory_tool.py
└── key.env                      # Environment variables
```

---

## 📝 วิธีการใช้งาน

### Option 1: ใช้ Verification Pipeline แยก

```python
from verification_pipeline import run_verification_pipeline

# หลังจาก process PDF เสร็จแล้ว
result = await run_verification_pipeline(
    job_id="job_123",
    file_name="document.pdf",
    file_path="/path/to/document.pdf",
    collection_name="my_collection",
    extracted_markdown=markdown_content,
    extracted_images=image_paths,
    page_count=10,
    pages_processed=[0, 1, 2, 3, 4],
    qdrant_point_ids=["point_1", "point_2"],
    processing_metadata={},
    verification_threshold=0.85,
    retry_count=0,
)

print(f"Status: {result.status}")
print(f"Score: {result.confidence_score}")
```

### Option 2: Integration กับ unstuctur.py

ดูตัวอย่างโค้ดใน `unstuctur_integration.py` สำหรับ:
- เพิ่มฟังก์ชัน verification
- แก้ไข `process_pdf_in_background()`
- อัปเดต `ProcessingResponse` model

---

## 🔍 การตรวจสอบ (Verification Checks)

### 1. **Completeness Check** (น้ำหนัก 35%)

ตรวจสอบว่าดึงข้อความครบถ้วนหรือไม่

- เปรียบเทียบจำนวนคำระหว่าง original PDF กับ extracted markdown
- คำนวณ word coverage percentage
- **ผ่าน**: coverage ≥ 80%
- **เตือน**: coverage 60-80%
- **ไม่ผ่าน**: coverage < 60%

### 2. **Accuracy Check** (น้ำหนัก 35%)

ใช้ Gemini Vision AI เปรียบเทียบภาพหน้า PDF กับ markdown

- แปลงหน้า PDF เป็นรูปภาพ (DPI 150)
- ส่งภาพ + markdown ไปให้ Gemini Vision
- AI วิเคราะห์ความถูกต้องและหา discrepancies
- **ผ่าน**: score ≥ 0.80
- **เตือน**: score 0.60-0.80
- **ไม่ผ่าน**: score < 0.60

### 3. **Structure Check** (น้ำหนัก 15%)

ตรวจสอบโครงสร้างเอกสาร

- ตรวจหา headings (font size > 14)
- เปรียบเทียบจำนวน headings ใน original vs markdown
- **ผ่าน**: heading coverage ≥ 70%

### 4. **Tables/Charts Check** (น้ำหนัก 15%)

ตรวจสอบตารางและกราฟ

- ตรวจหาเส้นตาราง (horizontal/vertical lines)
- ตรวจสอบว่า markdown มี table syntax (`|` และ `---|`)
- **ผ่าน**: ตารางที่พบถูกแปลงเป็น markdown
- **ไม่ผ่าน**: พบตารางแต่ไม่มีใน markdown

---

## 📊 Confidence Score Calculation

```python
confidence_score = (
    completeness_score × 0.35 +
    accuracy_score × 0.35 +
    structure_score × 0.15 +
    table_chart_score × 0.15
)
```

### ตัวอย่าง:

| Metric | Score | Weight | Weighted |
|--------|-------|--------|----------|
| Completeness | 0.92 | 0.35 | 0.322 |
| Accuracy | 0.88 | 0.35 | 0.308 |
| Structure | 0.85 | 0.15 | 0.128 |
| Tables | 0.90 | 0.15 | 0.135 |
| **Total** | | | **0.893** |

Status: **PASS** ✓ (≥ 0.85 threshold)

---

## 🔄 Retry Logic

### สถานการณ์ที่จะ Retry:

1. **Confidence score < threshold** และยังไม่ครบจำนวน retry
2. **Missing tables** - ปรับ parameters สำหรับตาราง
3. **Low completeness** - ปรับ OCR DPI หรือ provider
4. **Structure issues** - ปรับ layout detection

### กระบวนการ Retry:

```
1. Supervisor วิเคราะห์ issues
2. แก้ไข procedure parameters:
   - OCR_DPI (ถ้าต่ำ → เพิ่ม)
   - USE_UNSTRUCTURED_IMAGES (toggle)
   - VISION_TABLE_FULLPAGE_FALLBACK (enable)
3. บันทึก procedure version ใหม่
4. เรียก unstuctur.py ประมวลผลใหม่
5. ตรวจสอบอีกครั้ง
```

---

## 📋 ผลลัพธ์ที่คาดหวัง

### PASS ✓

```json
{
  "status": "PASS",
  "confidence_score": 0.893,
  "completeness_score": 0.92,
  "accuracy_score": 0.88,
  "structure_score": 0.85,
  "table_chart_score": 0.90,
  "issues": [],
  "suggestions": [],
  "verified": true
}
```

### NEEDS_REVIEW ⚠️

```json
{
  "status": "NEEDS_REVIEW",
  "confidence_score": 0.76,
  "completeness_score": 0.78,
  "accuracy_score": 0.82,
  "structure_score": 0.65,
  "table_chart_score": 0.70,
  "issues": [
    {
      "page": 3,
      "type": "structure_issue",
      "severity": "medium",
      "message": "Some headings may not be preserved"
    }
  ],
  "suggestions": ["Manual review recommended for page 3 structure"],
  "verified": false
}
```

### FAIL ❌

```json
{
  "status": "FAIL",
  "confidence_score": 0.52,
  "completeness_score": 0.55,
  "accuracy_score": 0.48,
  "structure_score": 0.60,
  "table_chart_score": 0.45,
  "issues": [
    {
      "page": 5,
      "type": "missing_table",
      "severity": "high",
      "message": "Table detected but not extracted"
    },
    {
      "page": 7,
      "type": "incomplete_extraction",
      "severity": "high",
      "message": "Only 55% of words extracted"
    }
  ],
  "suggestions": [
    "Reprocess with higher OCR DPI",
    "Enable table detection fallback"
  ],
  "verified": false
}
```

---

## 🛠️ การ Debug

### 1. ดู Logs

```bash
# unstuctur.py logs
tail -f logs/unstuctur.log

# CrewAI logs
tail -f logs/crewai.log
```

### 2. ตรวจสอบ Job Status

```bash
curl "http://localhost:8000/job_status/?file_path=document.pdf"
```

### 3. ดู Verification Report

```python
# ใน verification result
print(result.detailed_report)
```

### 4. ตรวจสอบ Qdrant

```python
from qdrant_client import QdrantClient

client = QdrantClient(url=QDRANT_URL, api_key=QDRANT_API_KEY)

# ดู points ที่ verified=false
points = client.scroll(
    collection_name="your_collection",
    scroll_filter={"verified": False},
    limit=10
)
```

---

## ⚡ Performance Tuning

### Concurrent Processing

```bash
# ปรับจำนวน workers
TYPHOON_WORKERS=30        # เพิ่มถ้า Typhoon มี capacity
GEMINI_WORKERS=15         # เพิ่มถ้า Gemini quota พอ
PAGE_CONCURRENCY=50       # เพิ่มถ้า memory เพียงพอ
```

### Verification Timeout

```bash
# เอกสารยาว ๆ อาจต้องเพิ่ม timeout
VERIFICATION_TIMEOUT=600  # 10 minutes
```

### Threshold Adjustment

```bash
# ปรับตามความต้องการ precision
VERIFICATION_THRESHOLD=0.90  # Strict (fewer false positives)
VERIFICATION_THRESHOLD=0.80  # Balanced
VERIFICATION_THRESHOLD=0.70  # Lenient (fewer false negatives)
```

---

## 📞 API Endpoints

### 1. Process PDF with Verification

```bash
curl -X POST "http://localhost:8000/process_pdf/" \
  -F "file=@document.pdf" \
  -F "collection_name=my_docs"
```

Response:
```json
{
  "message": "Task accepted",
  "file_path": "document.pdf",
  "task_status": "queued"
}
```

### 2. Check Verification Status

```bash
curl "http://localhost:8000/job_status/?file_path=document.pdf"
```

Response:
```json
{
  "job_status": {
    "status": "completed_verified",
    "verification": {
      "status": "PASS",
      "confidence_score": 0.893,
      "verified": true
    }
  }
}
```

---

## 🎯 Best Practices

### 1. **Pre-processing**
- ใช้ PDF คุณภาพดี (ไม่ blur, ไม่เอียง)
- หลีกเลี่ยง scanned documents คุณภาพต่ำ

### 2. **Verification Settings**
- เริ่มต้นด้วย threshold = 0.85
- ปรับตามความต้องการ precision/recall

### 3. **Retry Strategy**
- ตั้ง MAX_RETRIES = 2-3
- เกิน 3 ครั้ง ควร escalate

### 4. **Monitoring**
- ติดตาม verification pass rate
- วิเคราะห์ common issues
- ปรับ procedure ตาม patterns

### 5. **Manual Review Queue**
- สร้าง workflow สำหรับ NEEDS_REVIEW
- Assign human reviewers
- ใช้ feedback ปรับปรุงระบบ

---

## 🐛 Troubleshooting

### Problem: Verification ใช้เวลานานเกินไป

**Solution:**
```bash
# ลด page_concurrency
PAGE_CONCURRENCY=10

# เพิ่ม timeout
VERIFICATION_TIMEOUT=600

# ปิด accuracy check (ช่วยเวลาได้มาก)
# แก้ใน content_verifier_tool.py
check_accuracy: bool = False
```

### Problem: Accuracy score ต่ำเสมอ

**Cause:** Gemini Vision API อาจตีความ strict เกินไป

**Solution:**
```python
# ปรับ weight ใน confidence calculation
confidence_score = (
    completeness_score × 0.40 +  # เพิ่ม
    accuracy_score × 0.30 +      # ลด
    structure_score × 0.15 +
    table_chart_score × 0.15
)
```

### Problem: ตาราง detect แต่ score ต่ำ

**Solution:**
```bash
# เปิด vision table fallback
VISION_TABLE_FULLPAGE_FALLBACK=true

# เพิ่ม DPI สำหรับตาราง
OCR_DPI=800
```

---

## 📈 Metrics & Analytics

### ตัวอย่าง Metrics ที่ควรติดตาม:

```python
# Verification metrics
{
    "total_documents": 1000,
    "pass_rate": 0.87,           # 87% ผ่าน
    "needs_review_rate": 0.08,   # 8% ต้องตรวจ
    "fail_rate": 0.05,           # 5% ไม่ผ่าน
    "avg_confidence": 0.89,
    "avg_processing_time": 45.2,  # seconds
    "retry_rate": 0.12,          # 12% ต้อง retry
}
```

### Dashboard (ตัวอย่าง)

```
┌─────────────────────────────────────────┐
│  Verification Dashboard                 │
├─────────────────────────────────────────┤
│  Today's Stats:                         │
│  • Processed: 1,234 documents           │
│  • Pass: 1,073 (87%)          [██████▒] │
│  • Review: 99 (8%)            [█▒▒▒▒▒▒] │
│  • Fail: 62 (5%)              [█▒▒▒▒▒▒] │
│                                          │
│  Avg Scores:                            │
│  • Completeness: 0.91                   │
│  • Accuracy: 0.88                       │
│  • Structure: 0.86                      │
│  • Tables: 0.82                         │
│                                          │
│  Performance:                           │
│  • Avg Time: 42.1s                      │
│  • P95 Time: 78.5s                      │
│  • Timeout Rate: 0.2%                   │
└─────────────────────────────────────────┘
```

---

## 🚀 Next Steps

1. **ทดสอบระบบ**
   ```bash
   python verification_pipeline.py
   ```

2. **รัน unstuctur.py พร้อม verification**
   ```bash
   uvicorn unstuctur:app --reload
   ```

3. **ส่ง PDF ทดสอบ**
   ```bash
   curl -X POST "http://localhost:8000/process_pdf/" \
     -F "file=@test.pdf"
   ```

4. **ตรวจสอบผลลัพธ์**
   ```bash
   curl "http://localhost:8000/job_status/?file_path=test.pdf"
   ```

---

## 📚 Additional Resources

- [CrewAI Documentation](https://docs.crewai.com/)
- [Gemini Vision API](https://ai.google.dev/gemini-api/docs/vision)
- [Qdrant Documentation](https://qdrant.tech/documentation/)
- [PyMuPDF Documentation](https://pymupdf.readthedocs.io/)

---

**ติดต่อ:**
- Issues: Create issue in repo
- Questions: Contact dev team

**Version:** 1.0.0  
**Last Updated:** 2025-10-06

