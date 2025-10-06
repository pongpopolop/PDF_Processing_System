# 📚 ระบบประมวลผลและตรวจสอบเอกสาร PDF

## ภาพรวมระบบ (System Overview)

ระบบนี้เป็น **Pipeline แบบครบวงจร** สำหรับประมวลผลเอกสาร PDF โดยใช้ AI หลายตัวทำงานร่วมกัน ประกอบด้วย 2 ส่วนหลัก:

1. **PDF Processing System** (`unstuctur.py`) - FastAPI service สำหรับแปลง PDF เป็น Markdown
2. **Verification System** (CrewAI Pipeline) - ตรวจสอบความถูกต้องและครบถ้วนของเนื้อหา

---

## 🏗️ สถาปัตยกรรมระบบ (Architecture)

```
┌────────────────────────────────────────────────────────────────────┐
│                    INPUT: PDF Document                             │
│                    (ขนาด: 1-1000 หน้า)                            │
└───────────────────────────┬────────────────────────────────────────┘
                            │
                            ▼
┌────────────────────────────────────────────────────────────────────┐
│  🔷 PHASE 1: PDF Processing & Extraction                           │
│  Service: unstuctur.py (FastAPI)                                   │
├────────────────────────────────────────────────────────────────────┤
│                                                                     │
│  Step 1.1: PDF Upload & Initialization         ⏱️  0.1-0.5 วินาที │
│  ┌─────────────────────────────────────────┐                      │
│  │ • รับไฟล์ PDF ผ่าน API endpoint         │                      │
│  │ • บันทึกไฟล์ชั่วคราว                     │                      │
│  │ • แยกหน้าที่ต้องการประมวลผล             │                      │
│  │ • สร้าง job ID และ job status           │                      │
│  └─────────────────────────────────────────┘                      │
│                                                                     │
│  Step 1.2: PDF Parsing & Layout Detection     ⏱️  0.5-2 วินาที/หน้า│
│  ┌─────────────────────────────────────────┐                      │
│  │ • PyMuPDF: แปลง PDF → text + metadata   │                      │
│  │ • pdftext: ดึง layout และ ROI           │                      │
│  │ • unstructured: แยกส่วนประกอบ            │                      │
│  │   - Text blocks                          │                      │
│  │   - Image regions                        │                      │
│  │   - Table regions                        │                      │
│  │   - Chart/Diagram regions                │                      │
│  └─────────────────────────────────────────┘                      │
│                                                                     │
│  Step 1.3: Concurrent Page Processing        ⏱️  2-8 วินาที/หน้า  │
│  ┌─────────────────────────────────────────┐                      │
│  │ 📄 Text Extraction                       │ ⏱️  0.1-0.3 วินาที  │
│  │   • ดึงข้อความพื้นฐาน                    │                      │
│  │   • จัดเรียงตาม layout                   │                      │
│  │                                           │                      │
│  │ 🔍 OCR (Dual System)                     │ ⏱️  1-4 วินาที      │
│  │   • Typhoon OCR (primary)                │   (ถ้ามีภาพที่ต้อง OCR)│
│  │   • Gemini Vision (fallback)             │                      │
│  │   • Worker pool: 20+10 concurrent        │                      │
│  │                                           │                      │
│  │ 📊 Table Detection & Conversion          │ ⏱️  0.5-2 วินาที/ตาราง│
│  │   • ตรวจหาตารางด้วย line detection       │                      │
│  │   • Crop region → image                  │                      │
│  │   • Gemini Vision → Markdown table       │                      │
│  │                                           │                      │
│  │ 📈 Chart/Graph Analysis                  │ ⏱️  1-3 วินาที/กราฟ │
│  │   • Classify image type (chart/diagram)  │                      │
│  │   • Extract structure as JSON            │                      │
│  │   • Canonicalize for embedding           │                      │
│  │                                           │                      │
│  │ 🖼️ Image Extraction & Description        │ ⏱️  0.5-2 วินาที/รูป│
│  │   • Extract images                       │                      │
│  │   • Generate descriptions (Gemini)       │                      │
│  │   • Save to filesystem                   │                      │
│  └─────────────────────────────────────────┘                      │
│                                                                     │
│  Step 1.4: Embedding Generation               ⏱️  0.3-1 วินาที/chunk│
│  ┌─────────────────────────────────────────┐                      │
│  │ • Chunk text (1000 chars, overlap 300)   │                      │
│  │ • Generate embeddings (Ollama/Fallback)  │                      │
│  │ • Batch processing (CONCURRENCY=30)      │                      │
│  └─────────────────────────────────────────┘                      │
│                                                                     │
│  Step 1.5: Vector Database Upsert            ⏱️  0.1-0.5 วินาที/point│
│  ┌─────────────────────────────────────────┐                      │
│  │ • Create Qdrant points                   │                      │
│  │ • Add metadata (source, page, type)      │                      │
│  │ • Upsert with verified=false             │                      │
│  │ • Store point IDs for verification       │                      │
│  └─────────────────────────────────────────┘                      │
│                                                                     │
│  Step 1.6: Markdown & Images Export          ⏱️  0.2-1 วินาที     │
│  ┌─────────────────────────────────────────┐                      │
│  │ • รวม markdown ทุกหน้า                   │                      │
│  │ • บันทึกเป็นไฟล์ .md                     │                      │
│  │ • บันทึกรูปภาพลง images/                 │                      │
│  │ • (Optional) Upload to S3                │ ⏱️  +1-5 วินาที     │
│  └─────────────────────────────────────────┘                      │
│                                                                     │
│  📦 OUTPUT:                                                         │
│  • markdown_content (full document)                                │
│  • image_paths (list of extracted images)                          │
│  • qdrant_point_ids (list of inserted points)                      │
│  • processing_metadata (stats, timings)                            │
│                                                                     │
│  ⏱️  รวมเวลา Phase 1: 3-10 วินาที/หน้า                            │
│     (ขึ้นกับความซับซ้อน: text-only = 2-3s, rich content = 8-10s)  │
└───────────────────────────┬────────────────────────────────────────┘
                            │
                            ▼
┌────────────────────────────────────────────────────────────────────┐
│  🔷 PHASE 2: Content Verification                                  │
│  Service: CrewAI Verification Pipeline                             │
│  (เปิดใช้งานเมื่อ VERIFICATION_ENABLED=true)                      │
├────────────────────────────────────────────────────────────────────┤
│                                                                     │
│  Step 2.1: Preparation                        ⏱️  0.5-2 วินาที    │
│  ┌─────────────────────────────────────────┐                      │
│  │ • Load original PDF                      │                      │
│  │ • Load extracted markdown                │                      │
│  │ • Convert pages to images (for compare)  │                      │
│  │ • Initialize CrewAI agents               │                      │
│  └─────────────────────────────────────────┘                      │
│                                                                     │
│  Step 2.2: Verifier Agent                    ⏱️  5-15 วินาที/หน้า │
│  (ContentVerifierTool)                                             │
│  ┌─────────────────────────────────────────┐                      │
│  │ ✓ Completeness Check                     │ ⏱️  1-2 วินาที/หน้า │
│  │   • เปรียบเทียบจำนวนคำ                   │                      │
│  │   • คำนวณ word coverage                  │                      │
│  │   • ตรวจหา missing content               │                      │
│  │   Weight: 35%                            │                      │
│  │                                           │                      │
│  │ ✓ Accuracy Check (Vision AI)             │ ⏱️  2-5 วินาที/หน้า │
│  │   • แปลงหน้า PDF → image (DPI 150)       │                      │
│  │   • ส่งภาพ + markdown → Gemini Vision    │                      │
│  │   • AI วิเคราะห์ความถูกต้อง               │                      │
│  │   • หา discrepancies                     │                      │
│  │   Weight: 35%                            │                      │
│  │                                           │                      │
│  │ ✓ Structure Check                        │ ⏱️  0.5-1 วินาที/หน้า│
│  │   • ตรวจหา headings (font > 14pt)        │                      │
│  │   • เปรียบเทียบ hierarchy                │                      │
│  │   • ตรวจสอบ document structure           │                      │
│  │   Weight: 15%                            │                      │
│  │                                           │                      │
│  │ ✓ Tables/Charts Check                    │ ⏱️  1-2 วินาที/หน้า │
│  │   • ตรวจหาเส้นตาราง (line detection)     │                      │
│  │   • ตรวจสอบ markdown table syntax        │                      │
│  │   • Match tables: original ↔ extracted   │                      │
│  │   Weight: 15%                            │                      │
│  └─────────────────────────────────────────┘                      │
│                                                                     │
│  Step 2.3: Score Calculation                 ⏱️  < 0.1 วินาที     │
│  ┌─────────────────────────────────────────┐                      │
│  │ Confidence Score =                       │                      │
│  │   (Completeness × 0.35) +                │                      │
│  │   (Accuracy × 0.35) +                    │                      │
│  │   (Structure × 0.15) +                   │                      │
│  │   (Tables × 0.15)                        │                      │
│  │                                           │                      │
│  │ Status Determination:                    │                      │
│  │ • score ≥ 0.90  → PASS                   │                      │
│  │ • score 0.70-0.89 → NEEDS_REVIEW         │                      │
│  │ • score < 0.70  → FAIL                   │                      │
│  └─────────────────────────────────────────┘                      │
│                                                                     │
│  Step 2.4: Report Generation                 ⏱️  0.1-0.5 วินาที   │
│  ┌─────────────────────────────────────────┐                      │
│  │ • สร้างรายงานละเอียด                     │                      │
│  │ • รวบรวม issues ที่พบ                    │                      │
│  │ • สร้าง suggestions                      │                      │
│  │ • บันทึก verification metadata           │                      │
│  └─────────────────────────────────────────┘                      │
│                                                                     │
│  ⏱️  รวมเวลา Phase 2: 5-20 วินาที/หน้า                            │
│     (ขึ้นกับ: text-only = 5-8s, complex = 15-20s)                 │
└───────────────────────────┬────────────────────────────────────────┘
                            │
                            ▼
┌────────────────────────────────────────────────────────────────────┐
│  🔷 PHASE 3: Decision Making & Action                              │
│  Service: Supervisor Agent (CrewAI)                                │
├────────────────────────────────────────────────────────────────────┤
│                                                                     │
│  Step 3.1: Decision Logic                    ⏱️  0.5-2 วินาที     │
│  ┌─────────────────────────────────────────┐                      │
│  │ IF Confidence Score ≥ Threshold (0.85):  │                      │
│  │   ├─→ Status: PASS ✓                     │                      │
│  │   ├─→ Action: Proceed                    │                      │
│  │   └─→ Go to Step 3.2                     │                      │
│  │                                           │                      │
│  │ ELSE IF Retry Count < Max (2):           │                      │
│  │   ├─→ Status: RETRY ⚠️                    │                      │
│  │   ├─→ Analyze issues                     │                      │
│  │   ├─→ Adjust procedure parameters        │                      │
│  │   └─→ Go back to Phase 1 (reprocess)     │ ⏱️  +full cycle     │
│  │                                           │                      │
│  │ ELSE (retries exhausted):                │                      │
│  │   ├─→ Status: ESCALATE ❌                │                      │
│  │   ├─→ Action: Human review required      │                      │
│  │   └─→ Go to Step 3.3                     │                      │
│  └─────────────────────────────────────────┘                      │
│                                                                     │
│  Step 3.2: PASS - Finalization              ⏱️  0.2-1 วินาที      │
│  ┌─────────────────────────────────────────┐                      │
│  │ • Update Qdrant: verified=true           │                      │
│  │ • Update job status: "completed_verified"│                      │
│  │ • Send success webhook notification      │                      │
│  │ • Log completion metrics                 │                      │
│  └─────────────────────────────────────────┘                      │
│                                                                     │
│  Step 3.3: FAIL/ESCALATE - Error Handling  ⏱️  0.2-1 วินาที      │
│  ┌─────────────────────────────────────────┐                      │
│  │ • Keep Qdrant: verified=false            │                      │
│  │ • Update job status: "needs_review"      │                      │
│  │ • Send notification with issues          │                      │
│  │ • Queue for manual review                │                      │
│  │ • Log error details                      │                      │
│  └─────────────────────────────────────────┘                      │
│                                                                     │
│  ⏱️  รวมเวลา Phase 3: 0.5-3 วินาที                                │
│     (ไม่รวมเวลา retry - ถ้า retry จะต้องทำ Phase 1+2 ใหม่)        │
└────────────────────────────────────────────────────────────────────┘
```

