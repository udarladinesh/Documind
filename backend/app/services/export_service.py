"""Safe PDF and plain-text export service for summaries and conversations."""

import asyncio
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path

from fpdf import FPDF
from pymongo.asynchronous.database import AsyncDatabase

from app.schemas.chat import ConversationDetailResponse
from app.schemas.intelligence import DocumentSummaryResponse, ExportFormat
from app.services.conversation_service import get_conversation_detail
from app.services.summarization_service import get_cached_summary


@dataclass
class ExportedFile:
    """Represents a temporary downloadable export file ready for streaming."""

    file_path: Path
    filename: str
    media_type: str


def sanitize_filename_stem(raw_name: str, fallback: str = "export") -> str:
    """Create a filesystem- and HTTP-header-safe filename stem."""
    stem = Path(raw_name).stem or raw_name
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", stem).strip("._-")
    return (cleaned[:60] or fallback)


def _to_pdf_safe_text(text: str) -> str:
    """Normalize common Unicode punctuation so core PDF fonts never fail."""
    replacements = {
        "\u2014": "--",
        "\u2013": "-",
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u2022": "*",
        "\u2026": "...",
        "\u00a0": " ",
    }
    normalized = text
    for src, target in replacements.items():
        normalized = normalized.replace(src, target)
    return normalized.encode("latin-1", errors="replace").decode("latin-1")


def _write_temp_file(content: bytes, suffix: str) -> Path:
    """Write exported bytes to an isolated temporary file for streaming."""
    with tempfile.NamedTemporaryFile(
        mode="wb",
        prefix="documind_export_",
        suffix=suffix,
        delete=False,
    ) as tmp:
        tmp.write(content)
        return Path(tmp.name)


def cleanup_temp_file(file_path: Path) -> None:
    """Safely remove a temporary export file after HTTP response completion."""
    try:
        if file_path.exists() and file_path.is_file():
            file_path.unlink()
    except OSError:
        pass


def _render_pdf_from_sections(
    title: str,
    subtitle_lines: list[str],
    sections: list[tuple[str, list[str]]],
) -> bytes:
    """Render a clean multi-page PDF document using fpdf2."""
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    pdf.set_font("Helvetica", style="B", size=16)
    pdf.set_x(pdf.l_margin)
    pdf.multi_cell(pdf.epw, 8, _to_pdf_safe_text(title), wrapmode="CHAR")
    pdf.ln(2)

    pdf.set_font("Helvetica", size=10)
    for line in subtitle_lines:
        pdf.set_x(pdf.l_margin)
        pdf.multi_cell(pdf.epw, 5, _to_pdf_safe_text(line), wrapmode="CHAR")
    pdf.ln(4)

    for heading, body_lines in sections:
        pdf.set_font("Helvetica", style="B", size=12)
        pdf.set_x(pdf.l_margin)
        pdf.multi_cell(pdf.epw, 7, _to_pdf_safe_text(heading), wrapmode="CHAR")
        pdf.ln(1)

        pdf.set_font("Helvetica", size=10)
        for line in body_lines:
            pdf.set_x(pdf.l_margin)
            pdf.multi_cell(pdf.epw, 5.5, _to_pdf_safe_text(line), wrapmode="CHAR")
            pdf.ln(1)
        pdf.ln(3)

    return bytes(pdf.output())


def _format_summary_txt(summary: DocumentSummaryResponse) -> str:
    lines: list[str] = [
        "DocuMind - Document Summary",
        "=" * 40,
        f"Document: {summary.original_filename}",
        f"Document ID: {summary.document_id}",
        f"Total Pages: {summary.total_pages}",
        f"Strategy: {summary.strategy}",
        f"Generated At: {summary.updated_at.isoformat()}",
        "",
        "FULL SUMMARY",
        "-" * 40,
        summary.full_summary,
        "",
        "KEY POINTS",
        "-" * 40,
    ]
    for idx, point in enumerate(summary.key_points, start=1):
        lines.append(f"{idx}. {point}")

    lines.extend(["", "SECTION-WISE SUMMARIES", "-" * 40])
    for section in summary.section_summaries:
        pages_label = (
            ", ".join(str(p) for p in section.pages) if section.pages else "N/A"
        )
        lines.append(f"[{section.title}] (Pages: {pages_label})")
        lines.append(section.summary)
        lines.append("")

    return "\n".join(lines).strip() + "\n"


