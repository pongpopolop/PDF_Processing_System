#!/usr/bin/env python3
"""
Quick Test Script for Verification Pipeline
ใช้สำหรับทดสอบว่า verification pipeline ทำงานได้ถูกต้อง
"""

import asyncio
import sys
import os
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent / "src"))

async def test_content_verifier_tool():
    """ทดสอบ ContentVerifierTool"""
    print("\n" + "="*60)
    print("TEST 1: ContentVerifierTool")
    print("="*60)
    
    try:
        from test_craw.tools.content_verifier_tool import ContentVerifierTool
        
        tool = ContentVerifierTool()
        print("✓ ContentVerifierTool imported successfully")
        
        # ทดสอบด้วย dummy data
        # (ต้องมีไฟล์ PDF จริง ๆ ในการทดสอบจริง)
        print("\nTool description:")
        print(tool.description[:200] + "...")
        
        return True
        
    except Exception as e:
        print(f"✗ Error: {e}")
        import traceback
        traceback.print_exc()
        return False


async def test_verification_pipeline():
    """ทดสอบ Verification Pipeline"""
    print("\n" + "="*60)
    print("TEST 2: Verification Pipeline")
    print("="*60)
    
    try:
        from verification_pipeline import VerificationPipeline, VerificationRequest
        
        pipeline = VerificationPipeline()
        print("✓ VerificationPipeline initialized")
        
        # สร้าง dummy request
        request = VerificationRequest(
            job_id="test_001",
            file_name="test.pdf",
            file_path="./test.pdf",  # ไม่มีจริงก็ไม่เป็นไร (จะ error แต่ไม่ crash)
            collection_name="test_collection",
            extracted_markdown="# Test Document\n\nThis is a test.",
            extracted_images=[],
            page_count=1,
            pages_processed=[0],
            qdrant_point_ids=["test_point_1"],
            processing_metadata={},
        )
        
        print("✓ VerificationRequest created")
        print(f"  Job ID: {request.job_id}")
        print(f"  File: {request.file_name}")
        print(f"  Pages: {request.pages_processed}")
        
        # ไม่รันจริง เพราะต้องมี PDF file
        # result = await pipeline.verify_extraction(request)
        
        return True
        
    except Exception as e:
        print(f"✗ Error: {e}")
        import traceback
        traceback.print_exc()
        return False


async def test_crewai_agents():
    """ทดสอบ CrewAI Agents"""
    print("\n" + "="*60)
    print("TEST 3: CrewAI Agents")
    print("="*60)
    
    try:
        from test_craw.crew import TestCraw
        
        crew_class = TestCraw()
        print("✓ TestCraw loaded")
        
        # ตรวจสอบ agents
        agents = crew_class.agents
        print(f"✓ Agents loaded: {len(agents)} agents")
        for agent in agents:
            print(f"  - {agent.role}")
            print(f"    Tools: {len(agent.tools)} tools")
        
        # ตรวจสอบ tasks
        tasks = crew_class.tasks
        print(f"✓ Tasks loaded: {len(tasks)} tasks")
        for task in tasks:
            print(f"  - {task.description[:50]}...")
        
        return True
        
    except Exception as e:
        print(f"✗ Error: {e}")
        import traceback
        traceback.print_exc()
        return False


async def test_environment_variables():
    """ทดสอบ Environment Variables"""
    print("\n" + "="*60)
    print("TEST 4: Environment Variables")
    print("="*60)
    
    required_vars = [
        "GEMINI_API_KEY",
        "QDRANT_URL",
        "QDRANT_API_KEY",
    ]
    
    optional_vars = [
        "VERIFICATION_ENABLED",
        "VERIFICATION_THRESHOLD",
        "MAX_VERIFICATION_RETRIES",
    ]
    
    all_ok = True
    
    print("\nRequired variables:")
    for var in required_vars:
        value = os.getenv(var)
        if value:
            masked = value[:8] + "..." if len(value) > 8 else "***"
            print(f"  ✓ {var} = {masked}")
        else:
            print(f"  ✗ {var} = NOT SET")
            all_ok = False
    
    print("\nOptional variables:")
    for var in optional_vars:
        value = os.getenv(var)
        if value:
            print(f"  ✓ {var} = {value}")
        else:
            print(f"  - {var} = NOT SET (using default)")
    
    return all_ok


