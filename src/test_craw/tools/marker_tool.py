from __future__ import annotations

from typing import Any, Dict, List, Type

import os
from datetime import datetime
from pathlib import Path

from crewai.tools import BaseTool
from pydantic import BaseModel, Field


class MarkerToolArgs(BaseModel):
    """Arguments for MarkerTool."""

    pdf_path: str = Field(..., description="Absolute path to the PDF file to convert")
    include_image_links: bool = Field(
        default=True,
        description="If true, extracted images are saved and links are inserted into markdown",
    )
    use_llm: bool = Field(
        default=False,
        description="If true, describe images using a vision LLM (requires GOOGLE_API_KEY)",
    )
    image_prompt: str | None = Field(
        default=None,
        description="Prompt to guide the image description/digitization step",
    )


class MarkerTool(BaseTool):
    name: str = "marker_convert_pdf"
    description: str = (
        "Convert a PDF to Markdown using Marker. Optionally extract images and, if requested, "
        "describe them using a vision LLM guided by the provided prompt."
    )
    args_schema: Type[BaseModel] = MarkerToolArgs

    def _run(
        self,
        pdf_path: str,
        include_image_links: bool = True,
        use_llm: bool = False,
        image_prompt: str | None = None,
    ) -> Dict[str, Any]:
        try:
            from marker.converters.pdf import PdfConverter  # type: ignore
            from marker.models import create_model_dict  # type: ignore
        except Exception as e:  # pragma: no cover - import-time fail fast
            raise RuntimeError(
                "Marker is not installed. Please add 'marker-pdf' to project dependencies."
            ) from e

        pdf = Path(pdf_path)
        if not pdf.exists() or pdf.suffix.lower() != ".pdf":
            raise ValueError("pdf_path must point to an existing .pdf file")

        # Prepare output directory under project knowledge area
        base_dir = (
            Path(__file__).resolve().parents[3]
            / "test_craw"
            / "knowledge"
            / "marker_runs"
        )
        run_dir = base_dir / datetime.now().strftime("%Y%m%d_%H%M%S")
        images_dir = run_dir / "images"
        run_dir.mkdir(parents=True, exist_ok=True)

        # Initialize Marker
        artifact_dict = create_model_dict()
        converter = PdfConverter(artifact_dict=artifact_dict)

        # Convert PDF -> Markdown (Marker returns an object with .markdown and optionally .images)
        result = converter(str(pdf))
        markdown_text: str = result.markdown

        saved_images: List[str] = []
        if include_image_links:
            images_dir.mkdir(parents=True, exist_ok=True)
            if hasattr(result, "images") and isinstance(result.images, dict) and result.images:
                # Save images and rewrite markdown links
                for image_name, pil_image in result.images.items():
                    out_path = images_dir / image_name
                    try:
                        pil_image.save(str(out_path))
                        saved_images.append(str(out_path))
                    except Exception:
                        # Skip image if save fails
                        continue
                    # Rewrite possible markdown and HTML references
                    markdown_text = markdown_text.replace(
                        f"({image_name})", f"(images/{image_name})"
                    )
                    markdown_text = markdown_text.replace(
                        f'"{image_name}"', f'"images/{image_name}"'
                    )

                # Optional LLM-based image description using provided prompt
                if use_llm and image_prompt:
                    try:
                        from marker.services.gemini import GoogleGeminiService  # type: ignore
                        api_key = os.environ.get("GOOGLE_API_KEY", "").strip()
                        if not api_key:
                            raise RuntimeError(
                                "GOOGLE_API_KEY is required for LLM image description"
                            )
                        llm_service = GoogleGeminiService(config={"gemini_api_key": api_key})
                        # Append description blocks below the first occurrence of each image
                        for image_name, pil_image in result.images.items():
                            try:
                                resp = llm_service(
                                    prompt=image_prompt,
                                    image=pil_image,
                                    block=None,
                                    response_schema=dict,  # raw dict is fine for flexible prompts
                                )
                                desc = ""
                                if isinstance(resp, dict):
                                    # Heuristics: prefer 'description' or stringify
                                    desc = resp.get("description") or ""
                                    if not desc:
                                        try:
                                            import json as _json

                                            desc = _json.dumps(resp, ensure_ascii=False, indent=2)
                                        except Exception:
                                            desc = str(resp)
                                else:
                                    desc = str(resp)

                                snippet = (
                                    "> ภาพนี้: " + desc.strip() + "\n\n" if desc else ""
                                )
                                if snippet:
                                    token_md = f"(images/{image_name})"
                                    idx = markdown_text.find(token_md)
                                    if idx != -1:
                                        idx_end = idx + len(token_md)
                                        markdown_text = (
                                            markdown_text[:idx_end]
                                            + "\n\n"
                                            + snippet
                                            + markdown_text[idx_end:]
                                        )
                            except Exception:
                                continue
                    except Exception:
                        # If LLM setup fails, continue with plain markdown
                        pass

        # Persist markdown
        md_output = run_dir / f"{pdf.stem}.md"
        md_output.write_text(markdown_text, encoding="utf-8")

        return {
            "markdown": markdown_text,
            "images": saved_images,
            "run_dir": str(run_dir),
        }