---

## ⏱️ สรุปเวลาการประมวลผล (Processing Time Summary)

### 📊 ต่อ 1 หน้า (Per Page)

| ประเภทเนื้อหา | Phase 1<br>(Processing) | Phase 2<br>(Verification) | Phase 3<br>(Decision) | **รวม** |
|---------------|------------------------|--------------------------|---------------------|---------|
| 📝 Text-only | 2-3 วินาที | 5-8 วินาที | 0.5-1 วินาที | **7.5-12 วินาที** |
| 📝 + 📊 Tables (1-2) | 4-6 วินาที | 8-12 วินาที | 0.5-1 วินาที | **12.5-19 วินาที** |
| 📝 + 🖼️ Images (2-3) | 5-7 วินาที | 10-15 วินาที | 0.5-1 วินาที | **15.5-23 วินาที** |
| 📝 + 📊 + 🖼️ + 📈 (Rich) | 8-10 วินาที | 15-20 วินาที | 1-2 วินาที | **24-32 วินาที** |

### 📚 ต่อเอกสาร (Per Document)

#### เอกสารขนาดเล็ก (5-10 หน้า)

```
• เนื้อหาเฉลี่ย: text + tables
• ประมวลผล: 60-120 วินาที (1-2 นาที)
• Verification: 50-100 วินาที (0.8-1.7 นาที)
• รวม: 110-220 วินาที (≈ 2-4 นาที)
```

