"""
LegalMind AI – LlamaIndex Document Indexing Pipeline
Handles document ingestion, chunking, embedding, and ChromaDB storage.
Supports PDF, DOCX, TXT with OCR fallback for scanned documents.
"""

import asyncio
import hashlib
from pathlib import Path
from typing import Optional

from llama_index.core import (
    Document,
    Settings,
    StorageContext,
    VectorStoreIndex,
)
from llama_index.core.node_parser import SentenceSplitter
from llama_index.embeddings.huggingface import HuggingFaceEmbedding
from llama_index.llms.groq import Groq as LlamaGroq
from llama_index.vector_stores.chroma import ChromaVectorStore
import chromadb

from app.core.config import settings as app_settings
from app.core.logging import get_logger

logger = get_logger(__name__)

# ─── Global LlamaIndex Settings ──────────────────────────────

def configure_llama_index() -> None:
    """Configure LlamaIndex global settings with Groq and HuggingFace."""
    Settings.llm = LlamaGroq(
        model=app_settings.groq_primary_model,
        api_key=app_settings.groq_api_key,
        temperature=0.1,
    )
    Settings.embed_model = HuggingFaceEmbedding(
        model_name=app_settings.embedding_model,
        device=app_settings.embedding_device,
    )
    Settings.chunk_size = app_settings.llama_index_chunk_size
    Settings.chunk_overlap = app_settings.llama_index_chunk_overlap
    logger.info(
        "LlamaIndex configured",
        llm=app_settings.groq_primary_model,
        embed_model=app_settings.embedding_model,
    )


def get_chroma_client() -> chromadb.HttpClient | chromadb.PersistentClient:
    """
    Returns a ChromaDB client. Prefers HTTP client for production (Docker).
    Falls back to PersistentClient for local development.
    """
    try:
        client = chromadb.HttpClient(
            host=app_settings.chroma_host,
            port=app_settings.chroma_port,
        )
        client.heartbeat()  # Test connection
        logger.info("Connected to ChromaDB HTTP server")
        return client
    except Exception:
        logger.info("ChromaDB HTTP unavailable, using persistent local client")
        return chromadb.PersistentClient(
            path=app_settings.chroma_persist_dir
        )


def get_vector_store(
    collection_name: Optional[str] = None,
) -> ChromaVectorStore:
    """Get a ChromaDB-backed vector store."""
    chroma_client = get_chroma_client()
    collection = chroma_client.get_or_create_collection(
        name=collection_name or app_settings.chroma_collection_name,
        metadata={"hnsw:space": "cosine"},
    )
    return ChromaVectorStore(chroma_collection=collection)


def get_storage_context(
    collection_name: Optional[str] = None,
) -> StorageContext:
    """Build a LlamaIndex storage context with ChromaDB backend."""
    vector_store = get_vector_store(collection_name)
    return StorageContext.from_defaults(vector_store=vector_store)


def get_index(collection_name: Optional[str] = None) -> VectorStoreIndex:
    """Load an existing vector index from ChromaDB."""
    storage_context = get_storage_context(collection_name)
    return VectorStoreIndex.from_vector_store(
        storage_context.vector_store,
        storage_context=storage_context,
    )


# ─── Document Parsing ────────────────────────────────────────

def parse_pdf(file_path: str) -> str:
    """Extract text from PDF using PyMuPDF with OCR fallback."""
    import fitz  # PyMuPDF

    doc = fitz.open(file_path)
    text_parts = []

    for page_num, page in enumerate(doc):
        text = page.get_text("text")
        if text.strip():
            text_parts.append(text)
        else:
            # Fallback: extract as image and OCR
            try:
                mat = fitz.Matrix(2, 2)  # 2x zoom for better OCR
                pix = page.get_pixmap(matrix=mat)
                img_path = f"/tmp/page_{page_num}.png"
                pix.save(img_path)
                ocr_text = ocr_image(img_path)
                if ocr_text:
                    text_parts.append(ocr_text)
            except Exception as e:
                logger.warning(f"OCR failed for page {page_num}", error=str(e))

    doc.close()
    return "\n\n".join(text_parts)


def parse_docx(file_path: str) -> str:
    """Extract text from DOCX using python-docx."""
    from docx import Document as DocxDocument

    doc = DocxDocument(file_path)
    paragraphs = [p.text for p in doc.paragraphs if p.text.strip()]
    tables_text = []
    for table in doc.tables:
        for row in table.rows:
            row_text = " | ".join(cell.text.strip() for cell in row.cells)
            if row_text.strip():
                tables_text.append(row_text)
    return "\n".join(paragraphs + tables_text)


