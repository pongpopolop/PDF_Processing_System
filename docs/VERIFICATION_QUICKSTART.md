# 🚀 Verification Pipeline - Quick Start

## ภาพรวม

ระบบนี้เพิ่ม **AI Verification Layer** ให้กับ `unstuctur.py` โดยใช้ **CrewAI agents** ตรวจสอบความถูกต้องและครบถ้วนของเนื้อหาที่ดึงจาก PDF

---

## ✨ คุณสมบัติหลัก

✓ **ตรวจสอบความครบถ้วน** - เปรียบเทียบจำนวนคำ original vs extracted  
✓ **ตรวจสอบความถูกต้อง** - ใช้ Gemini Vision เปรียบเทียบภาพหน้า PDF  
✓ **ตรวจสอบโครงสร้าง** - ตรวจหา headings และ hierarchy  
✓ **ตรวจสอบตาราง/กราฟ** - ตรวจว่าดึงตารางครบหรือไม่  
✓ **Retry Logic** - ประมวลผลใหม่อัตโนมัติถ้าไม่ผ่าน  
✓ **Human Escalation** - ส่งต่อให้มนุษย์ตรวจถ้าครบจำนวน retry  

---

## 📁 ไฟล์ที่สร้างใหม่

```
test_craw/
├── verification_pipeline.py              # 🆕 Verification orchestrator
├── unstuctur_integration.py              # 🆕 Integration examples
├── test_verification.py                  # 🆕 Test suite
├── VERIFICATION_GUIDE.md                 # 🆕 Complete documentation
├── VERIFICATION_QUICKSTART.md            # 🆕 This file
└── src/test_craw/tools/
    └── content_verifier_tool.py          # 🆕 Verification tool for CrewAI
```

### ไฟล์ที่แก้ไข

```
src/test_craw/
├── crew.py                    # ✏️ เพิ่ม ContentVerifierTool
└── config/
    └── tasks.yaml             # ✏️ อัปเดต verification_task
```

---

## 🎯 การทำงานแบบสั้น

```
PDF → unstuctur.py → Markdown + Images
                    ↓
              CrewAI Verifier (ตรวจสอบ)
                    ↓
         ┌──────────┴──────────┐
         ↓                      ↓
    PASS (85%+)          FAIL (<85%)
         ↓                      ↓
  Update Qdrant        Retry หรือ Escalate
  (verified=true)
```

---

## ⚙️ ติดตั้งและตั้งค่า

### 1. Install Dependencies (ถ้ายังไม่มี)

```bash
pip install crewai crewai-tools google-generativeai
```

### 2. เพิ่มใน `key.env`

```bash
# Verification Settings
VERIFICATION_ENABLED=true
VERIFICATION_THRESHOLD=0.85
MAX_VERIFICATION_RETRIES=2
VERIFICATION_TIMEOUT=300
```

### 3. ทดสอบระบบ

```bash
# ทดสอบพื้นฐาน
python test_verification.py

# ทดสอบกับ PDF จริง
python test_verification.py /path/to/your/document.pdf
```

---

## 🔧 การใช้งาน

### Option 1: เรียกใช้แยกจาก Code

```python
from verification_pipeline import run_verification_pipeline

result = await run_verification_pipeline(
    job_id="job_123",
    file_name="document.pdf",
    file_path="/path/to/document.pdf",
    collection_name="my_collection",
    extracted_markdown=markdown_text,
    extracted_images=image_paths,
    page_count=10,
    pages_processed=[0, 1, 2, 3],
    qdrant_point_ids=["point_1", "point_2"],
    processing_metadata={},
)

print(f"Status: {result.status}")
print(f"Score: {result.confidence_score:.3f}")
```

### Option 2: Integration กับ unstuctur.py

ดูตัวอย่างโค้ดใน `unstuctur_integration.py` 

**ขั้นตอนสั้น ๆ:**

