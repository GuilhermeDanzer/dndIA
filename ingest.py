"""
Script de ingestão: lê o PDF do Livro do Jogador e popula o ChromaDB
para que o RAG do main.py tenha o que consultar.

Roda automaticamente pelo setup.bat. Pode ser executado manualmente:
    python ingest.py
"""
import os
import sys
from pathlib import Path

from langchain_community.document_loaders import PyPDFLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_chroma import Chroma

from main import OllamaEmbeddingsCompat

PDF_PATH = "dd-5e-livro-do-jogador-fundo-branco-biblioteca-elfica.pdf"
PERSIST_DIR = "./chroma_db"
EMBED_MODEL = "nomic-embed-text"


def already_ingested(persist_dir: str) -> bool:
    """Heurística: se a coleção já existe e tem documentos, pulamos."""
    try:
        embeddings = OllamaEmbeddingsCompat(model=EMBED_MODEL)
        store = Chroma(persist_directory=persist_dir, embedding_function=embeddings)
        # _collection.count() devolve o número de embeddings já gravados
        return store._collection.count() > 0
    except Exception:
        return False


def main():
    if not Path(PDF_PATH).exists():
        print(f"[ingest] PDF nao encontrado: {PDF_PATH}")
        print("[ingest] Coloque o PDF na raiz do projeto e rode novamente.")
        sys.exit(1)

    if already_ingested(PERSIST_DIR):
        print("[ingest] ChromaDB ja contem dados. Pulando ingestao.")
        print("[ingest] (Apague a pasta chroma_db/ se quiser reprocessar.)")
        return

    print(f"[ingest] Carregando PDF: {PDF_PATH} ...")
    loader = PyPDFLoader(PDF_PATH)
    docs = loader.load()
    print(f"[ingest] {len(docs)} paginas carregadas.")

    print("[ingest] Dividindo em chunks ...")
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=1000,
        chunk_overlap=150,
        separators=["\n\n", "\n", ". ", " ", ""],
    )
    chunks = splitter.split_documents(docs)
    print(f"[ingest] {len(chunks)} chunks gerados.")

    print(f"[ingest] Gerando embeddings com '{EMBED_MODEL}' (pode demorar alguns minutos)...")
    embeddings = OllamaEmbeddingsCompat(model=EMBED_MODEL)

    os.makedirs(PERSIST_DIR, exist_ok=True)
    Chroma.from_documents(
        documents=chunks,
        embedding=embeddings,
        persist_directory=PERSIST_DIR,
    )
    print(f"[ingest] OK! Base vetorial salva em {PERSIST_DIR}/")


if __name__ == "__main__":
    main()
