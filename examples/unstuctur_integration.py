"""
Integration code for unstuctur.py + CrewAI Verification Pipeline
เพิ่มฟังก์ชันนี้เข้าไปใน unstuctur.py เพื่อเปิดใช้งาน verification
"""

import os
import asyncio
import logging
from typing import Dict, Any, List, Optional
from datetime import datetime

logger = logging.getLogger(__name__)


# ======================================================================
# เพิ่มใน unstuctur.py (ประมาณบรรทัด 100)
# ======================================================================

# Verification Settings
VERIFICATION_ENABLED = os.getenv("VERIFICATION_ENABLED", "false").lower() in ("1", "true", "yes")
VERIFICATION_THRESHOLD = float(os.getenv("VERIFICATION_THRESHOLD", "0.85"))
MAX_VERIFICATION_RETRIES = int(os.getenv("MAX_VERIFICATION_RETRIES", "2"))
VERIFICATION_TIMEOUT = int(os.getenv("VERIFICATION_TIMEOUT", "300"))  # seconds


# ======================================================================
# เพิ่มฟังก์ชันเหล่านี้ใน unstuctur.py
# ======================================================================

async def run_crewai_verification(
    job_id: str,
    file_name: str,
    file_path: str,
    collection_name: str,
    markdown_content: str,
    image_paths: List[str],
    page_count: int,
    pages_processed: List[int],
    qdrant_point_ids: List[str],
    processing_metadata: Dict[str, Any],
    retry_count: int = 0,
) -> Dict[str, Any]:
    """
    รัน CrewAI verification pipeline
    
    Returns:
        Dict พร้อมผลการตรวจสอบ:
        {
            "status": "PASS" | "FAIL" | "NEEDS_REVIEW",
            "confidence_score": float,
            "verified": bool,
            "issues": List[Dict],
            "suggestions": List[str],
            "report": str,
        }
    """
    
    if not VERIFICATION_ENABLED:
        logger.info("Verification disabled. Skipping...")
        return {
            "status": "SKIPPED",
            "confidence_score": 1.0,
            "verified": True,
            "issues": [],
            "suggestions": [],
            "report": "Verification was skipped (VERIFICATION_ENABLED=false)",
        }
    
    try:
        logger.info(f"🔍 Starting CrewAI verification for job: {job_id}")
        
        # Import verification pipeline
        from verification_pipeline import run_verification_pipeline
        
        # Run verification
        result = await asyncio.wait_for(
            run_verification_pipeline(
                job_id=job_id,
                file_name=file_name,
                file_path=file_path,
                collection_name=collection_name,
                extracted_markdown=markdown_content,
                extracted_images=image_paths,
                page_count=page_count,
                pages_processed=pages_processed,
                qdrant_point_ids=qdrant_point_ids,
                processing_metadata=processing_metadata,
                verification_threshold=VERIFICATION_THRESHOLD,
                retry_count=retry_count,
            ),
            timeout=VERIFICATION_TIMEOUT
        )
        
        # Convert VerificationResult to dict
        verification_dict = {
            "status": result.status,
            "confidence_score": result.confidence_score,
            "verified": result.status == "PASS",
            "completeness_score": result.completeness_score,
            "accuracy_score": result.accuracy_score,
            "structure_score": result.structure_score,
            "table_chart_score": result.table_chart_score,
            "issues": result.issues,
            "suggestions": result.suggestions,
            "report": result.verifier_report,
            "supervisor_decision": result.supervisor_decision,
            "verified_at": result.verified_at,
            "processing_time": result.processing_time_seconds,
        }
        
        logger.info(f"✓ Verification completed: {result.status} (score: {result.confidence_score:.2f})")
        
        return verification_dict
        
    except asyncio.TimeoutError:
        logger.error(f"Verification timeout for job {job_id}")
        return {
            "status": "FAIL",
            "confidence_score": 0.0,
            "verified": False,
            "issues": [{"error": "Verification timeout"}],
            "suggestions": ["Retry with shorter document or increase timeout"],
            "report": "Verification failed due to timeout",
        }
    except Exception as e:
        logger.error(f"Verification error for job {job_id}: {e}", exc_info=True)
        return {
            "status": "FAIL",
            "confidence_score": 0.0,
            "verified": False,
            "issues": [{"error": str(e)}],
            "suggestions": ["Manual review required"],
            "report": f"Verification failed: {e}",
        }


async def handle_verification_result(
    verification_result: Dict[str, Any],
    job_id: str,
    file_path: str,
    retry_count: int,
) -> Dict[str, Any]:
    """
    จัดการผลการ verification และตัดสินใจว่าจะทำอะไรต่อ
    
    Returns:
        Dict with action and details:
        {
            "action": "proceed" | "retry" | "escalate",
            "reason": str,
            "retry_count": int,
        }
    """
    
    status = verification_result.get("status", "FAIL")
    confidence_score = verification_result.get("confidence_score", 0.0)
    
    if status == "PASS" and confidence_score >= VERIFICATION_THRESHOLD:
        # ผ่าน → ดำเนินการต่อ
        logger.info(f"✓ Job {job_id} passed verification (score: {confidence_score:.2f})")
        return {
            "action": "proceed",
            "reason": "Verification passed",
            "retry_count": retry_count,
        }
    
    elif retry_count < MAX_VERIFICATION_RETRIES:
        # ไม่ผ่าน แต่ยังลองใหม่ได้
        logger.warning(f"⚠️ Job {job_id} failed verification. Will retry ({retry_count + 1}/{MAX_VERIFICATION_RETRIES})")
        return {
            "action": "retry",
            "reason": f"Low confidence score: {confidence_score:.2f}. Retrying with adjusted parameters.",
            "retry_count": retry_count + 1,
            "issues": verification_result.get("issues", []),
            "suggestions": verification_result.get("suggestions", []),
        }
    
    else:
        # ไม่ผ่าน และลองครบแล้ว → ส่งต่อให้มนุษย์
        logger.error(f"❌ Job {job_id} failed verification after {retry_count} retries")
        return {
            "action": "escalate",
            "reason": f"Failed verification after {retry_count} retries. Manual review required.",
            "retry_count": retry_count,
            "issues": verification_result.get("issues", []),
        }


