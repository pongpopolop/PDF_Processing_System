# 📚 PDF Processing & Verification System

ระบบประมวลผลและตรวจสอบเอกสาร PDF แบบครบวงจร โดยใช้ AI หลายตัวทำงานร่วมกัน

[![Python](https://img.shields.io/badge/Python-3.10+-blue.svg)](https://www.python.org/downloads/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.104+-green.svg)](https://fastapi.tiangolo.com/)
[![CrewAI](https://img.shields.io/badge/CrewAI-Latest-orange.svg)](https://crewai.com/)

---

## 🎯 ภาพรวม

ระบบนี้ประกอบด้วย 3 ส่วนหลัก:

1. **📄 PDF Processing** (`unstuctur.py`)
   - แปลง PDF → Markdown
   - OCR (Typhoon + Gemini Vision)
   - แยก Tables, Charts, Images
   - บันทึกไปยัง Vector Database (Qdrant)

2. **🔍 Verification System** (CrewAI Pipeline)
   - ตรวจสอบความถูกต้องและครบถ้วน
   - ใช้ AI Agents ตรวจสอบ 4 ด้าน
   - รองรับทั้ง Batch และ Streaming

3. **💾 Vector Database** (Qdrant)
   - จัดเก็บ embeddings
   - รองรับ semantic search
   - Metadata management

---

## 🚀 Quick Start

### 1. ติดตั้ง

```bash
# Clone repository
git clone <repo-url>
cd test_craw

# ติดตั้ง dependencies
pip install -r requirements.txt

# หรือใช้ uv (แนะนำ)
pip install uv
uv pip install -r requirements.txt
```

### 2. ตั้งค่า Environment

```bash
# Copy และแก้ไข key.env
cp key.env.example key.env

# เพิ่ม API keys:
# - GEMINI_API_KEY
# - TYPHOON_API_KEY
# - QDRANT_URL
# - QDRANT_API_KEY
```

### 3. รันระบบ

```bash
# เริ่ม FastAPI service
uvicorn unstuctur:app --reload --port 8000

# ส่ง PDF ประมวลผล
curl -X POST "http://localhost:8000/process_pdf/" \
  -F "file=@document.pdf" \
  -F "collection_name=my_docs"
```

---

## 📖 เอกสาร

### 🎓 เริ่มต้นใช้งาน

| เอกสาร | คำอธิบาย | เวลาอ่าน |
|--------|----------|----------|
| **[Quick Start](docs/VERIFICATION_QUICKSTART.md)** | เริ่มใช้งานภายใน 5 นาที | 5 นาที |
| **[Timing Reference](docs/TIMING_REFERENCE.md)** | คำนวณเวลาประมวลผล | 3 นาที |

### 📚 เอกสารละเอียด

| เอกสาร | คำอธิบาย | เวลาอ่าน |
|--------|----------|----------|
| **[Verification Guide](docs/VERIFICATION_GUIDE.md)** | คู่มือ Verification ฉบับสมบูรณ์ | 30 นาที |
| **[System Overview](docs/SYSTEM_OVERVIEW_TH.md)** | ภาพรวมระบบ + คาดการณ์เวลา | 20 นาที |
| **[Verification Strategies](docs/VERIFICATION_STRATEGIES.md)** | Batch vs Streaming | 15 นาที |

---

## ⏱️ เวลาการประมวลผล

### สรุปเร็ว

| ขนาด | จำนวนหน้า | เวลา (มี Verification) |
|------|-----------|----------------------|
| 🟢 เล็ก | 5-10 | **2-4 นาที** |
| 🟡 กลาง | 20-50 | **7-15 นาที** |
| 🟠 ใหญ่ | 100-200 | **30-60 นาที** |
| 🔴 ใหญ่มาก | 500-1000 | **2-4 ชั่วโมง** |

### Configuration Profiles

```bash
# ⚡ Speed (Draft)
VERIFICATION_ENABLED=false
→ เร็วที่สุด แต่ไม่มี verification

# ⚖️ Balanced (Production) ← แนะนำ
VERIFICATION_ENABLED=true
VERIFICATION_THRESHOLD=0.85
→ คุณภาพดี + เร็วพอสมควร

# 💎 Quality (Archive)
VERIFICATION_ENABLED=true
VERIFICATION_THRESHOLD=0.90
→ คุณภาพสูงสุด แต่ใช้เวลานาน
```

---

## 📁 โครงสร้างโปรเจค

```
test_craw/
├── 📄 unstuctur.py              # FastAPI PDF processing service
├── 📋 requirements.txt          # Dependencies
├── 🔑 key.env                   # Environment variables (create from key.env.example)
│
├── 📂 src/test_craw/            # CrewAI agents & tools
│   ├── crew.py                  # Agent configuration
│   ├── main.py                  # Entry point
│   ├── config/
│   │   ├── agents.yaml          # Agent definitions
│   │   └── tasks.yaml           # Task definitions
│   └── tools/                   # CrewAI tools
│       ├── content_verifier_tool.py     # Verification tool
│       ├── marker_tool.py               # PDF conversion
│       ├── procedure_tool.py            # Procedure storage
│       └── vector_memory_tool.py        # Vector memory
│
├── 📂 scripts/                  # Utility scripts
│   ├── verification_pipeline.py         # Batch verification
│   ├── streaming_verification.py       # Streaming verification
│   └── test_verification.py            # Test suite
│
├── 📂 examples/                 # Code examples
│   └── unstuctur_integration.py        # Integration examples
│
├── 📂 docs/                     # Documentation
│   ├── VERIFICATION_QUICKSTART.md      # Quick start guide
│   ├── VERIFICATION_GUIDE.md           # Complete guide
│   ├── SYSTEM_OVERVIEW_TH.md           # System overview
│   ├── TIMING_REFERENCE.md             # Time calculator
│   ├── VERIFICATION_STRATEGIES.md      # Batch vs Streaming
│   └── ANSWER_STREAMING_VS_BATCH.md    # FAQ
│
└── 📂 logs/                     # Log files
```

---

## 🛠️ API Endpoints

### ประมวลผล PDF

```bash
POST /process_pdf/
  - file: PDF file (required)
  - pages: หน้าที่ต้องการ (optional, e.g., "1-10,15,20-25")
  - collection_name: ชื่อ collection (optional)
```

### ตรวจสอบสถานะ

```bash
GET /job_status/?file_path=<file_path>
```

### อื่น ๆ

- `GET /collections/{name}/sources` - แหล่งข้อมูล
- `GET /ocr_statistics/` - สถิติ OCR
- `DELETE /cleanup_by_book_id/` - ลบข้อมูล
- `POST /restart_workers/` - รีสตาร์ท workers

---

## 🧪 Testing

```bash
# ทดสอบ verification system
python scripts/test_verification.py

# ทดสอบกับ PDF จริง
python scripts/test_verification.py /path/to/document.pdf

# ทดสอบ streaming verification
python scripts/streaming_verification.py
```

---

## ⚙️ Configuration

### Environment Variables

```bash
# API Keys
GEMINI_API_KEY=your_gemini_key
TYPHOON_API_KEY=your_typhoon_key
QDRANT_URL=your_qdrant_url
QDRANT_API_KEY=your_qdrant_key

# Performance
PAGE_CONCURRENCY=30              # จำนวนหน้าที่ process พร้อมกัน
TYPHOON_WORKERS=20               # Typhoon OCR workers
GEMINI_WORKERS=10                # Gemini Vision workers
OCR_DPI=600                      # คุณภาพ OCR

# Verification
VERIFICATION_ENABLED=true        # เปิด/ปิด verification
VERIFICATION_THRESHOLD=0.85      # คะแนนขั้นต่ำที่ถือว่าผ่าน
MAX_VERIFICATION_RETRIES=2       # จำนวนครั้งที่ retry ได้

# Features
SAVE_MD_ENABLED=true            # บันทึก Markdown
SAVE_IMAGES_ENABLED=true        # บันทึกรูปภาพ
IMAGE_DESC_ENABLED=true         # สร้างคำอธิบายรูป
S3_UPLOAD_ENABLED=false         # อัปโหลด S3
```

---

## 🔍 Verification System

### 4 มิติการตรวจสอบ

1. **Completeness** (35%) - ความครบถ้วนของข้อความ
2. **Accuracy** (35%) - ใช้ Gemini Vision เปรียบเทียบ
3. **Structure** (15%) - headings และโครงสร้าง
4. **Tables/Charts** (15%) - ตารางและกราฟ

### สถานะ

- ✅ **PASS**: Score ≥ 0.85
- ⚠️ **NEEDS_REVIEW**: Score 0.70-0.84
- ❌ **FAIL**: Score < 0.70

---

## 💡 Best Practices

### ✅ ควรทำ

- ใช้ **Balanced config** สำหรับ production
- Monitor API quotas (Gemini, Typhoon)
- ตั้ง alerts สำหรับ errors
- Backup results ไปยัง S3
- ใช้ **Streaming Verification** สำหรับเอกสารใหญ่

### ❌ ไม่ควรทำ

- ตั้ง concurrency สูงเกินไป (rate limits)
- ใช้ DPI สูงมาก (>800)
- Skip verification สำหรับเอกสารสำคัญ
- Process หลายไฟล์ใหญ่พร้อมกัน

---

## 🐛 Troubleshooting

### ช้าเกินไป?

```bash
# เพิ่ม concurrency
export PAGE_CONCURRENCY=50

# หรือปิด verification ชั่วคราว
export VERIFICATION_ENABLED=false
```

### Verification ไม่ผ่าน?

```bash
# ลด threshold
export VERIFICATION_THRESHOLD=0.80

# เพิ่ม quality
export OCR_DPI=800
```

### API Rate Limit?

```bash
# ลด workers
export GEMINI_WORKERS=5
```

ดู [Troubleshooting Guide](docs/VERIFICATION_GUIDE.md#troubleshooting) สำหรับรายละเอียด

---

## 📊 Performance

### เปรียบเทียบ Verification Modes

| Mode | เวลา (100 หน้า) | Use Case |
|------|----------------|----------|
| **Batch** | 7-8 นาที | เอกสารเล็ก, ต้องการ simplicity |
| **Streaming** | 0.8-1 นาที | **เอกสารใหญ่, production** ⭐ |

💡 **Streaming เร็วกว่า Batch ถึง 8-9 เท่า!**

---

## 🤝 Contributing

### พัฒนาระบบเพิ่มเติม

1. Fork repository
2. สร้าง feature branch
3. เขียน tests
4. Submit pull request

### รายงานปัญหา

- เปิด issue พร้อมระบุ: version, config, logs

---

## 📞 Support

- **Documentation**: ดูใน `docs/` folder
- **Examples**: ดูใน `examples/` folder
- **Tests**: รันด้วย `python scripts/test_verification.py`

---

## 📜 License

[Your License]

---

## 🎉 Credits

Built with:
- [FastAPI](https://fastapi.tiangolo.com/) - Web framework
- [CrewAI](https://crewai.com/) - Multi-agent system
- [Gemini](https://ai.google.dev/) - Vision AI
- [Typhoon](https://www.scb10x.com/typhoon) - OCR
- [Qdrant](https://qdrant.tech/) - Vector database
- [PyMuPDF](https://pymupdf.readthedocs.io/) - PDF processing

---

**Version:** 1.0.0  
**Last Updated:** 2025-10-06

**Happy Processing! 📄✨**