#### เอกสารขนาดกลาง (20-50 หน้า)

```
• เนื้อหาเฉลี่ย: text + tables + images
• ประมวลผล: 240-500 วินาที (4-8 นาที)
• Verification: 200-400 วินาที (3-7 นาที)
• รวม: 440-900 วินาที (≈ 7-15 นาที)
```

#### เอกสารขนาดใหญ่ (100-200 หน้า)

```
• เนื้อหาเฉลี่ย: rich content (mixed)
• ประมวลผล: 1000-2000 วินาที (17-33 นาที)
• Verification: 800-1500 วินาที (13-25 นาที)
• รวม: 1800-3500 วินาที (≈ 30-60 นาที)
```

#### เอกสารขนาดใหญ่มาก (500-1000 หน้า)

```
• เนื้อหาเฉลี่ย: หนังสือ, รายงานยาว
• ประมวลผล: 2500-5000 วินาที (42-83 นาที)
• Verification: 2000-4000 วินาที (33-67 นาที)
• รวม: 4500-9000 วินาที (≈ 75-150 นาที / 1.3-2.5 ชั่วโมง)
```

### 🔄 กรณี Retry

```
IF verification FAIL และ retry_count < 2:
  ├─→ Phase 1 ใหม่: เต็มเวลาเท่าเดิม
  ├─→ Phase 2 ใหม่: เต็มเวลาเท่าเดิม
  └─→ รวม: +100% ต่อการ retry

ตัวอย่าง:
• เอกสาร 10 หน้า ใช้เวลา 3 นาที (pass ครั้งแรก)
• ถ้า fail และ retry 1 ครั้ง: 3 + 3 = 6 นาที
• ถ้า fail และ retry 2 ครั้ง: 3 + 3 + 3 = 9 นาที
```

