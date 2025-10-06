"""
Verification Pipeline - เชื่อมต่อระหว่าง unstuctur.py และ CrewAI Verification Agents
ออกแบบมาเพื่อตรวจสอบความถูกต้องและครบถ้วนของเนื้อหาที่ดึงออกมาจาก PDF
"""

import os
import asyncio
import json
import logging
from typing import Dict, Any, List, Optional, Tuple
from datetime import datetime
from pathlib import Path
import aiohttp
import fitz  # PyMuPDF
from dataclasses import dataclass, asdict

from dotenv import load_dotenv

# โหลด environment variables
load_dotenv(dotenv_path='key.env')

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


@dataclass
class VerificationRequest:
    """ข้อมูลที่ส่งไปให้ CrewAI Verifier"""
    job_id: str
    file_name: str
    file_path: str  # path to original PDF
    collection_name: str
    
    # ข้อมูลที่ดึงได้จาก unstuctur.py
    extracted_markdown: str
    extracted_images: List[str]  # paths to extracted images
    page_count: int
    pages_processed: List[int]
    
    # Metadata
    qdrant_point_ids: List[str]  # IDs ของ points ที่ upsert ไปแล้ว
    processing_metadata: Dict[str, Any]
    
    # สำหรับเปรียบเทียบ
    original_pdf_pages: Optional[List[bytes]] = None  # แต่ละหน้าเป็น image bytes
    verification_threshold: float = 0.85
    retry_count: int = 0
    max_retries: int = 2


@dataclass
class VerificationResult:
    """ผลลัพธ์จาก CrewAI Verifier"""
    job_id: str
    status: str  # "PASS" | "FAIL" | "NEEDS_REVIEW"
    confidence_score: float  # 0.0 - 1.0
    
    # รายละเอียดการตรวจสอบ
    completeness_score: float
    accuracy_score: float
    structure_score: float
    table_chart_score: float
    
    # Issues found (if any)
    issues: List[Dict[str, Any]]
    suggestions: List[str]
    
    # Agent outputs
    verifier_report: str
    supervisor_decision: str
    
    # Metadata
    verified_at: str
    processing_time_seconds: float


