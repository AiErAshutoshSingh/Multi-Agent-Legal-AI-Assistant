"""
LegalMind AI – Document Upload & Analysis API Routes
Handles file uploads, OCR processing, indexing, and analysis.
"""

import uuid
from pathlib import Path
from typing import Annotated

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    HTTPException,
    UploadFile,
    status,
)
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import CurrentUser
from app.core.config import settings
from app.core.database import get_db
from app.core.logging import get_logger
from app.models.document import Document, DocumentStatus, DocumentType

logger = get_logger(__name__)
router = APIRouter(prefix="/documents", tags=["Documents"])

MIME_TYPE_MAP = {
    "application/pdf": DocumentType.PDF,
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": DocumentType.DOCX,
    "text/plain": DocumentType.TXT,
    "image/png": DocumentType.IMAGE,
    "image/jpeg": DocumentType.IMAGE,
    "image/tiff": DocumentType.IMAGE,
}


@router.post("/upload", status_code=201, summary="Upload a legal document")
async def upload_document(
    file: Annotated[UploadFile, File(description="Legal document (PDF/DOCX/TXT/Image)")],
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    background_tasks: BackgroundTasks,
) -> dict:
    """
    Upload a legal document for OCR, text extraction, and indexing.

    The processing pipeline runs asynchronously in the background:
    1. Save file to disk
    2. Extract text (OCR if needed)
    3. Clean and chunk text
    4. Embed and store in ChromaDB

    Returns immediately with document ID; poll /status for progress.
    """
    # Validate file type
    suffix = Path(file.filename or "").suffix.lower().lstrip(".")
    if suffix not in settings.allowed_extensions:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=f"File type '.{suffix}' not supported. Allowed: {settings.allowed_extensions}",
        )

    # Validate file size
    content = await file.read()
    size_mb = len(content) / (1024 * 1024)
    if size_mb > settings.max_file_size_mb:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File too large. Max size: {settings.max_file_size_mb}MB",
        )

    # Generate unique filename
    unique_name = f"{uuid.uuid4().hex}_{file.filename}"
    user_upload_dir = Path(settings.upload_dir) / "documents" / str(current_user.id)
    user_upload_dir.mkdir(parents=True, exist_ok=True)
    file_path = user_upload_dir / unique_name

    # Save to disk
    with open(file_path, "wb") as f:
        f.write(content)

    # Determine document type
    file_type = MIME_TYPE_MAP.get(file.content_type or "", DocumentType.OTHER)

    # Create DB record
    doc = Document(
        user_id=current_user.id,
        filename=unique_name,
        original_name=file.filename or unique_name,
        file_type=file_type,
        file_size=len(content),
        file_path=str(file_path),
        status=DocumentStatus.UPLOADING,
    )
    db.add(doc)
    await db.flush()
    await db.refresh(doc)

    logger.info(
        "Document uploaded",
        doc_id=str(doc.id),
        file=file.filename,
        size_mb=round(size_mb, 2),
    )

    # Queue background processing
    background_tasks.add_task(
        _process_document_background,
        document_id=str(doc.id),
        file_path=str(file_path),
        user_id=str(current_user.id),
        original_name=file.filename or unique_name,
    )

    return {
        "success": True,
        "document_id": str(doc.id),
        "filename": file.filename,
        "status": "uploading",
        "message": "Document uploaded. Processing started in background.",
    }


@router.get("/", summary="List all documents")
async def list_documents(
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    page: int = 1,
    per_page: int = 20,
) -> dict:
    """List all uploaded documents for the current user."""
    offset = (page - 1) * per_page
    result = await db.execute(
        select(Document)
        .where(Document.user_id == current_user.id)
        .order_by(desc(Document.created_at))
        .offset(offset)
        .limit(per_page)
    )
    docs = result.scalars().all()

    return {
        "success": True,
        "data": [
            {
                "id": str(d.id),
                "original_name": d.original_name,
                "file_type": d.file_type.value,
                "file_size": d.file_size,
                "status": d.status.value,
                "page_count": d.page_count,
                "word_count": d.word_count,
                "risk_score": d.risk_score,
                "created_at": d.created_at.isoformat(),
                "processed_at": d.processed_at.isoformat() if d.processed_at else None,
            }
            for d in docs
        ],
        "page": page,
        "per_page": per_page,
    }