---

## 📈 ตัวอย่างการคำนวณเวลาจริง (Real Examples)

### ตัวอย่างที่ 1: วิทยานิพนธ์ (Thesis)

```yaml
ประเภท: วิทยานิพนธ์ปริญญาโท
จำนวนหน้า: 120 หน้า
เนื้อหา:
  - Text: 100 หน้า
  - Tables: 15 ตาราง (กระจายใน 15 หน้า)
  - Figures: 30 รูป (กระจายใน 30 หน้า)
  - Charts: 10 กราฟ (กระจายใน 10 หน้า)

การคำนวณ:
  Phase 1 (Processing):
    • Text-only pages (75): 75 × 3s = 225s
    • Pages with tables (15): 15 × 5s = 75s
    • Pages with images (30): 30 × 6s = 180s
    • Pages with charts (10): 10 × 8s = 80s
    • Overhead (init, save): 20s
    └─→ รวม: 580 วินาที (≈ 9.7 นาที)

  Phase 2 (Verification):
    • Text-only pages: 75 × 6s = 450s
    • Pages with tables: 15 × 10s = 150s
    • Pages with images: 30 × 12s = 360s
    • Pages with charts: 10 × 15s = 150s
    • Overhead: 10s
    └─→ รวม: 1120 วินาที (≈ 18.7 นาที)

  Phase 3 (Decision): 2 วินาที

รวมทั้งหมด: 580 + 1120 + 2 = 1702 วินาที
            ≈ 28.4 นาที (≈ 30 นาที)

หมายเหตุ: ถ้า verification PASS ครั้งแรก
```