class VerificationPipeline:
    """
    Pipeline สำหรับการตรวจสอบผลลัพธ์จาก PDF processing
    ทำงานร่วมกับ CrewAI agents
    """
    
    def __init__(self, crewai_api_url: Optional[str] = None):
        """
        Args:
            crewai_api_url: URL ของ CrewAI API endpoint (ถ้ารันแยก service)
                           ถ้าเป็น None จะใช้ local import
        """
        self.crewai_api_url = crewai_api_url
        self.use_api = crewai_api_url is not None
        
        if not self.use_api:
            # Import local CrewAI
            try:
                import sys
                sys.path.insert(0, '/home/ai-user/work/test_craw/src')
                from test_craw.crew import TestCraw
                self.crew_class = TestCraw
                logger.info("✓ Loaded CrewAI from local import")
            except Exception as e:
                logger.error(f"Failed to import CrewAI: {e}")
                raise
    
    async def verify_extraction(
        self, 
        request: VerificationRequest
    ) -> VerificationResult:
        """
        ตรวจสอบความถูกต้องของการดึงข้อมูล
        
        Args:
            request: ข้อมูลที่ต้องการตรวจสอบ
            
        Returns:
            VerificationResult พร้อมคะแนนและรายละเอียด
        """
        start_time = datetime.now()
        logger.info(f"🔍 Starting verification for job: {request.job_id}")
        
        # เตรียมข้อมูลสำหรับ comparison
        if not request.original_pdf_pages:
            request.original_pdf_pages = await self._extract_pdf_pages_as_images(
                request.file_path,
                request.pages_processed
            )
        
        # เรียก CrewAI Verification
        if self.use_api:
            result = await self._verify_via_api(request)
        else:
            result = await self._verify_via_local(request)
        
        # คำนวณเวลา
        processing_time = (datetime.now() - start_time).total_seconds()
        result.processing_time_seconds = processing_time
        
        logger.info(f"✓ Verification completed: {result.status} (score: {result.confidence_score:.2f})")
        
        return result
    
    async def _verify_via_local(self, request: VerificationRequest) -> VerificationResult:
        """ใช้ CrewAI แบบ local import"""
        
        # สร้าง inputs สำหรับ CrewAI
        crew_inputs = {
            "job_id": request.job_id,
            "file_name": request.file_name,
            "pdf_path": request.file_path,
            "markdown_content": request.extracted_markdown,
            "image_paths": request.extracted_images,
            "page_count": request.page_count,
            "pages_processed": request.pages_processed,
            "verification_threshold": request.verification_threshold,
            "max_retries": request.max_retries,
            "retry_count": request.retry_count,
            "procedure_key": f"{request.collection_name}_{Path(request.file_name).stem}",
        }
        
        # รัน CrewAI
        try:
            crew_instance = self.crew_class()
            crew = crew_instance.crew()
            
            # Kickoff the crew (เฉพาะ verification + supervisor tasks)
            logger.info("🚀 Kicking off CrewAI verification crew...")
            result = await asyncio.to_thread(
                crew.kickoff,
                inputs=crew_inputs
            )
            
            # Parse ผลลัพธ์จาก CrewAI
            verification_result = self._parse_crew_result(result, request.job_id)
            
            return verification_result
            
        except Exception as e:
            logger.error(f"CrewAI verification failed: {e}", exc_info=True)
            
            # Return FAIL result
            return VerificationResult(
                job_id=request.job_id,
                status="FAIL",
                confidence_score=0.0,
                completeness_score=0.0,
                accuracy_score=0.0,
                structure_score=0.0,
                table_chart_score=0.0,
                issues=[{"error": str(e)}],
                suggestions=["Manual review required due to verification error"],
                verifier_report=f"Error: {e}",
                supervisor_decision="ESCALATE",
                verified_at=datetime.now().isoformat(),
                processing_time_seconds=0.0
            )
    
    async def _verify_via_api(self, request: VerificationRequest) -> VerificationResult:
        """ใช้ CrewAI ผ่าน API endpoint (ถ้ารันแยก service)"""
        
        payload = {
            "request": asdict(request)
        }
        
        async with aiohttp.ClientSession() as session:
            async with session.post(
                f"{self.crewai_api_url}/verify",
                json=payload,
                timeout=aiohttp.ClientTimeout(total=600)
            ) as response:
                if response.status != 200:
                    raise Exception(f"API returned status {response.status}")
                
                result_data = await response.json()
                return VerificationResult(**result_data)
    
    def _parse_crew_result(self, crew_result: Any, job_id: str) -> VerificationResult:
        """
        แปลงผลลัพธ์จาก CrewAI เป็น VerificationResult
        
        ตัวอย่าง output จาก CrewAI:
        - verifier_report: "PASS\nSCORE: 0.92\n..."
        - supervisor_decision: "Proceed with verified data"
        """
        
        # Extract text จาก crew result
        if hasattr(crew_result, 'tasks_output'):
            # ดึง output จากแต่ละ task
            outputs = crew_result.tasks_output
            verifier_output = None
            supervisor_output = None
            
            for task_output in outputs:
                if 'verification' in str(task_output.description).lower():
                    verifier_output = task_output.raw
                elif 'supervisor' in str(task_output.description).lower():
                    supervisor_output = task_output.raw
        else:
            verifier_output = str(crew_result)
            supervisor_output = ""
        
        # Parse verification report
        status = "FAIL"
        confidence_score = 0.0
        
        if verifier_output:
            # หา PASS/FAIL
            if "PASS" in verifier_output.upper():
                status = "PASS"
            elif "NEEDS_REVIEW" in verifier_output.upper():
                status = "NEEDS_REVIEW"
            
            # หา SCORE
            for line in verifier_output.split('\n'):
                if line.strip().startswith("SCORE:"):
                    try:
                        confidence_score = float(line.split("SCORE:")[1].strip())
                    except:
                        pass
        
        # Parse sub-scores (ถ้ามี)
        # Format: "Completeness: 0.95, Accuracy: 0.90, Structure: 0.88, Tables/Charts: 0.85"
        completeness_score = confidence_score
        accuracy_score = confidence_score
        structure_score = confidence_score
        table_chart_score = confidence_score
        
        # Extract issues
        issues = []
        suggestions = []
        
        if verifier_output and "ISSUES:" in verifier_output.upper():
            # Parse issues section
            pass  # TODO: implement detailed parsing
        
        return VerificationResult(
            job_id=job_id,
            status=status,
            confidence_score=confidence_score,
            completeness_score=completeness_score,
            accuracy_score=accuracy_score,
            structure_score=structure_score,
            table_chart_score=table_chart_score,
            issues=issues,
            suggestions=suggestions,
            verifier_report=verifier_output or "",
            supervisor_decision=supervisor_output or "",
            verified_at=datetime.now().isoformat(),
            processing_time_seconds=0.0
        )
    
    async def _extract_pdf_pages_as_images(
        self, 
        pdf_path: str, 
        page_numbers: List[int]
    ) -> List[bytes]:
        """
        แปลงหน้า PDF เป็นรูปภาพสำหรับการเปรียบเทียบ
        
        Returns:
            List of image bytes (PNG format)
        """
        
        def _sync_extract():
            doc = fitz.open(pdf_path)
            images = []
            for page_num in page_numbers:
                if page_num < len(doc):
                    page = doc[page_num]
                    pix = page.get_pixmap(dpi=150)
                    img_bytes = pix.tobytes("png")
                    images.append(img_bytes)
            doc.close()
            return images
        
        return await asyncio.to_thread(_sync_extract)