@router.get("/{doc_id}", summary="Get document details")
async def get_document(
    doc_id: uuid.UUID,
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    """Get full document details including analysis results."""
    result = await db.execute(
        select(Document).where(Document.id == doc_id, Document.user_id == current_user.id)
    )
    doc = result.scalar_one_or_none()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")

    return {
        "success": True,
        "data": {
            "id": str(doc.id),
            "original_name": doc.original_name,
            "file_type": doc.file_type.value,
            "file_size": doc.file_size,
            "status": doc.status.value,
            "summary": doc.summary,
            "clauses": doc.clauses,
            "entities": doc.entities,
            "risk_flags": doc.risk_flags,
            "citations": doc.citations,
            "page_count": doc.page_count,
            "word_count": doc.word_count,
            "risk_score": doc.risk_score,
            "created_at": doc.created_at.isoformat(),
            "processed_at": doc.processed_at.isoformat() if doc.processed_at else None,
        },
    }


@router.get("/{doc_id}/status", summary="Check processing status")
async def get_document_status(
    doc_id: uuid.UUID,
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    """Poll for document processing status."""
    result = await db.execute(
        select(Document).where(Document.id == doc_id, Document.user_id == current_user.id)
    )
    doc = result.scalar_one_or_none()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")

    return {
        "document_id": str(doc.id),
        "status": doc.status.value,
        "chunk_count": doc.chunk_count,
        "page_count": doc.page_count,
    }


@router.delete("/{doc_id}", summary="Delete a document")
async def delete_document(
    doc_id: uuid.UUID,
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    """Delete a document and its vector embeddings."""
    result = await db.execute(
        select(Document).where(Document.id == doc_id, Document.user_id == current_user.id)
    )
    doc = result.scalar_one_or_none()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")

    # Remove file from disk
    try:
        Path(doc.file_path).unlink(missing_ok=True)
    except Exception as exc:
        logger.warning("Could not delete file", path=doc.file_path, error=str(exc))

    await db.delete(doc)
    return {"success": True, "message": "Document deleted"}


# ─── Background Processing ───────────────────────────────────

async def _process_document_background(
    document_id: str,
    file_path: str,
    user_id: str,
    original_name: str,
) -> None:
    """
    Background task: process uploaded document through the full pipeline.
    Updates document record with extracted data and sets status.
    """
    from datetime import datetime, timezone
    from app.core.database import get_db_context
    from app.rag.indexer import index_document
    import uuid

    async with get_db_context() as db:
        doc = await db.get(Document, uuid.UUID(document_id))
        if not doc:
            return

        try:
            doc.status = DocumentStatus.PROCESSING
            await db.flush()

            # Index document (extract text + embed + store)
            metadata = {
                "source": original_name,
                "user_id": user_id,
                "document_id": document_id,
                "category": "user_upload",
            }

            result = await index_document(
                file_path=file_path,
                metadata=metadata,
                collection_name=f"user_{user_id[:8]}",
            )

            # Run document analysis agent
            from app.agents.graph import run_legal_agents

            analysis_result = await run_legal_agents(
                user_query=f"Analyze this legal document: {original_name}",
                user_id=user_id,
                session_id=document_id,
                document_text=result["text"][:5000],
            )

            # Update document record
            doc.raw_text = result["text"][:50000]  # Store up to 50K chars
            doc.page_count = result["page_count"]
            doc.word_count = result["word_count"]
            doc.chunk_count = result["chunk_count"]
            doc.chroma_collection = f"user_{user_id[:8]}"
            doc.status = DocumentStatus.INDEXED
            doc.processed_at = datetime.now(timezone.utc)
            doc.summary = _extract_summary(analysis_result.get("response", ""))
            doc.citations = [dict(c) for c in analysis_result.get("citations", [])]

            logger.info(
                "Document processed successfully",
                doc_id=document_id,
                chunks=result["chunk_count"],
            )

        except Exception as exc:
            logger.error("Document processing failed", doc_id=document_id, error=str(exc))
            doc.status = DocumentStatus.FAILED
            await db.flush()


def _extract_summary(analysis_text: str) -> str:
    """Extract a short summary from the full analysis."""
    lines = analysis_text.split("\n")
    summary_lines = [l for l in lines if l.strip() and not l.startswith("#")]
    return " ".join(summary_lines[:3])[:1000]