### ตัวอย่างที่ 2: รายงานประจำปี (Annual Report)

```yaml
ประเภท: รายงานประจำปีบริษัท
จำนวนหน้า: 50 หน้า
เนื้อหา:
  - Text: 25 หน้า
  - Tables: 20 ตาราง (15 หน้า)
  - Charts/Graphs: 15 กราฟ (10 หน้า)
  - Images: 10 รูป (10 หน้า)

การคำนวณ:
  Phase 1 (Processing):
    • Text pages (15): 15 × 3s = 45s
    • Table pages (15): 15 × 5s = 75s
    • Chart pages (10): 10 × 7s = 70s
    • Image pages (10): 10 × 6s = 60s
    • Overhead: 15s
    └─→ รวม: 265 วินาที (≈ 4.4 นาที)

  Phase 2 (Verification):
    • Text pages: 15 × 6s = 90s
    • Table pages: 15 × 10s = 150s
    • Chart pages: 10 × 13s = 130s
    • Image pages: 10 × 10s = 100s
    • Overhead: 10s
    └─→ รวม: 480 วินาที (≈ 8 นาที)

  Phase 3 (Decision): 1 วินาที

รวมทั้งหมด: 265 + 480 + 1 = 746 วินาที
            ≈ 12.4 นาที (≈ 13 นาที)
```

### ตัวอย่างที่ 3: บทความวิชาการ (Academic Paper)

```yaml
ประเภท: บทความวิชาการ
จำนวนหน้า: 8 หน้า
เนื้อหา:
  - Text: 6 หน้า (dense text)
  - Tables: 2 ตาราง (1 หน้า)
  - Figures: 3 รูป (2 หน้า)

การคำนวณ:
  Phase 1 (Processing):
    • Text pages (5): 5 × 3s = 15s
    • Table page (1): 1 × 5s = 5s
    • Figure pages (2): 2 × 6s = 12s
    • Overhead: 8s
    └─→ รวม: 40 วินาที

  Phase 2 (Verification):
    • Text pages: 5 × 6s = 30s
    • Table page: 1 × 10s = 10s
    • Figure pages: 2 × 10s = 20s
    • Overhead: 5s
    └─→ รวม: 65 วินาที

  Phase 3 (Decision): 1 วินาที

รวมทั้งหมด: 40 + 65 + 1 = 106 วินาที
            ≈ 1.8 นาที (≈ 2 นาที)
```

---

## 🚀 ปัจจัยที่ส่งผลต่อความเร็ว (Performance Factors)

### ⚡ ปัจจัยที่ทำให้เร็วขึ้น

1. **Concurrent Processing**
   ```bash
   PAGE_CONCURRENCY=30    # ประมวลผล 30 หน้าพร้อมกัน
   TYPHOON_WORKERS=20     # 20 OCR workers
   GEMINI_WORKERS=10      # 10 Vision workers
   ```
   → **ลดเวลาได้ 70-80%** เมื่อมีหลายหน้า

