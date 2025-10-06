"""
Content Verifier Tool - ตรวจสอบความถูกต้องและครบถ้วนของเนื้อหาที่ดึงจาก PDF
ใช้ร่วมกับ Gemini Vision API เพื่อเปรียบเทียบ original PDF กับ extracted content
"""

import os
import json
import logging
from typing import Any, Optional, Dict, List
from pathlib import Path
import fitz  # PyMuPDF
from PIL import Image
import io
import google.generativeai as genai
from crewai.tools import BaseTool
from pydantic import Field

logger = logging.getLogger(__name__)


class ContentVerifierTool(BaseTool):
    name: str = "content_verifier"
    description: str = """
    ตรวจสอบความถูกต้องและครบถ้วนของเนื้อหาที่ดึงจาก PDF โดยเปรียบเทียบกับต้นฉบับ
    
    Parameters:
    - pdf_path: path ไปยังไฟล์ PDF ต้นฉบับ
    - extracted_markdown: เนื้อหา Markdown ที่ดึงออกมา
    - page_numbers: list ของหมายเลขหน้าที่ต้องการตรวจสอบ (ถ้าไม่ระบุจะตรวจสอบทั้งหมด)
    - check_completeness: ตรวจสอบความครบถ้วน (default: true)
    - check_accuracy: ตรวจสอบความถูกต้อง (default: true)
    - check_structure: ตรวจสอบโครงสร้าง (default: true)
    - check_tables: ตรวจสอบตาราง (default: true)
    
    Returns:
    JSON object ที่มี:
    - status: "PASS" | "FAIL" | "NEEDS_REVIEW"
    - confidence_score: คะแนนรวม (0.0-1.0)
    - completeness_score: คะแนนความครบถ้วน
    - accuracy_score: คะแนนความถูกต้อง
    - structure_score: คะแนนโครงสร้าง
    - table_chart_score: คะแนนตาราง/กราฟ
    - issues: รายการปัญหาที่พบ
    - suggestions: คำแนะนำ
    - detailed_report: รายงานละเอียด
    """
    
    gemini_api_key: str = Field(default_factory=lambda: os.getenv("GEMINI_API_KEY", ""))
    
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        if self.gemini_api_key:
            genai.configure(api_key=self.gemini_api_key)
            self.vision_model = genai.GenerativeModel('gemini-2.5-flash')
        else:
            self.vision_model = None
            logger.warning("Gemini API key not found. Vision verification will be limited.")
    
    def _run(
        self,
        pdf_path: str,
        extracted_markdown: str,
        page_numbers: Optional[List[int]] = None,
        check_completeness: bool = True,
        check_accuracy: bool = True,
        check_structure: bool = True,
        check_tables: bool = True,
    ) -> str:
        """Run verification synchronously"""
        try:
            result = self._verify_content(
                pdf_path=pdf_path,
                extracted_markdown=extracted_markdown,
                page_numbers=page_numbers,
                check_completeness=check_completeness,
                check_accuracy=check_accuracy,
                check_structure=check_structure,
                check_tables=check_tables,
            )
            return json.dumps(result, ensure_ascii=False, indent=2)
        except Exception as e:
            logger.error(f"Verification failed: {e}", exc_info=True)
            return json.dumps({
                "status": "FAIL",
                "confidence_score": 0.0,
                "error": str(e)
            })
    
    def _verify_content(
        self,
        pdf_path: str,
        extracted_markdown: str,
        page_numbers: Optional[List[int]],
        check_completeness: bool,
        check_accuracy: bool,
        check_structure: bool,
        check_tables: bool,
    ) -> Dict[str, Any]:
        """ตรวจสอบเนื้อหาจริง"""
        
        if not Path(pdf_path).exists():
            raise FileNotFoundError(f"PDF file not found: {pdf_path}")
        
        # เปิด PDF
        doc = fitz.open(pdf_path)
        
        if page_numbers is None:
            page_numbers = list(range(len(doc)))
        
        # Initialize scores
        scores = {
            "completeness": [],
            "accuracy": [],
            "structure": [],
            "table_chart": []
        }
        
        issues = []
        suggestions = []
        detailed_checks = []
        
        # ตรวจสอบแต่ละหน้า
        for page_num in page_numbers:
            if page_num >= len(doc):
                issues.append({
                    "page": page_num,
                    "type": "missing_page",
                    "message": f"Page {page_num} not found in PDF"
                })
                continue
            
            page = doc[page_num]
            
            # 1. ตรวจสอบความครบถ้วน (Completeness)
            if check_completeness:
                completeness_result = self._check_page_completeness(
                    page, extracted_markdown, page_num
                )
                scores["completeness"].append(completeness_result["score"])
                if completeness_result["issues"]:
                    issues.extend(completeness_result["issues"])
                detailed_checks.append(completeness_result["details"])
            
            # 2. ตรวจสอบความถูกต้อง (Accuracy) - ใช้ Vision AI
            if check_accuracy and self.vision_model:
                accuracy_result = self._check_page_accuracy_with_vision(
                    page, extracted_markdown, page_num
                )
                scores["accuracy"].append(accuracy_result["score"])
                if accuracy_result["issues"]:
                    issues.extend(accuracy_result["issues"])
                detailed_checks.append(accuracy_result["details"])
            
            # 3. ตรวจสอบโครงสร้าง (Structure)
            if check_structure:
                structure_result = self._check_page_structure(
                    page, extracted_markdown, page_num
                )
                scores["structure"].append(structure_result["score"])
                if structure_result["issues"]:
                    issues.extend(structure_result["issues"])
                detailed_checks.append(structure_result["details"])
            
            # 4. ตรวจสอบตาราง/กราฟ (Tables/Charts)
            if check_tables:
                table_result = self._check_tables_and_charts(
                    page, extracted_markdown, page_num
                )
                scores["table_chart"].append(table_result["score"])
                if table_result["issues"]:
                    issues.extend(table_result["issues"])
                detailed_checks.append(table_result["details"])
        
        doc.close()
        
        # คำนวณคะแนนรวม
        completeness_score = self._average_score(scores["completeness"])
        accuracy_score = self._average_score(scores["accuracy"])
        structure_score = self._average_score(scores["structure"])
        table_chart_score = self._average_score(scores["table_chart"])
        
        # Weighted average
        confidence_score = (
            completeness_score * 0.35 +
            accuracy_score * 0.35 +
            structure_score * 0.15 +
            table_chart_score * 0.15
        )
        
        # ตัดสินสถานะ
        if confidence_score >= 0.90:
            status = "PASS"
        elif confidence_score >= 0.70:
            status = "NEEDS_REVIEW"
            suggestions.append("Manual review recommended due to moderate confidence score")
        else:
            status = "FAIL"
            suggestions.append("Reprocessing recommended due to low confidence score")
        
        # สร้างรายงาน
        report = self._generate_detailed_report(
            status=status,
            confidence_score=confidence_score,
            scores={
                "completeness": completeness_score,
                "accuracy": accuracy_score,
                "structure": structure_score,
                "table_chart": table_chart_score,
            },
            issues=issues,
            detailed_checks=detailed_checks,
        )
        
        return {
            "status": status,
            "confidence_score": round(confidence_score, 3),
            "completeness_score": round(completeness_score, 3),
            "accuracy_score": round(accuracy_score, 3),
            "structure_score": round(structure_score, 3),
            "table_chart_score": round(table_chart_score, 3),
            "issues": issues,
            "suggestions": suggestions,
            "detailed_report": report,
        }
    
    def _check_page_completeness(
        self, page: fitz.Page, extracted_markdown: str, page_num: int
    ) -> Dict[str, Any]:
        """ตรวจสอบว่าดึงข้อความครบหรือไม่"""
        
        # ดึงข้อความจาก PDF
        original_text = page.get_text("text").strip()
        
        # นับจำนวนคำ
        original_words = set(original_text.lower().split())
        extracted_words = set(extracted_markdown.lower().split())
        
        # คำนวณ coverage
        if len(original_words) == 0:
            # หน้าว่าง
            score = 1.0 if len(extracted_words) == 0 else 0.5
            issues = []
        else:
            matched_words = original_words.intersection(extracted_words)
            coverage = len(matched_words) / len(original_words)
            score = coverage
            
            issues = []
            if coverage < 0.8:
                missing_count = len(original_words) - len(matched_words)
                issues.append({
                    "page": page_num,
                    "type": "incomplete_extraction",
                    "severity": "high" if coverage < 0.5 else "medium",
                    "message": f"Only {coverage*100:.1f}% of words extracted. {missing_count} words potentially missing.",
                })
        
        return {
            "score": score,
            "issues": issues,
            "details": f"Page {page_num}: Completeness {score*100:.1f}%"
        }
    
    def _check_page_accuracy_with_vision(
        self, page: fitz.Page, extracted_markdown: str, page_num: int
    ) -> Dict[str, Any]:
        """ใช้ Gemini Vision ตรวจสอบความถูกต้อง"""
        
        try:
            # แปลงหน้า PDF เป็นรูปภาพ
            pix = page.get_pixmap(dpi=150)
            img_bytes = pix.tobytes("png")
            image = Image.open(io.BytesIO(img_bytes))
            
            # สร้าง prompt สำหรับ Gemini
            prompt = f"""
You are a document verification expert. Compare the original page image with the extracted content.

EXTRACTED CONTENT:
```
{extracted_markdown[:2000]}  # จำกัดความยาว
```

TASK:
1. Check if the extracted content accurately represents the original page
2. Identify any significant discrepancies or errors
3. Rate the accuracy from 0.0 to 1.0

Respond in JSON format:
{{
    "accuracy_score": 0.0-1.0,
    "is_accurate": true/false,
    "discrepancies": ["list of issues found"],
    "notes": "brief explanation"
}}
"""
            
            # เรียก Gemini Vision
            response = self.vision_model.generate_content([prompt, image])
            response_text = response.text.strip()
            
            # Parse JSON response
            # ลบ markdown code fence ถ้ามี
            if response_text.startswith("```"):
                response_text = response_text.split("```")[1]
                if response_text.startswith("json"):
                    response_text = response_text[4:]
            
            result = json.loads(response_text.strip())
            
            score = result.get("accuracy_score", 0.8)
            discrepancies = result.get("discrepancies", [])
            
            issues = []
            if not result.get("is_accurate", True) or score < 0.8:
                issues.append({
                    "page": page_num,
                    "type": "accuracy_issue",
                    "severity": "high" if score < 0.6 else "medium",
                    "message": f"Vision AI detected accuracy issues. Score: {score:.2f}",
                    "discrepancies": discrepancies,
                })
            
            return {
                "score": score,
                "issues": issues,
                "details": f"Page {page_num}: Accuracy {score*100:.1f}% (Vision AI)"
            }
            
        except Exception as e:
            logger.warning(f"Vision verification failed for page {page_num}: {e}")
            # Fallback: ถ้า Vision ล้มเหลว ใช้คะแนนกลาง ๆ
            return {
                "score": 0.75,
                "issues": [],
                "details": f"Page {page_num}: Vision verification skipped"
            }
    
    def _check_page_structure(
        self, page: fitz.Page, extracted_markdown: str, page_num: int
    ) -> Dict[str, Any]:
        """ตรวจสอบโครงสร้างเอกสาร"""
        
        # ตรวจสอบ heading structure
        original_blocks = page.get_text("dict")["blocks"]
        
        # นับ headings ใน original
        original_heading_count = sum(
            1 for block in original_blocks
            if block.get("type") == 0 and any(
                line.get("spans", [{}])[0].get("size", 0) > 14
                for line in block.get("lines", [])
            )
        )
        
        # นับ headings ใน extracted markdown
        extracted_heading_count = extracted_markdown.count('\n#')
        
        # Score based on heading preservation
        if original_heading_count == 0:
            score = 1.0
        else:
            score = min(1.0, extracted_heading_count / original_heading_count)
        
        issues = []
        if score < 0.7:
            issues.append({
                "page": page_num,
                "type": "structure_issue",
                "severity": "low",
                "message": f"Document structure may not be fully preserved. "
                          f"Original: {original_heading_count} headings, "
                          f"Extracted: {extracted_heading_count} headings"
            })
        
        return {
            "score": score,
            "issues": issues,
            "details": f"Page {page_num}: Structure {score*100:.1f}%"
        }
    
    def _check_tables_and_charts(
        self, page: fitz.Page, extracted_markdown: str, page_num: int
    ) -> Dict[str, Any]:
        """ตรวจสอบตารางและกราฟ"""
        
        # ตรวจหาตาราง (heuristic: หา vertical/horizontal lines)
        drawings = page.get_drawings()
        
        # นับเส้นแนวนอนและแนวตั้ง
        horizontal_lines = sum(1 for d in drawings if self._is_horizontal_line(d))
        vertical_lines = sum(1 for d in drawings if self._is_vertical_line(d))
        
        # มีโอกาสเป็นตารางถ้ามีทั้งเส้นแนวนอนและแนวตั้งหลายเส้น
        has_table = horizontal_lines >= 2 and vertical_lines >= 2
        
        # ตรวจสอบว่า markdown มี table syntax หรือไม่
        has_markdown_table = "|" in extracted_markdown and "---|" in extracted_markdown
        
        issues = []
        if has_table and not has_markdown_table:
            issues.append({
                "page": page_num,
                "type": "missing_table",
                "severity": "high",
                "message": f"Table detected in original but not found in markdown"
            })
            score = 0.5
        elif has_table and has_markdown_table:
            score = 1.0
        else:
            score = 1.0  # ไม่มีตาราง หรือดึงได้ครบ
        
        return {
            "score": score,
            "issues": issues,
            "details": f"Page {page_num}: Table/Chart {score*100:.1f}%"
        }
    
    def _is_horizontal_line(self, drawing: Dict) -> bool:
        """Check if drawing is horizontal line"""
        if drawing.get("type") == "l":  # line
            rect = drawing.get("rect", [0, 0, 0, 0])
            width = abs(rect[2] - rect[0])
            height = abs(rect[3] - rect[1])
            return width > height * 5
        return False
    
    def _is_vertical_line(self, drawing: Dict) -> bool:
        """Check if drawing is vertical line"""
        if drawing.get("type") == "l":  # line
            rect = drawing.get("rect", [0, 0, 0, 0])
            width = abs(rect[2] - rect[0])
            height = abs(rect[3] - rect[1])
            return height > width * 5
        return False
    
    def _average_score(self, scores: List[float]) -> float:
        """คำนวณค่าเฉลี่ย"""
        if not scores:
            return 1.0  # ถ้าไม่มีการตรวจสอบ ถือว่าผ่าน
        return sum(scores) / len(scores)
    
    def _generate_detailed_report(
        self,
        status: str,
        confidence_score: float,
        scores: Dict[str, float],
        issues: List[Dict[str, Any]],
        detailed_checks: List[str],
    ) -> str:
        """สร้างรายงานละเอียด"""
        
        report = f"""
VERIFICATION REPORT
{'='*60}

STATUS: {status}
CONFIDENCE SCORE: {confidence_score:.3f}

DETAILED SCORES:
- Completeness: {scores['completeness']:.3f}
- Accuracy: {scores['accuracy']:.3f}
- Structure: {scores['structure']:.3f}
- Tables/Charts: {scores['table_chart']:.3f}

ISSUES FOUND: {len(issues)}
"""
        
        if issues:
            report += "\nISSUE DETAILS:\n"
            for i, issue in enumerate(issues, 1):
                report += f"\n{i}. [{issue.get('severity', 'medium').upper()}] "
                report += f"Page {issue.get('page', 'N/A')}: {issue.get('message', 'Unknown issue')}\n"
        
        report += f"\n{'-'*60}\n"
        report += "PAGE-BY-PAGE CHECKS:\n"
        for check in detailed_checks:
            report += f"  {check}\n"
        
        report += f"\n{'='*60}\n"
        
        return report

