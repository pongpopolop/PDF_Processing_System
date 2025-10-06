# ⏱️ คู่มือการคาดการณ์เวลา - Quick Reference

## 🎯 ตารางคำนวณเวลาแบบรวดเร็ว

### 📄 คำนวณต่อหน้า (Per Page Quick Calc)

```
เวลาต่อหน้า = Base Time + (Tables × 2s) + (Images × 1.5s) + (Charts × 2s)

โดย Base Time:
  • Text-only: 2s
  • With verification: +5s
```

### 📊 ตารางเร็ว (Quick Table)

| ประเภทหน้า | ไม่มี Verification | มี Verification |
|-----------|-------------------|----------------|
| 📝 Text | **2-3s** | **7-8s** |
| 📝 + 1 Table | **4-5s** | **12-14s** |
| 📝 + 2-3 Images | **5-7s** | **15-18s** |
| 📝 + Tables + Images | **8-10s** | **24-28s** |

### 📚 คำนวณต่อเอกสาร (Document Calculator)

```python
# สูตรคำนวณ
total_seconds = pages × avg_time_per_page × complexity_factor

# Complexity Factor:
complexity_factors = {
    "text_only": 1.0,
    "with_tables": 1.5,
    "with_images": 1.8,
    "rich_content": 2.5,
}

# ตัวอย่าง:
# เอกสาร 50 หน้า, มี tables + images, มี verification
total = 50 × 8 × 1.8 = 720 วินาที ≈ 12 นาที
```

---

## 🚀 ตัวอย่างการใช้งานจริง

### Case 1: วิทยานิพนธ์ 100 หน้า

```yaml
ประเภท: วิทยานิพนธ์
หน้า: 100
เนื้อหา: Text (70%) + Tables (20%) + Figures (10%)
Verification: เปิด

การคำนวณ:
  Text: 70 pages × 7s = 490s
  Tables: 20 pages × 14s = 280s  
  Figures: 10 pages × 15s = 150s
  รวม: 920s ≈ 15 นาที

ถ้า FAIL และ retry 1 ครั้ง: 15 × 2 = 30 นาที
```

### Case 2: รายงานประจำปี 50 หน้า

```yaml
ประเภท: รายงานประจำปี
หน้า: 50
เนื้อหา: Text (30%) + Tables (40%) + Charts (30%)
Verification: เปิด

การคำนวณ:
  Text: 15 pages × 7s = 105s
  Tables: 20 pages × 14s = 280s
  Charts: 15 pages × 18s = 270s
  รวม: 655s ≈ 11 นาที
```

### Case 3: บทความ 10 หน้า

```yaml
ประเภท: บทความวิชาการ
หน้า: 10
เนื้อหา: Text (80%) + Tables (10%) + Figures (10%)
Verification: เปิด

การคำนวณ:
  Text: 8 pages × 7s = 56s
  Tables: 1 page × 14s = 14s
  Figures: 1 page × 15s = 15s
  รวม: 85s ≈ 1.5 นาที
```

---

## 📊 เปรียบเทียบ Configuration

### ⚙️ 3 Profiles หลัก

| Profile | เวลา/หน้า | 100 หน้า | Use Case |
|---------|-----------|----------|----------|
| 🚀 **Speed** | 2-3s | **10-15 นาที** | Draft, Testing |
| ⚖️ **Balanced** | 7-8s | **25-35 นาที** | **Production** ⭐ |
| 💎 **Quality** | 12-15s | **45-60 นาที** | Critical, Archive |

### การตั้งค่า

```bash
# Speed Profile
VERIFICATION_ENABLED=false
PAGE_CONCURRENCY=50
OCR_DPI=400

# Balanced Profile (แนะนำ)
VERIFICATION_ENABLED=true
VERIFICATION_THRESHOLD=0.85
PAGE_CONCURRENCY=30
OCR_DPI=600

# Quality Profile
VERIFICATION_ENABLED=true
VERIFICATION_THRESHOLD=0.90
PAGE_CONCURRENCY=10
OCR_DPI=800
```

---

## 💡 เคล็ดลับประหยัดเวลา

### ✅ ทำให้เร็วขึ้น

1. **ปิด Verification** → ประหยัด **60%**
2. **เพิ่ม Concurrency** → เร็วขึ้น **2-3 เท่า**
3. **ลด OCR_DPI** (600→400) → ประหยัด **30%**
4. **ปิด Image Description** → ประหยัด **15%**
5. **ใช้ Typhoon มากขึ้น** → เร็วกว่า Gemini **2x**

### ❌ สิ่งที่ทำให้ช้า

1. **เปิด Verification** → ช้าขึ้น **150%**
2. **Rich Content (tables+charts+images)** → ช้าขึ้น **300%**
3. **เพิ่ม OCR_DPI** (600→800) → ช้าขึ้น **50%**
4. **Network Latency** → +1-5s per call
5. **Retry Cycles** → +100% per retry

---

## 🔄 Retry Impact