2. **Text-only Documents**
   - ไม่มี OCR, tables, charts
   → **เร็วที่สุด: ~2-3 วินาที/หน้า**

3. **ปิด Verification**
   ```bash
   VERIFICATION_ENABLED=false
   ```
   → **ประหยัดเวลา 40-60%**

4. **ใช้ Typhoon OCR**
   - เร็วกว่า Gemini Vision (2-3 เท่า)
   → **ประหยัด 1-2 วินาที/ภาพ**

5. **High-end Hardware**
   - CPU: 16+ cores
   - RAM: 32GB+
   - Network: Fast internet (สำหรับ API calls)
   → **เร็วขึ้น 30-50%**

### 🐌 ปัจจัยที่ทำให้ช้าลง

1. **Rich Content**
   - Tables, charts, diagrams หนาแน่น
   → **ช้าขึ้น 3-4 เท่า**

2. **Large Images / High DPI**
   ```bash
   OCR_DPI=800  # แทน 600
   ```
   → **ช้าขึ้น 50-100%**

3. **Gemini Vision API Throttling**
   - Rate limits, quota
   → **อาจช้าขึ้น 2-5 เท่า**

4. **Network Latency**
   - Slow internet, API timeouts
   → **+1-5 วินาที per API call**

5. **Verification Enabled**
   - โดยเฉพาะ Accuracy Check (Vision AI)
   → **+5-20 วินาที/หน้า**

6. **Retry Cycles**
   - แต่ละ retry = full reprocessing
   → **+100% per retry**

---

## 🎛️ การปรับแต่งประสิทธิภาพ (Performance Tuning)

### สำหรับความเร็ว (Speed-optimized)

```bash
# key.env - Speed Configuration
PAGE_CONCURRENCY=50           # เพิ่ม concurrent pages
TYPHOON_WORKERS=30            # เพิ่ม OCR workers
GEMINI_WORKERS=15             # เพิ่ม Vision workers
OCR_DPI=400                   # ลด DPI (trade-off: quality)
VERIFICATION_ENABLED=false    # ปิด verification
IMAGE_DESC_ENABLED=false      # ปิดคำอธิบายรูป
SAVE_IMAGES_ENABLED=false     # ไม่บันทึกรูป
S3_UPLOAD_ENABLED=false       # ไม่ upload S3
```

**ผลลัพธ์:**
- เอกสาร 100 หน้า: **10-15 นาที** (จาก 30 นาที)
- แต่อาจมี quality issues

### สำหรับคุณภาพ (Quality-optimized)

```bash
# key.env - Quality Configuration
PAGE_CONCURRENCY=10           # ลด concurrent (stable)
TYPHOON_WORKERS=10            # ลด workers (avoid throttling)
GEMINI_WORKERS=5              # ลด workers
OCR_DPI=800                   # เพิ่ม DPI
VERIFICATION_ENABLED=true     # เปิด verification
VERIFICATION_THRESHOLD=0.90   # เกณฑ์สูง
MAX_VERIFICATION_RETRIES=3    # retry มากขึ้น
IMAGE_DESC_ENABLED=true       # เปิดคำอธิบายรูป
IMAGE_DESC_FOR_ALL=true       # คำอธิบายครบทุกรูป
SAVE_IMAGES_ENABLED=true      # บันทึกรูป
S3_UPLOAD_ENABLED=true        # backup S3
```

**ผลลัพธ์:**
- เอกสาร 100 หน้า: **45-60 นาที** (ช้ากว่า 2-3 เท่า)
- แต่คุณภาพสูงสุด + verified

### แบบสมดุล (Balanced)

```bash
# key.env - Balanced Configuration (แนะนำ)
PAGE_CONCURRENCY=30
TYPHOON_WORKERS=20
GEMINI_WORKERS=10
OCR_DPI=600
VERIFICATION_ENABLED=true
VERIFICATION_THRESHOLD=0.85
MAX_VERIFICATION_RETRIES=2
IMAGE_DESC_ENABLED=true
IMAGE_DESC_FOR_ALL=false      # เฉพาะรูปสำคัญ
SAVE_IMAGES_ENABLED=true
S3_UPLOAD_ENABLED=false       # ตามต้องการ
```