def _format_summary_pdf(summary: DocumentSummaryResponse) -> bytes:
    key_point_lines = [
        f"{idx}. {point}" for idx, point in enumerate(summary.key_points, start=1)
    ] or ["No key points recorded."]

    section_lines: list[str] = []
    for section in summary.section_summaries:
        pages_label = (
            ", ".join(str(p) for p in section.pages) if section.pages else "N/A"
        )
        section_lines.append(f"{section.title} (Pages: {pages_label})")
        section_lines.append(section.summary)
    if not section_lines:
        section_lines.append("No section summaries recorded.")

    return _render_pdf_from_sections(
        title=f"DocuMind Summary: {summary.original_filename}",
        subtitle_lines=[
            f"Document ID: {summary.document_id}",
            f"Total Pages: {summary.total_pages} | Strategy: {summary.strategy}",
            f"Last Updated: {summary.updated_at.isoformat()}",
        ],
        sections=[
            ("Full Summary", [summary.full_summary]),
            ("Key Points", key_point_lines),
            ("Section-Wise Summaries", section_lines),
        ],
    )


def _format_conversation_txt(detail: ConversationDetailResponse) -> str:
    conv = detail.conversation
    lines: list[str] = [
        "DocuMind - Conversation Export",
        "=" * 40,
        f"Title: {conv.title}",
        f"Conversation ID: {conv.id}",
        f"Created At: {conv.created_at.isoformat()}",
        f"Updated At: {conv.updated_at.isoformat()}",
        "",
        "MESSAGES",
        "-" * 40,
    ]
    for msg in detail.messages:
        role_label = msg.role.value.upper()
        lines.append(f"[{msg.created_at.isoformat()}] {role_label}:")
        lines.append(msg.content)
        if msg.citations:
            lines.append("Citations:")
            for idx, cit in enumerate(msg.citations, start=1):
                lines.append(
                    f"  [{idx}] {cit.source} (Page {cit.page}, Document {cit.document_id}, Chunk {cit.chunk_id}): {cit.snippet}"
                )
        lines.append("")

    return "\n".join(lines).strip() + "\n"


def _format_conversation_pdf(detail: ConversationDetailResponse) -> bytes:
    conv = detail.conversation
    sections: list[tuple[str, list[str]]] = []

    if not detail.messages:
        sections.append(("Messages", ["No messages in this conversation."]))
    else:
        for idx, msg in enumerate(detail.messages, start=1):
            role_label = "Question (User)" if msg.role.value == "user" else "Answer (Assistant)"
            body = [f"Timestamp: {msg.created_at.isoformat()}", msg.content]
            if msg.citations:
                body.append("Citations:")
                for c_idx, cit in enumerate(msg.citations, start=1):
                    body.append(
                        f"  [{c_idx}] {cit.source} (Page {cit.page}, Doc {cit.document_id}): {cit.snippet}"
                    )
            sections.append((f"{idx}. {role_label}", body))

    return _render_pdf_from_sections(
        title=f"DocuMind Conversation: {conv.title}",
        subtitle_lines=[
            f"Conversation ID: {conv.id}",
            f"Created: {conv.created_at.isoformat()} | Updated: {conv.updated_at.isoformat()}",
        ],
        sections=sections,
    )


async def export_document_summary(
    *,
    db: AsyncDatabase,
    user_id: str,
    document_id: str,
    export_format: ExportFormat,
) -> ExportedFile:
    """Export an owned document's cached summary as PDF or plain text."""
    summary = await get_cached_summary(db=db, user_id=user_id, document_id=document_id)
    stem = sanitize_filename_stem(summary.original_filename, fallback="document")

    if export_format == ExportFormat.TXT:
        content = _format_summary_txt(summary).encode("utf-8")
        path = await asyncio.to_thread(_write_temp_file, content, ".txt")
        return ExportedFile(
            file_path=path,
            filename=f"documind_summary_{stem}.txt",
            media_type="text/plain; charset=utf-8",
        )

    pdf_bytes = await asyncio.to_thread(_format_summary_pdf, summary)
    path = await asyncio.to_thread(_write_temp_file, pdf_bytes, ".pdf")
    return ExportedFile(
        file_path=path,
        filename=f"documind_summary_{stem}.pdf",
        media_type="application/pdf",
    )


async def export_conversation(
    *,
    db: AsyncDatabase,
    user_id: str,
    conversation_id: str,
    export_format: ExportFormat,
) -> ExportedFile:
    """Export an owned conversation's Q&A history and citations as PDF or plain text."""
    detail = await get_conversation_detail(
        db=db,
        user_id=user_id,
        conversation_id=conversation_id,
    )
    stem = sanitize_filename_stem(detail.conversation.title, fallback="conversation")

    if export_format == ExportFormat.TXT:
        content = _format_conversation_txt(detail).encode("utf-8")
        path = await asyncio.to_thread(_write_temp_file, content, ".txt")
        return ExportedFile(
            file_path=path,
            filename=f"documind_conversation_{stem}.txt",
            media_type="text/plain; charset=utf-8",
        )

    pdf_bytes = await asyncio.to_thread(_format_conversation_pdf, detail)
    path = await asyncio.to_thread(_write_temp_file, pdf_bytes, ".pdf")
    return ExportedFile(
        file_path=path,
        filename=f"documind_conversation_{stem}.pdf",
        media_type="application/pdf",
    )