# ======================================================================
# แก้ไข process_pdf_in_background() ใน unstuctur.py
# เพิ่มการเรียก verification หลังจาก process เสร็จ
# ======================================================================

"""
ตัวอย่างการแก้ไข process_pdf_in_background():

async def process_pdf_in_background(
    file_path_key: str,
    file_bytes: bytes,
    file_name: str,
    pages_str: Optional[str],
    custom_collection_name: Optional[str]
):
    # ... existing code ...
    
    try:
        # Process PDF (existing code)
        # ...
        
        # เก็บข้อมูลที่จะส่งไปให้ verification
        all_markdown_parts = []
        all_image_paths = []
        all_point_ids = []
        
        # Process แต่ละหน้า
        for page_num in pages_to_process:
            # ... existing processing code ...
            
            # เก็บ markdown
            all_markdown_parts.append(page_markdown)
            
            # เก็บ image paths
            all_image_paths.extend(page_image_paths)
            
            # เก็บ point IDs
            all_point_ids.extend(page_point_ids)
        
        # รวม markdown ทั้งหมด
        full_markdown = "\n\n".join(all_markdown_parts)
        
        # บันทึก markdown ไฟล์
        md_file_path = os.path.join(MD_OUTPUT_DIR, f"{safe_filename}.md")
        async with aiofiles.open(md_file_path, 'w', encoding='utf-8') as f:
            await f.write(full_markdown)
        
        # Update job status
        await update_job_status(file_path_key, "processing_complete", {
            "pages_processed": len(pages_to_process),
            "markdown_saved": md_file_path,
            "images_saved": len(all_image_paths),
        })
        
        # ============================================
        # RUN VERIFICATION (NEW CODE)
        # ============================================
        
        verification_result = await run_crewai_verification(
            job_id=file_path_key,
            file_name=file_name,
            file_path=temp_pdf_path,  # path to saved PDF
            collection_name=collection_name,
            markdown_content=full_markdown,
            image_paths=all_image_paths,
            page_count=len(doc),
            pages_processed=list(pages_to_process),
            qdrant_point_ids=all_point_ids,
            processing_metadata={
                "ocr_stats": {
                    "typhoon_success": ocr_manager.typhoon_success_count,
                    "gemini_success": ocr_manager.gemini_success_count,
                },
            },
            retry_count=0,
        )
        
        # Handle verification result
        action_decision = await handle_verification_result(
            verification_result=verification_result,
            job_id=file_path_key,
            file_path=temp_pdf_path,
            retry_count=0,
        )
        
        # Update job status with verification result
        await update_job_status(file_path_key, "verified", {
            "verification_status": verification_result["status"],
            "confidence_score": verification_result["confidence_score"],
            "action": action_decision["action"],
        })
        
        # Send webhook notification
        result_data = ProcessingResponse(
            file_path=file_path_key,
            collection_name=collection_name,
            status="completed",
            pages_processed=len(pages_to_process),
            markdown_file=md_file_path,
            images_saved=len(all_image_paths),
            s3_url=None,
            verification=verification_result,  # เพิ่มข้อมูล verification
        )
        
        await notify_webhook(result_data)
        
        # ============================================
        # END VERIFICATION
        # ============================================
        
    except Exception as e:
        logger.error(f"Error processing PDF: {e}", exc_info=True)
        await update_job_status(file_path_key, "failed", {"error": str(e)})
        raise
"""


# ======================================================================
# อัปเดต ProcessingResponse model
# ======================================================================

"""
เพิ่ม field ใน ProcessingResponse (บรรทัดประมาณ 2003):

class ProcessingResponse(BaseModel):
    file_path: str
    collection_name: str
    status: str
    pages_processed: int
    markdown_file: Optional[str] = None
    images_saved: int = 0
    s3_url: Optional[str] = None
    
    # NEW: Verification fields
    verification: Optional[Dict[str, Any]] = None
    verified: bool = False
    verification_score: float = 0.0
"""


# ======================================================================
# อัปเดต key.env
# ======================================================================

"""
เพิ่มใน key.env:

# Verification Settings
VERIFICATION_ENABLED=true
VERIFICATION_THRESHOLD=0.85
MAX_VERIFICATION_RETRIES=2
VERIFICATION_TIMEOUT=300
"""


if __name__ == "__main__":
    print("✓ Integration code ready")
    print("\nNext steps:")
    print("1. Add the functions above to unstuctur.py")
    print("2. Modify process_pdf_in_background() as shown in the example")
    print("3. Update ProcessingResponse model")
    print("4. Add verification settings to key.env")
    print("5. Test with: python unstuctur.py")