```
Original Time: T

IF retry 1 time:
  Total = T + T = 2T

IF retry 2 times:
  Total = T + T + T = 3T

ตัวอย่าง:
  เอกสาร 10 นาที (PASS ครั้งแรก)
  → Retry 1 ครั้ง: 20 นาที
  → Retry 2 ครั้ง: 30 นาที

แนะนำ: ตั้ง MAX_VERIFICATION_RETRIES=2
```

---

## 📈 Benchmark ตามขนาดเอกสาร

### เอกสารเล็ก (1-10 หน้า)

| Config | เวลา | คุณภาพ |
|--------|------|--------|
| Speed | **30s - 1 นาที** | ⭐⭐⭐ |
| Balanced | **1 - 2 นาที** | ⭐⭐⭐⭐ |
| Quality | **2 - 4 นาที** | ⭐⭐⭐⭐⭐ |

### เอกสารกลาง (20-50 หน้า)

| Config | เวลา | คุณภาพ |
|--------|------|--------|
| Speed | **2 - 4 นาที** | ⭐⭐⭐ |
| Balanced | **7 - 15 นาที** | ⭐⭐⭐⭐ |
| Quality | **15 - 30 นาที** | ⭐⭐⭐⭐⭐ |

### เอกสารใหญ่ (100-200 หน้า)

| Config | เวลา | คุณภาพ |
|--------|------|--------|
| Speed | **10 - 20 นาที** | ⭐⭐⭐ |
| Balanced | **30 - 60 นาที** | ⭐⭐⭐⭐ |
| Quality | **1 - 2 ชั่วโมง** | ⭐⭐⭐⭐⭐ |

### เอกสารใหญ่มาก (500-1000 หน้า)

| Config | เวลา | คุณภาพ |
|--------|------|--------|
| Speed | **40 - 80 นาที** | ⭐⭐⭐ |
| Balanced | **2 - 3 ชั่วโมง** | ⭐⭐⭐⭐ |
| Quality | **4 - 6 ชั่วโมง** | ⭐⭐⭐⭐⭐ |

---

## 🎯 คำแนะนำตามสถานการณ์

### 📝 Draft / Preview
```bash
VERIFICATION_ENABLED=false
PAGE_CONCURRENCY=50
→ เวลา: เร็วที่สุด (10-20% ของเวลาปกติ)
→ Use: ตัวอย่าง, ทดสอบ, preview
```

### 📊 Production / Daily Use
```bash
VERIFICATION_ENABLED=true
VERIFICATION_THRESHOLD=0.85
PAGE_CONCURRENCY=30
→ เวลา: ปานกลาง (baseline)
→ Use: งานประจำวัน, production ⭐
```

### 💎 Archive / Critical
```bash
VERIFICATION_ENABLED=true
VERIFICATION_THRESHOLD=0.90
PAGE_CONCURRENCY=10
MAX_VERIFICATION_RETRIES=3
→ เวลา: ช้าที่สุด (2-3x ของ baseline)
→ Use: เอกสารสำคัญ, archive
```

---

## 🧮 Calculator Tools

### Command Line Calculator

```bash
# คำนวณเวลาโดยประมาณ
python << EOF
pages = 100
avg_time = 8  # วินาที/หน้า (balanced)
total = pages * avg_time / 60
print(f"{pages} หน้า ใช้เวลาประมาณ {total:.1f} นาที")
EOF
```

### Excel Formula

```excel
=ROUNDUP(
  (จำนวนหน้า * เวลาเฉลี่ยต่อหน้า * complexity_factor) / 60,
  0
)

ตัวอย่าง:
=ROUNDUP((100 * 8 * 1.5) / 60, 0) = 20 นาที
```

---

## 📞 Quick Troubleshooting

### ช้าเกินไป?

```bash
# 1. ตรวจสอบ config
cat key.env | grep -E "CONCURRENCY|WORKERS|VERIFICATION"

# 2. เพิ่ม concurrency
export PAGE_CONCURRENCY=50
export TYPHOON_WORKERS=30

# 3. หรือปิด verification (ชั่วคราว)
export VERIFICATION_ENABLED=false
```

### API Rate Limit?

```bash
# ลด workers
export GEMINI_WORKERS=5
export TYPHOON_WORKERS=10

# หรือเพิ่ม delay
# (แก้ใน unstuctur.py)
```

### Out of Memory?

```bash
# ลด concurrency
export PAGE_CONCURRENCY=10

# หรือ process แบบ batch
# (แยกเป็นส่วน ๆ)
```

---

## 📝 สรุป Quick Facts

✅ **เอกสารปกติ 100 หน้า:** 25-35 นาที  
✅ **ต่อหน้า (มี verification):** 7-8 วินาที  
✅ **ปิด verification:** เร็วขึ้น 60%  
✅ **เพิ่ม concurrency:** เร็วขึ้น 2-3x  
✅ **Retry:** +100% per cycle  

💡 **แนะนำ:** ใช้ Balanced config สำหรับ production

---

**สร้างโดย:** PDF Processing System  
**Version:** 1.0.0  
**Last Updated:** 2025-10-06

