# 🚀 Git Setup Guide - อัพโปรเจคขึ้น Git

## 📋 ขั้นตอนการอัพขึ้น Git

### 1️⃣ เริ่มต้น Git Repository

```bash
cd /home/ai-user/work/test_craw

# สร้าง git repo ใหม่
git init

# ตรวจสอบสถานะ
git status
```

### 2️⃣ เพิ่มไฟล์ทั้งหมด

```bash
# เพิ่มไฟล์ทั้งหมด (จะไม่เพิ่มไฟล์ที่อยู่ใน .gitignore)
git add .

# ตรวจสอบว่าไฟล์อะไรถูกเพิ่ม
git status
```

### 3️⃣ Commit การเปลี่ยนแปลง

```bash
# Commit แรก
git commit -m "Initial commit: PDF Processing & Verification System v1.0.0"

# หรือ commit แบบละเอียด
git commit -m "feat: Initial release with PDF processing and verification

- Add PDF processing service (unstuctur.py)
- Add Verification system (CrewAI)
- Add Batch and Streaming verification
- Add comprehensive documentation
- Organize project structure
- Add configuration templates"
```

### 4️⃣ เชื่อมต่อกับ Remote Repository

#### Option A: GitHub

```bash
# 1. สร้าง repo ใหม่บน GitHub (https://github.com/new)
#    ชื่อ repo: test_craw หรือชื่ที่ต้องการ

# 2. เชื่อมต่อกับ remote
git remote add origin https://github.com/YOUR_USERNAME/test_craw.git

# 3. ตั้งค่า branch หลัก
git branch -M main

# 4. Push ขึ้น GitHub
git push -u origin main
```

#### Option B: GitLab

```bash
# 1. สร้าง project ใหม่บน GitLab

# 2. เชื่อมต่อกับ remote
git remote add origin https://gitlab.com/YOUR_USERNAME/test_craw.git

# 3. ตั้งค่า branch หลัก
git branch -M main

# 4. Push ขึ้น GitLab
git push -u origin main
```

#### Option C: Self-hosted Git Server

```bash
# เชื่อมต่อกับ Git server ของคุณ
git remote add origin git@your-server.com:username/test_craw.git
git branch -M main
git push -u origin main
```

---

## 🔐 ตรวจสอบไฟล์ Sensitive

### ไฟล์ที่ถูก gitignore (ปลอดภัย ✅)

```
✅ key.env              - API keys (ถูก gitignore)
✅ .env                 - Environment variables
✅ __pycache__/         - Python cache
✅ .venv/               - Virtual environment
✅ logs/                - Log files
✅ *.log                - All log files
✅ md_outputs/          - Generated markdown
✅ job_status.json      - Job status file
```

### ไฟล์ที่จะถูก commit (ปลอดภัย ✅)

```
✅ README.md
✅ CHANGELOG.md
✅ requirements.txt
✅ pyproject.toml
✅ key.env.example      - Template (ไม่มี keys จริง)
✅ .gitignore
✅ unstuctur.py
✅ docs/
✅ scripts/
✅ examples/
✅ src/
```

---

## ⚠️ สิ่งสำคัญก่อน Push

### ✅ Checklist ก่อน Push

```bash
# 1. ตรวจสอบว่า key.env ไม่ถูก commit
git status | grep key.env
# ถ้าเจอ key.env (ไม่ใช่ .example) ห้าม push!

# 2. ตรวจสอบไฟล์ที่จะถูก commit
git diff --cached --name-only

# 3. ดูเนื้อหาที่จะ commit
git diff --cached

# 4. ตรวจสอบว่าไม่มี API keys ในโค้ด
grep -r "GEMINI_API_KEY\|TYPHOON_API_KEY" --include="*.py" src/ scripts/ examples/
# ถ้าเจอ hardcoded keys ต้องลบออก!
```

---

## 📝 Git Workflow ต่อไป

### การทำงานประจำวัน

```bash
# 1. ตรวจสอบสถานะ
git status

# 2. เพิ่มไฟล์ที่แก้ไข
git add <file>
# หรือเพิ่มทั้งหมด
git add .

# 3. Commit
git commit -m "feat: add new feature"

# 4. Push
git push
```

### Commit Message Best Practices

```bash
# Format: <type>: <description>

# Types:
feat:     # Feature ใหม่
fix:      # แก้ bug
docs:     # แก้เอกสาร
style:    # แก้ format (ไม่เปลี่ยน logic)
refactor: # Refactor โค้ด
test:     # เพิ่ม tests
chore:    # อื่น ๆ (update dependencies, etc.)

# ตัวอย่าง:
git commit -m "feat: add streaming verification mode"
git commit -m "fix: resolve OCR timeout issue"
git commit -m "docs: update README with new API endpoints"
```

---

## 🌿 Branch Strategy (Optional)

### แบบง่าย (Single Branch)

```bash
# ใช้ main branch อย่างเดียว
main (production-ready)
```

### แบบ Git Flow

```bash
# สร้าง branch สำหรับพัฒนา
git checkout -b develop
git push -u origin develop

# สร้าง feature branch
git checkout -b feature/new-feature
# ... ทำงาน ...
git add .
git commit -m "feat: add new feature"
git push -u origin feature/new-feature

# Merge กลับ develop
git checkout develop
git merge feature/new-feature
git push

# Release
git checkout main
git merge develop
git push
git tag -a v1.0.0 -m "Release version 1.0.0"
git push --tags
```

---

## 🏷️ Tagging Versions