1. เพิ่มฟังก์ชัน `run_crewai_verification()` และ `handle_verification_result()` ใน `unstuctur.py`
2. แก้ไข `process_pdf_in_background()` เพื่อเรียก verification หลังจาก process เสร็จ
3. อัปเดต `ProcessingResponse` model ให้มี field `verification`

---

## 📊 คะแนนและเกณฑ์

### Confidence Score

```
Score = (Completeness × 0.35) + (Accuracy × 0.35) 
      + (Structure × 0.15) + (Tables × 0.15)
```

### สถานะ

- **PASS** ✓: Score ≥ 0.85 (threshold)
- **NEEDS_REVIEW** ⚠️: Score 0.70-0.84
- **FAIL** ❌: Score < 0.70

---

## 🔍 การตรวจสอบ

### 1. Completeness (35%)
เปรียบเทียบจำนวนคำ → ผ่านถ้า coverage ≥ 80%

### 2. Accuracy (35%)
ใช้ Gemini Vision เปรียบเทียบภาพ → ผ่านถ้า score ≥ 0.80

### 3. Structure (15%)
ตรวจหา headings → ผ่านถ้า coverage ≥ 70%

### 4. Tables/Charts (15%)
ตรวจหาตาราง → ผ่านถ้าตารางทุกตัวถูกแปลง

---

## 🔄 Retry Logic

```
FAIL → Retry (ครั้งที่ 1)
  ↓
FAIL → Retry (ครั้งที่ 2)
  ↓
FAIL → ESCALATE (ส่งให้มนุษย์)
```

Supervisor Agent จะวิเคราะห์ issues และปรับ parameters ก่อน retry

---

## 📈 ผลลัพธ์ตัวอย่าง

### ✓ PASS

```json
{
  "status": "PASS",
  "confidence_score": 0.893,
  "verified": true,
  "issues": []
}
```

### ❌ FAIL

```json
{
  "status": "FAIL",
  "confidence_score": 0.52,
  "verified": false,
  "issues": [
    {
      "page": 5,
      "type": "missing_table",
      "severity": "high"
    }
  ],
  "suggestions": [
    "Reprocess with higher OCR DPI"
  ]
}
```

---

## 🐛 Troubleshooting

### ปัญหา: Import error

```bash
# ตรวจสอบว่าติดตั้งครบ
pip install -r requirements.txt
```

### ปัญหา: Gemini API error

```bash
# ตรวจสอบ API key
echo $GEMINI_API_KEY

# หรือดูใน key.env
cat key.env | grep GEMINI
```

### ปัญหา: Verification ช้า

```bash
# เพิ่ม timeout
VERIFICATION_TIMEOUT=600

# หรือปิด accuracy check (ประหยัดเวลา)
# แก้ใน content_verifier_tool.py: check_accuracy=False
```

---

## 📚 เอกสารเพิ่มเติม

- **VERIFICATION_GUIDE.md** - เอกสารฉบับสมบูรณ์ พร้อม diagrams, examples, best practices
- **unstuctur_integration.py** - ตัวอย่างโค้ด integration
- **test_verification.py** - Test suite

---

## 🎓 Next Steps

1. ✅ ทดสอบระบบ: `python test_verification.py`
2. ✅ อ่านเอกสารเต็ม: `VERIFICATION_GUIDE.md`
3. ✅ ดู integration examples: `unstuctur_integration.py`
4. ✅ ปรับแต่ง parameters ตามความต้องการ
5. ✅ Integrate กับ `unstuctur.py`
6. ✅ Monitor verification metrics

---

## 💡 Tips

- เริ่มต้นด้วย threshold = 0.85 (balanced)
- ปรับตามความต้องการ precision vs recall
- ติดตาม pass rate และปรับ parameters
- สร้าง manual review queue สำหรับ NEEDS_REVIEW
- ใช้ verification insights ปรับปรุงระบบ

---

**Happy Verifying! 🎉**