def parse_txt(file_path: str) -> str:
    """Read plain text file."""
    with open(file_path, "r", encoding="utf-8", errors="replace") as f:
        return f.read()


def ocr_image(image_path: str) -> str:
    """Run OCR on an image file using pytesseract."""
    try:
        import pytesseract
        from PIL import Image

        img = Image.open(image_path)
        text = pytesseract.image_to_string(img, lang="eng")
        return text.strip()
    except Exception as exc:
        logger.warning("OCR failed", image=image_path, error=str(exc))
        return ""


def extract_text_from_file(file_path: str) -> tuple[str, int]:
    """
    Extract text from any supported file type.
    Returns (extracted_text, page_count).
    """
    path = Path(file_path)
    ext = path.suffix.lower()

    if ext == ".pdf":
        import fitz
        doc = fitz.open(file_path)
        page_count = len(doc)
        doc.close()
        text = parse_pdf(file_path)
    elif ext == ".docx":
        text = parse_docx(file_path)
        page_count = 1
    elif ext == ".txt":
        text = parse_txt(file_path)
        page_count = 1
    elif ext in {".png", ".jpg", ".jpeg", ".tiff", ".bmp"}:
        text = ocr_image(file_path)
        page_count = 1
    else:
        raise ValueError(f"Unsupported file type: {ext}")

    return text, page_count


def clean_legal_text(text: str) -> str:
    """Clean and normalize extracted legal text."""
    import re

    # Remove excessive whitespace
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r" {2,}", " ", text)
    # Remove page headers/footers (common pattern)
    text = re.sub(r"Page \d+ of \d+", "", text)
    # Fix common OCR errors
    text = text.replace("|", "I")
    return text.strip()


# ─── Indexing Pipeline ───────────────────────────────────────

async def index_document(
    file_path: str,
    metadata: dict,
    collection_name: Optional[str] = None,
) -> dict:
    """
    Full indexing pipeline for a single document.

    Steps:
    1. Extract text (PDF/DOCX/TXT/Image)
    2. Clean text
    3. Create LlamaIndex Document with metadata
    4. Chunk with SentenceSplitter
    5. Embed with HuggingFace BGE
    6. Store in ChromaDB

    Returns:
        dict with text, page_count, chunk_count, doc_hash
    """
    configure_llama_index()

    logger.info("Starting document indexing", path=file_path)

    # Extract text
    raw_text, page_count = extract_text_from_file(file_path)
    cleaned_text = clean_legal_text(raw_text)

    if not cleaned_text:
        raise ValueError("No text could be extracted from the document")

    # Generate document hash for deduplication
    doc_hash = hashlib.sha256(cleaned_text.encode()).hexdigest()

    # Create LlamaIndex Document
    doc = Document(
        text=cleaned_text,
        metadata={
            **metadata,
            "file_path": file_path,
            "doc_hash": doc_hash,
            "page_count": page_count,
            "word_count": len(cleaned_text.split()),
        },
    )

    # Chunk the document
    splitter = SentenceSplitter(
        chunk_size=app_settings.llama_index_chunk_size,
        chunk_overlap=app_settings.llama_index_chunk_overlap,
    )
    nodes = splitter.get_nodes_from_documents([doc])
    chunk_count = len(nodes)

    logger.info("Document chunked", chunks=chunk_count)

    # Index into ChromaDB (run in thread pool to not block event loop)
    storage_context = get_storage_context(collection_name)
    await asyncio.to_thread(
        VectorStoreIndex,
        nodes,
        storage_context=storage_context,
        show_progress=False,
    )

    logger.info(
        "Document indexed successfully",
        chunks=chunk_count,
        pages=page_count,
        hash=doc_hash[:8],
    )

    return {
        "text": cleaned_text,
        "page_count": page_count,
        "chunk_count": chunk_count,
        "word_count": len(cleaned_text.split()),
        "doc_hash": doc_hash,
    }


async def index_seed_documents(seed_dir: str = "./seed_data") -> None:
    """
    Index all seed legal documents from the seed_data directory.
    Called once during initial setup.
    """
    seed_path = Path(seed_dir)
    if not seed_path.exists():
        logger.info("No seed data directory found, skipping seed indexing")
        return

    for file_path in seed_path.rglob("*"):
        if file_path.suffix.lower() in {".pdf", ".txt", ".docx"}:
            try:
                metadata = {
                    "source": file_path.stem,
                    "category": "seed_legal_document",
                    "file_name": file_path.name,
                }
                await index_document(str(file_path), metadata)
                logger.info("Seed document indexed", file=file_path.name)
            except Exception as exc:
                logger.error("Failed to index seed document", file=str(file_path), error=str(exc))