**ผลลัพธ์:**
- เอกสาร 100 หน้า: **25-35 นาที**
- คุณภาพดี + verified + รวดเร็วพอสมควร

---

## 📊 ตารางเปรียบเทียบ Configuration Profiles

| Profile | เวลา (100 หน้า) | คุณภาพ | Verified | Use Case |
|---------|----------------|--------|----------|----------|
| **Speed** | 10-15 นาที | ⭐⭐⭐ | ❌ | Draft, Preview, Testing |
| **Balanced** | 25-35 นาที | ⭐⭐⭐⭐ | ✅ | **Production (แนะนำ)** |
| **Quality** | 45-60 นาที | ⭐⭐⭐⭐⭐ | ✅ | Critical docs, Archives |

---

## 🔄 กรณีพิเศษ: Batch Processing

### การประมวลผลหลายไฟล์พร้อมกัน

```
สถานการณ์: มีเอกสาร 10 ไฟล์ (แต่ละไฟล์ 50 หน้า)

แบบ Sequential (ทีละไฟล์):
  10 ไฟล์ × 15 นาที = 150 นาที (2.5 ชั่วโมง)

แบบ Parallel (5 ไฟล์พร้อมกัน):
  (10 / 5) × 15 นาที = 30 นาที
  
  แต่ต้องมี resources พอ:
  - RAM: 64GB+
  - CPU: 32+ cores
  - Network: High bandwidth
  - API quotas: เพียงพอ
```

**คำแนะนำ:**
- ถ้า resources จำกัด: ทำทีละ 2-3 ไฟล์
- Monitor API rate limits
- ใช้ queue system (เช่น Celery, Redis Queue)

---

## 💰 ค่าใช้จ่าย API (Approximate Costs)

### ต่อ 100 หน้า (Rich Content)

```
Gemini Vision API:
  • OCR: ~50 calls × $0.003 = $0.15
  • Table conversion: ~20 calls × $0.003 = $0.06
  • Image description: ~30 calls × $0.003 = $0.09
  • Verification (accuracy): ~100 calls × $0.003 = $0.30
  └─→ รวม: ~$0.60

Typhoon OCR API:
  • OCR: ~50 calls × $0.002 = $0.10
  └─→ รวม: ~$0.10

Ollama Embedding (self-hosted):
  • ฟรี (ใช้ server เอง)

รวมทั้งหมด: ~$0.70 ต่อ 100 หน้า (เอกสารเต็มรูปแบบ)

หมายเหตุ:
- Text-only ถูกกว่า (≈ $0.30/100 หน้า)
- ถ้าปิด verification ประหยัด 40-50%
```

---

## 📈 Monitoring & Metrics

### ตัวชี้วัดสำคัญ (Key Metrics)

```python
{
    "processing_metrics": {
        "avg_time_per_page": 5.2,        # วินาที
        "avg_time_per_doc": 312.5,       # วินาที (5.2 นาที)
        "throughput": 11.5,              # หน้า/นาที
        "ocr_success_rate": 0.95,        # 95%
        "table_extraction_rate": 0.88,   # 88%
    },
    "verification_metrics": {
        "pass_rate": 0.87,               # 87% ผ่าน
        "needs_review_rate": 0.08,       # 8% ต้องตรวจ
        "fail_rate": 0.05,               # 5% ไม่ผ่าน
        "avg_confidence_score": 0.89,
        "retry_rate": 0.12,              # 12% ต้อง retry
    },
    "api_metrics": {
        "gemini_calls": 1250,
        "typhoon_calls": 320,
        "avg_api_latency": 1.8,          # วินาที
        "api_error_rate": 0.02,          # 2%
    }
}
```

### Dashboard แนะนำ