async def update_qdrant_verification_status(
    collection_name: str,
    point_ids: List[str],
    verified: bool,
    confidence_score: float,
    verification_metadata: Dict[str, Any]
):
    """
    อัปเดตสถานะการตรวจสอบใน Qdrant
    
    Args:
        collection_name: ชื่อ collection
        point_ids: IDs ของ points ที่ต้องการอัปเดต
        verified: สถานะการตรวจสอบ
        confidence_score: คะแนนความมั่นใจ
        verification_metadata: ข้อมูลเพิ่มเติม
    """
    from qdrant_client import QdrantClient
    
    qdrant_url = os.getenv("QDRANT_URL")
    qdrant_api_key = os.getenv("QDRANT_API_KEY")
    
    client = QdrantClient(url=qdrant_url, api_key=qdrant_api_key, prefer_grpc=False, timeout=60)
    
    # Prepare payload
    payload_update = {
        "verified": verified,
        "verification_score": confidence_score,
        "verified_at": datetime.now().isoformat(),
        **verification_metadata
    }
    
    # อัปเดตแต่ละ point
    for point_id in point_ids:
        await asyncio.to_thread(
            client.set_payload,
            collection_name=collection_name,
            payload=payload_update,
            points=[point_id]
        )
    
    logger.info(f"✓ Updated {len(point_ids)} points in Qdrant with verification status")


# ======================================================================
# Integration Functions - เรียกใช้จาก unstuctur.py
# ======================================================================

async def run_verification_pipeline(
    job_id: str,
    file_name: str,
    file_path: str,
    collection_name: str,
    extracted_markdown: str,
    extracted_images: List[str],
    page_count: int,
    pages_processed: List[int],
    qdrant_point_ids: List[str],
    processing_metadata: Dict[str, Any],
    verification_threshold: float = 0.85,
    retry_count: int = 0,
) -> VerificationResult:
    """
    ฟังก์ชันหลักสำหรับรัน verification pipeline
    เรียกใช้จาก unstuctur.py หลังจาก process_pdf_in_background เสร็จ
    
    Returns:
        VerificationResult พร้อมสถานะและคะแนน
    """
    
    # สร้าง request
    request = VerificationRequest(
        job_id=job_id,
        file_name=file_name,
        file_path=file_path,
        collection_name=collection_name,
        extracted_markdown=extracted_markdown,
        extracted_images=extracted_images,
        page_count=page_count,
        pages_processed=pages_processed,
        qdrant_point_ids=qdrant_point_ids,
        processing_metadata=processing_metadata,
        verification_threshold=verification_threshold,
        retry_count=retry_count,
    )
    
    # รัน verification
    pipeline = VerificationPipeline()
    result = await pipeline.verify_extraction(request)
    
    # อัปเดต Qdrant ตามผลลัพธ์
    verified = result.status == "PASS"
    verification_metadata = {
        "verification_status": result.status,
        "issues_count": len(result.issues),
        "completeness_score": result.completeness_score,
        "accuracy_score": result.accuracy_score,
    }
    
    await update_qdrant_verification_status(
        collection_name=collection_name,
        point_ids=qdrant_point_ids,
        verified=verified,
        confidence_score=result.confidence_score,
        verification_metadata=verification_metadata
    )
    
    return result


# ======================================================================
# CLI สำหรับทดสอบ
# ======================================================================

async def main():
    """ทดสอบ verification pipeline"""
    
    # ตัวอย่างการใช้งาน
    test_request = VerificationRequest(
        job_id="test_001",
        file_name="sample.pdf",
        file_path="./sample.pdf",
        collection_name="test_collection",
        extracted_markdown="# Sample Document\n\nThis is a test.",
        extracted_images=["./image1.png", "./image2.png"],
        page_count=10,
        pages_processed=[0, 1, 2, 3, 4],
        qdrant_point_ids=["point_1", "point_2"],
        processing_metadata={},
        verification_threshold=0.85,
    )
    
    pipeline = VerificationPipeline()
    result = await pipeline.verify_extraction(test_request)
    
    print("\n" + "="*60)
    print("VERIFICATION RESULT")
    print("="*60)
    print(f"Status: {result.status}")
    print(f"Confidence Score: {result.confidence_score:.2f}")
    print(f"Completeness: {result.completeness_score:.2f}")
    print(f"Accuracy: {result.accuracy_score:.2f}")
    print(f"Issues: {len(result.issues)}")
    print(f"Processing Time: {result.processing_time_seconds:.2f}s")
    print("="*60)


if __name__ == "__main__":
    asyncio.run(main())

