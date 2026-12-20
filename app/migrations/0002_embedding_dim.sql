-- 0002: embedding dimension follows the chosen local model
-- Model: sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2 (384-dim, fastembed/ONNX, CPU).
-- Existing embeddings are null at this point, so the type change loses nothing.
drop index if exists filing_chunks_embedding;
alter table filing_chunks alter column embedding type vector(384) using null;
create index if not exists filing_chunks_embedding on filing_chunks using hnsw (embedding vector_cosine_ops);
-- filter helpers for hybrid search
create index if not exists filing_chunks_embedding_model on filing_chunks (embedding_model);
-- language-neutral full-text index: the stored tsv uses the English config (stems English);
-- 'simple' matches German/French words exactly, so hybrid search ORs both
create index if not exists filing_chunks_tsv_simple on filing_chunks using gin (to_tsvector('simple', content));