```bash
# สร้าง tag สำหรับ version
git tag -a v1.0.0 -m "Initial release v1.0.0"

# Push tags
git push --tags

# ดู tags ทั้งหมด
git tag -l

# Checkout specific version
git checkout v1.0.0
```

---

## 📦 .gitignore (อัพเดตแล้ว ✅)

ไฟล์ `.gitignore` ถูกสร้างและครอบคลุมแล้ว:

- ✅ Environment variables (key.env, .env)
- ✅ Python cache (__pycache__, *.pyc)
- ✅ Virtual environments (.venv/)
- ✅ Logs (logs/, *.log)
- ✅ Output files (md_outputs/, temp files)
- ✅ IDE files (.vscode/, .idea/)
- ✅ OS files (.DS_Store)

---

## 🔄 การ Clone โปรเจค

### สำหรับคนอื่นที่จะใช้โปรเจค

```bash
# 1. Clone repository
git clone https://github.com/YOUR_USERNAME/test_craw.git
cd test_craw

# 2. สร้าง virtual environment
python -m venv .venv
source .venv/bin/activate  # Linux/Mac
# หรือ .venv\Scripts\activate  # Windows

# 3. ติดตั้ง dependencies
pip install -r requirements.txt

# 4. Copy environment template
cp key.env.example key.env

# 5. แก้ไข key.env ใส่ API keys ของตัวเอง
nano key.env

# 6. รันโปรเจค
uvicorn unstuctur:app --reload
```

---

## 🛡️ Security Best Practices

### ✅ ควรทำ

- ใช้ `key.env.example` เป็น template (ไม่มี keys จริง)
- ใส่ `key.env` ใน `.gitignore`
- ใช้ environment variables แทน hardcode keys
- Review code ก่อน commit
- ใช้ GitHub/GitLab Secrets สำหรับ CI/CD

### ❌ ห้ามทำ

- ❌ Commit `key.env` ที่มี API keys จริง
- ❌ Hardcode API keys ในโค้ด
- ❌ Push sensitive data (passwords, tokens)
- ❌ Commit large binary files
- ❌ Force push ไป main/master branch

---

## 📚 GitHub/GitLab Features

### README Badges (Optional)

เพิ่มใน README.md:

```markdown
[![Python](https://img.shields.io/badge/Python-3.10+-blue.svg)](https://www.python.org/downloads/)
[![License](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Stars](https://img.shields.io/github/stars/YOUR_USERNAME/test_craw)](https://github.com/YOUR_USERNAME/test_craw)
```

### GitHub Actions (CI/CD)

สร้าง `.github/workflows/test.yml`:

```yaml
name: Tests
on: [push, pull_request]
jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v2
      - uses: actions/setup-python@v2
        with:
          python-version: '3.10'
      - run: pip install -r requirements.txt
      - run: python scripts/test_verification.py
```

---

## 🎯 Quick Commands

```bash
# Setup Git (First Time)
git init
git add .
git commit -m "Initial commit"
git remote add origin <your-repo-url>
git push -u origin main

# Daily Workflow
git status                    # ดูสถานะ
git add .                     # เพิ่มไฟล์ทั้งหมด
git commit -m "message"       # Commit
git push                      # Push

# Useful Commands
git log --oneline             # ดู history
git diff                      # ดูการเปลี่ยนแปลง
git reset --hard HEAD         # ยกเลิกการเปลี่ยนแปลงทั้งหมด
git clean -fd                 # ลบไฟล์ที่ไม่ได้ track

# Branch Management
git branch                    # ดู branches
git checkout -b new-branch    # สร้าง branch ใหม่
git merge branch-name         # Merge branch

# Remote Management
git remote -v                 # ดู remote repositories
git fetch                     # ดึงข้อมูลจาก remote
git pull                      # Pull + Merge
```

---

## 🆘 Troubleshooting

### ปัญหา: key.env ถูก commit ไปแล้ว!

```bash
# ลบออกจาก git (แต่เก็บไฟล์ไว้)
git rm --cached key.env
git commit -m "Remove sensitive file"

# ตรวจสอบว่าอยู่ใน .gitignore
echo "key.env" >> .gitignore
git add .gitignore
git commit -m "Update .gitignore"

# ถ้า push ไปแล้ว ต้อง:
# 1. Rotate API keys ทั้งหมด (สร้าง keys ใหม่)
# 2. ลบ git history (git filter-branch หรือ BFG Repo-Cleaner)
```

### ปัญหา: Push ไม่ได้

```bash
# ลอง pull ก่อน
git pull --rebase origin main

# แก้ conflicts (ถ้ามี)
# จากนั้น
git push
```

### ปัญหา: ลืม commit message

```bash
# แก้ commit message ล่าสุด
git commit --amend -m "New message"

# ถ้า push ไปแล้ว
git push --force-with-lease
```

---

## ✅ Final Checklist

- [ ] Git repo ถูกสร้างแล้ว (`git init`)
- [ ] `.gitignore` ครอบคลุมไฟล์ sensitive
- [ ] `key.env` ไม่ถูก commit
- [ ] `key.env.example` มี template ที่ดี
- [ ] README.md ครบถ้วน
- [ ] Commit message มีความหมาย
- [ ] ตรวจสอบไม่มี API keys ใน code
- [ ] Remote repository พร้อมแล้ว
- [ ] Push สำเร็จ

---

**พร้อมอัพขึ้น Git แล้วครับ! 🚀**

มีคำถามหรือต้องการความช่วยเหลือเพิ่มเติม ถามได้เลยครับ!