```
┌─────────────────────────────────────────────────┐
│  📊 PDF Processing Dashboard                    │
├─────────────────────────────────────────────────┤
│                                                  │
│  Today's Stats (Last 24h):                      │
│  ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━  │
│  📄 Documents: 145                               │
│  📑 Pages: 7,234                                 │
│  ⏱️  Avg Time: 4.8s/page                         │
│  📈 Throughput: 12.5 pages/min                   │
│                                                  │
│  Verification Status:                            │
│  ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━  │
│  ✅ Pass: 126 (87%)     [████████████████████▓] │
│  ⚠️  Review: 12 (8%)     [██▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓] │
│  ❌ Fail: 7 (5%)        [█▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓] │
│                                                  │
│  Processing Time Distribution:                  │
│  ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━  │
│  P50: 4.2s/page                                 │
│  P95: 12.5s/page                                │
│  P99: 28.3s/page                                │
│                                                  │
│  API Health:                                     │
│  ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━  │
│  Gemini: ✓ OK (1.2s avg)                        │
│  Typhoon: ✓ OK (0.8s avg)                       │
│  Qdrant: ✓ OK (0.3s avg)                        │
│                                                  │
└─────────────────────────────────────────────────┘
```

---

## 🎯 Best Practices

### 1. **เริ่มต้นด้วย Balanced Configuration**
   - ทดสอบกับเอกสารตัวอย่าง
   - วัดเวลาและคุณภาพ
   - ปรับแต่งตามผลลัพธ์

### 2. **Monitor API Quotas**
   - ติดตาม Gemini API usage
   - ตั้ง alerts สำหรับ rate limits
   - มี fallback plan

### 3. **Batch Processing Strategy**
   - แบ่งงานเป็น chunks
   - Process off-peak hours
   - ใช้ queue system

### 4. **Cache & Reuse**
   - บันทึก intermediate results
   - ไม่ reprocess ซ้ำ
   - ใช้ vector DB effectively

### 5. **Scale Gradually**
   - เริ่มจาก 1-2 concurrent
   - ค่อย ๆ เพิ่ม
   - Monitor performance

---

## 🚨 Troubleshooting Common Issues

### Issue 1: "Processing ช้ามาก"

**Diagnosis:**
```bash
# ตรวจสอบ logs
tail -f logs/unstuctur.log

# หา bottleneck
grep "took.*seconds" logs/unstuctur.log | sort
```

**Solutions:**
- เพิ่ม PAGE_CONCURRENCY
- เพิ่ม WORKERS
- ลด OCR_DPI
- ปิด VERIFICATION_ENABLED (ชั่วคราว)

### Issue 2: "Verification ไม่ผ่านบ่อย"

**Diagnosis:**
```bash
# ดู verification scores
grep "SCORE:" logs/crewai.log
```

**Solutions:**
- ลด VERIFICATION_THRESHOLD (0.85 → 0.80)
- เพิ่ม OCR_DPI (600 → 800)
- ตรวจสอบ PDF quality
- ปรับ procedure parameters

### Issue 3: "API Rate Limit"

**Diagnosis:**
```bash
# ดู API errors
grep "rate.*limit" logs/*.log
```

**Solutions:**
- ลด GEMINI_WORKERS
- เพิ่ม delay ระหว่าง calls
- ใช้ Typhoon OCR มากขึ้น
- Upgrade API quota

---

## 📚 สรุป (Summary)

### ⏱️ เวลาทั่วไป (Typical Times)

| Document Size | Without Verification | With Verification |
|--------------|---------------------|-------------------|
| Small (5-10 p) | **1-2 นาที** | **2-4 นาที** |
| Medium (20-50 p) | **4-8 นาที** | **7-15 นาที** |
| Large (100-200 p) | **17-33 นาที** | **30-60 นาที** |
| Very Large (500-1000 p) | **1.3-2.5 ชั่วโมง** | **2-4 ชั่วโมง** |

### 🎯 คำแนะนำสุดท้าย

1. **สำหรับ Production**: ใช้ Balanced configuration
2. **สำหรับ Testing/Draft**: ใช้ Speed configuration
3. **สำหรับ Archive/Critical**: ใช้ Quality configuration
4. **Monitor เสมอ**: Dashboard + Alerts
5. **Scale ตามความต้องการ**: Adjust workers and concurrency

---

**Version:** 1.0.0  
**Last Updated:** 2025-10-06  
**Contact:** [Your Contact Info]