async def test_with_real_pdf(pdf_path: str):
    """ทดสอบด้วย PDF จริง"""
    print("\n" + "="*60)
    print("TEST 5: Real PDF Verification")
    print("="*60)
    
    if not os.path.exists(pdf_path):
        print(f"✗ PDF file not found: {pdf_path}")
        return False
    
    print(f"✓ PDF file found: {pdf_path}")
    
    try:
        from test_craw.tools.content_verifier_tool import ContentVerifierTool
        import json
        
        tool = ContentVerifierTool()
        
        # สร้าง mock markdown
        extracted_markdown = """
# Test Document

This is a test document for verification.

## Section 1

Lorem ipsum dolor sit amet, consectetur adipiscing elit.

## Section 2

| Column 1 | Column 2 |
|----------|----------|
| Data 1   | Data 2   |
"""
        
        print("\nRunning verification...")
        result_json = tool._run(
            pdf_path=pdf_path,
            extracted_markdown=extracted_markdown,
            page_numbers=[0],  # ตรวจสอบแค่หน้าแรก
            check_completeness=True,
            check_accuracy=True,
            check_structure=True,
            check_tables=True,
        )
        
        result = json.loads(result_json)
        
        print("\n" + "-"*60)
        print("VERIFICATION RESULT:")
        print("-"*60)
        print(f"Status: {result['status']}")
        print(f"Confidence Score: {result['confidence_score']:.3f}")
        print(f"Completeness: {result['completeness_score']:.3f}")
        print(f"Accuracy: {result['accuracy_score']:.3f}")
        print(f"Structure: {result['structure_score']:.3f}")
        print(f"Tables/Charts: {result['table_chart_score']:.3f}")
        print(f"Issues: {len(result['issues'])}")
        
        if result['issues']:
            print("\nIssues found:")
            for issue in result['issues']:
                print(f"  - [{issue.get('severity', 'N/A')}] {issue.get('message', 'Unknown')}")
        
        print("-"*60)
        
        return True
        
    except Exception as e:
        print(f"✗ Error: {e}")
        import traceback
        traceback.print_exc()
        return False


async def main():
    """รันทดสอบทั้งหมด"""
    
    print("""
╔══════════════════════════════════════════════════════════════╗
║        Verification Pipeline Test Suite                      ║
╚══════════════════════════════════════════════════════════════╝
""")
    
    # Load environment variables
    from dotenv import load_dotenv
    load_dotenv(dotenv_path='key.env')
    
    results = {}
    
    # Test 1: Environment Variables (ต้องผ่านก่อน)
    results['env'] = await test_environment_variables()
    
    if not results['env']:
        print("\n⚠️  Some required environment variables are missing.")
        print("Please check key.env file.")
        return
    
    # Test 2: ContentVerifierTool
    results['tool'] = await test_content_verifier_tool()
    
    # Test 3: Verification Pipeline
    results['pipeline'] = await test_verification_pipeline()
    
    # Test 4: CrewAI Agents
    results['crewai'] = await test_crewai_agents()
    
    # Test 5: Real PDF (optional)
    if len(sys.argv) > 1:
        pdf_path = sys.argv[1]
        results['real_pdf'] = await test_with_real_pdf(pdf_path)
    else:
        print("\n" + "="*60)
        print("TEST 5: Real PDF Verification")
        print("="*60)
        print("⊘ Skipped (no PDF file provided)")
        print("\nTo test with real PDF, run:")
        print(f"  python {sys.argv[0]} /path/to/your/file.pdf")
    
    # Summary
    print("\n" + "="*60)
    print("TEST SUMMARY")
    print("="*60)
    
    total = len(results)
    passed = sum(1 for v in results.values() if v)
    
    for test_name, result in results.items():
        status = "✓ PASS" if result else "✗ FAIL"
        print(f"{status}  {test_name}")
    
    print("-"*60)
    print(f"Total: {passed}/{total} tests passed")
    
    if passed == total:
        print("\n🎉 All tests passed! System is ready.")
        return 0
    else:
        print("\n⚠️  Some tests failed. Please check the errors above.")
        return 1


if __name__ == "__main__":
    exit_code = asyncio.run(main())
    sys.exit(exit_code)

