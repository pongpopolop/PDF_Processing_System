#!/usr/bin/env python
import sys
import warnings
import json
import os
from pathlib import Path
from datetime import datetime

from test_craw.crew import TestCraw
from dotenv import load_dotenv

warnings.filterwarnings("ignore", category=SyntaxWarning, module="pysbd")

# This main file is intended to be a way for you to run your
# crew locally, so refrain from adding unnecessary logic into this file.
# Replace with inputs you want to test with, it will automatically
# interpolate any tasks and agents information

def run():
    """
    Run the crew.
    """
    # Load environment variables from .env if present
    try:
        load_dotenv()
    except Exception:
        pass
    inputs = {
        'topic': 'AI LLMs',
        'current_year': str(datetime.now().year),
        # Absolute path to the PDF for the preprocessor to convert via Marker
        'pdf_path': '/home/ai-user/work/OCR_pdf/pdf/201.pdf',
        # Optional seed for the agent to craft an image_prompt
        'image_prompt_seed': 'สรุปตาราง/กราฟอย่างเป็นระบบ ชี้หน่วยและแนวโน้มสำคัญ',
        # Key to save/load the learned procedure
        'procedure_key': 'pdf_to_md_with_images_v1',
        # Verification gate
        'verification_threshold': 0.7,
        'max_retries': 2
    }
    
    try:
        crew_inst = TestCraw().crew()
        crew_inst.kickoff(inputs=inputs)

        # Post-run: dump agents' memory to JSON for auditing
        try:
            base_dir = Path(__file__).resolve().parents[1] / "knowledge" / "memory_runs"
            run_dir = base_dir / datetime.now().strftime("%Y%m%d_%H%M%S")
            run_dir.mkdir(parents=True, exist_ok=True)

            for idx, agent in enumerate(getattr(crew_inst, "agents", []) or []):
                record = {}
                # Basic metadata
                record["index"] = idx
                record["role"] = getattr(agent, "role", None)
                record["goal"] = getattr(agent, "goal", None)
                # Config snapshot (safe subset)
                cfg = getattr(agent, "config", None)
                try:
                    record["config"] = cfg if isinstance(cfg, dict) else None
                except Exception:
                    record["config"] = None

                # Try capture memory-like fields safely
                def _safe(obj):
                    try:
                        if obj is None:
                            return None
                        if hasattr(obj, "dict"):
                            return obj.dict()  # type: ignore[attr-defined]
                        if isinstance(obj, (str, int, float, bool, list, dict)):
                            return obj
                        return str(obj)
                    except Exception:
                        return None

                record["memory"] = _safe(getattr(agent, "memory", None))
                record["chat_history"] = _safe(getattr(agent, "chat_history", None))
                record["messages"] = _safe(getattr(agent, "messages", None))

                out_path = run_dir / f"agent_{idx}.json"
                out_path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            # Do not fail the run because of dump issues
            pass
    except Exception as e:
        raise Exception(f"An error occurred while running the crew: {e}")


def train():
    """
    Train the crew for a given number of iterations.
    """
    inputs = {
        "topic": "AI LLMs",
        'current_year': str(datetime.now().year)
    }
    try:
        TestCraw().crew().train(n_iterations=int(sys.argv[1]), filename=sys.argv[2], inputs=inputs)

    except Exception as e:
        raise Exception(f"An error occurred while training the crew: {e}")

def replay():
    """
    Replay the crew execution from a specific task.
    """
    try:
        TestCraw().crew().replay(task_id=sys.argv[1])

    except Exception as e:
        raise Exception(f"An error occurred while replaying the crew: {e}")

def test():
    """
    Test the crew execution and returns the results.
    """
    inputs = {
        "topic": "AI LLMs",
        "current_year": str(datetime.now().year)
    }
    
    try:
        TestCraw().crew().test(n_iterations=int(sys.argv[1]), eval_llm=sys.argv[2], inputs=inputs)

    except Exception as e:
        raise Exception(f"An error occurred while testing the crew: {e}")
