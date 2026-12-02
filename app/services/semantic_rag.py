"""
Dense Semantic RAG Service.

Combines:
- High-dimensional dense vector embeddings
- Semantic cosine similarity search
- Provenance and reliability-weighted re-ranking
- Concept-scoped and global knowledge retrieval
- SQLite embedding caching for instant reloads
"""
import hashlib
import json
import math
import re
import time
from collections import Counter
from pathlib import Path
from typing import Dict, List, Optional, Union, Any

from app.models.concept import KnowledgeChunk
from app.models.rag import ScoredChunk, RetrievalQuery, RetrievalResult, IngestionSummary
from app.services.embedding_service import (
    BaseEmbeddingService,
    get_default_embedding_service,
    cosine_similarity,
)
from app.services.student_repository import StudentRepository


class SemanticRAGService:
    """Retrieval-Augmented Generation service powered by dense semantic vectors."""

    def __init__(
        self,
        knowledge_file: Path,
        embedding_service: Optional[BaseEmbeddingService] = None,
        repository: Optional[StudentRepository] = None,
    ):
        self.knowledge_file = Path(knowledge_file)
        self.embedding_service = embedding_service or get_default_embedding_service()
        self.repository = repository

        self.chunks_by_id: Dict[str, KnowledgeChunk] = {}
        self.chunks_by_concept: Dict[str, List[KnowledgeChunk]] = {}
        self.chunk_vectors: Dict[str, List[float]] = {}
        self.chunk_metadata: Dict[str, Dict[str, Any]] = {}

        self.load_and_index()

    def _hash_content(self, chunk: KnowledgeChunk) -> str:
        raw = f"{chunk.id}|{chunk.concept_id}|{chunk.content}|{chunk.source_title}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def load_and_index(self) -> None:
        """Load knowledge chunks and compute/load dense embeddings."""
        if not self.knowledge_file.exists():
            raise FileNotFoundError(f"Knowledge file not found: {self.knowledge_file}")

        with open(self.knowledge_file, "r", encoding="utf-8") as f:
            raw_data = json.load(f)

        self.chunks_by_id.clear()
        self.chunks_by_concept.clear()

        # Group and index chunks
        for entry in raw_data:
            chunk = KnowledgeChunk(**entry)
            self.chunks_by_id[chunk.id] = chunk
            self.chunks_by_concept.setdefault(chunk.concept_id, []).append(chunk)

        # Check cached embeddings from SQLite
        cached_embeddings: Dict[str, Dict] = {}
        if self.repository is not None:
            cached_embeddings = self.repository.load_chunk_embeddings(
                provider_name=self.embedding_service.provider_name
            )

        # Compute embeddings for any missing or changed chunks
        for chunk in self.chunks_by_id.values():
            c_hash = self._hash_content(chunk)
            cached = cached_embeddings.get(chunk.id)

            if cached and cached.get("content_hash") == c_hash:
                self.chunk_vectors[chunk.id] = cached["embedding"]
            else:
                # Text for embedding includes concept, title, and verified content
                embed_input = f"{chunk.concept_id}: {chunk.source_title}\n{chunk.content}"
                vector = self.embedding_service.embed_text(embed_input)
                self.chunk_vectors[chunk.id] = vector

                if self.repository is not None:
                    self.repository.save_chunk_embedding(
                        chunk_id=chunk.id,
                        concept_id=chunk.concept_id,
                        provider_name=self.embedding_service.provider_name,
                        dimension=self.embedding_service.dimension,
                        embedding=vector,
                        content_hash=c_hash,
                    )

    _STOPWORDS = frozenset({
        "a", "an", "and", "are", "as", "at", "be", "by", "do", "does", "from",
        "how", "into", "is", "it", "of", "on", "or", "python", "that", "the",
        "this", "to", "using", "what", "when", "where", "which", "with", "work",
    })

    def _tokenize(self, text: str) -> List[str]:
        """Extract domain-aware tokens including split identifiers and Python operators."""
        if not text:
            return []
        tokens = re.findall(
            r"==|!=|<=|>=|//|\*\*|\+=|-=|\*=|[a-z0-9]+|[=%<>+\-*/]",
            text.lower(),
        )
        return [
            t for t in tokens
            if (len(t) > 1 or t in {"=", "%", "<", ">", "+", "-", "*", "/"})
            and t not in self._STOPWORDS
        ]

    def _compute_bm25_scores(
        self, query: str, candidates: List[KnowledgeChunk], k1: float = 1.5, b: float = 0.75
    ) -> Dict[str, float]:
        """Compute Okapi BM25 lexical scores across the candidate chunk pool."""
        q_tokens = self._tokenize(query)
        if not q_tokens or not candidates:
            return {}

        doc_tokens: Dict[str, List[str]] = {}
        doc_tfs: Dict[str, Counter] = {}
        df: Counter = Counter()

        for chunk in candidates:
            concept_words = chunk.concept_id.replace(".", " ").replace("_", " ")
            full_text = f"{concept_words} {chunk.source_title} {chunk.content}"
            toks = self._tokenize(full_text)
            doc_tokens[chunk.id] = toks
            tf = Counter(toks)
            doc_tfs[chunk.id] = tf
            for term in tf.keys():
                df[term] += 1

        num_docs = len(candidates)
        avgdl = sum(len(t) for t in doc_tokens.values()) / max(1, num_docs)
        scores: Dict[str, float] = {}

        unique_q_terms = set(q_tokens)
        for chunk in candidates:
            cid = chunk.id
            dl = len(doc_tokens[cid])
            if dl == 0:
                scores[cid] = 0.0
                continue
            tf_map = doc_tfs[cid]
            score = 0.0
            for term in unique_q_terms:
                freq = tf_map.get(term, 0)
                if freq <= 0:
                    continue
                n_qi = df.get(term, 0)
                idf = math.log(1.0 + (num_docs - n_qi + 0.5) / (n_qi + 0.5))
                denom = freq + k1 * (1.0 - b + b * (dl / max(1.0, avgdl)))
                score += idf * ((freq * (k1 + 1.0)) / denom)
            scores[cid] = round(score, 4)

        return scores

    def retrieve(
        self,
        query: str,
        concept_id: Optional[str] = None,
        top_k: int = 3,
        min_similarity: float = 0.0,
    ) -> RetrievalResult:
        """Perform Hybrid Search (Dense Cosine + Okapi BM25 fused with Reciprocal Rank Fusion)."""
        start_time = time.perf_counter()

        if not query or not query.strip():
            # If query is empty, return concept-scoped chunks directly if available
            fallback_chunks = self.get_concept_ground_truth(concept_id) if concept_id else []
            matches = [
                ScoredChunk(
                    chunk=c,
                    similarity_score=1.0,
                    reliability_weighted_score=c.reliability_score,
                    retrieval_method="lexical",
                    dense_score=0.0,
                    bm25_score=0.0,
                    rrf_score=0.0,
                )
                for c in fallback_chunks[:top_k]
            ]
            return RetrievalResult(
                query=query,
                concept_filter=concept_id,
                matches=matches,
                retrieval_time_ms=(time.perf_counter() - start_time) * 1000,
                embedding_dimension=self.embedding_service.dimension,
            )

        query_vec = self.embedding_service.embed_text(query)

        # Determine candidate chunk pool
        if concept_id and concept_id in self.chunks_by_concept:
            candidates = self.chunks_by_concept[concept_id]
        else:
            candidates = list(self.chunks_by_id.values())

        # 1. Compute dense vector cosine scores & BM25 lexical scores
        dense_scores: Dict[str, float] = {}
        for chunk in candidates:
            chunk_vec = self.chunk_vectors.get(chunk.id)
            if not chunk_vec:
                continue
            dense_scores[chunk.id] = max(0.0, cosine_similarity(query_vec, chunk_vec))

        bm25_scores = self._compute_bm25_scores(query, candidates)

        # 2. Rank lists for Reciprocal Rank Fusion (RRF: 1 / (k + rank))
        k_rrf = 12
        dense_ranked = sorted(dense_scores.keys(), key=lambda cid: dense_scores[cid], reverse=True)
        dense_ranks = {cid: idx for idx, cid in enumerate(dense_ranked, start=1)}

        bm25_nonzero = [cid for cid, val in bm25_scores.items() if val > 0.0]
        bm25_ranked = sorted(bm25_nonzero, key=lambda cid: bm25_scores[cid], reverse=True)
        bm25_ranks = {cid: idx for idx, cid in enumerate(bm25_ranked, start=1)}

        scored_entries: List[tuple] = []
        for chunk in candidates:
            cid = chunk.id
            if cid not in dense_scores:
                continue

            d_sim = dense_scores[cid]
            b_raw = bm25_scores.get(cid, 0.0)
            b_norm = (b_raw / (b_raw + 2.0)) if b_raw > 0.0 else 0.0

            rrf = 1.5 / (k_rrf + dense_ranks[cid])
            if cid in bm25_ranks:
                rrf += 1.0 / (k_rrf + bm25_ranks[cid])

            if b_raw > 0.0:
                sim = min(1.0, max(d_sim * 0.9, 0.60 * d_sim + 0.40 * b_norm))
                method = "hybrid"
            else:
                sim = d_sim
                method = "dense_vector"

            if sim >= min_similarity:
                weighted_score = round(sim * chunk.reliability_score, 4)
                fusion_rank_key = round(weighted_score + (0.35 * rrf * chunk.reliability_score), 6)
                scored = ScoredChunk(
                    chunk=chunk,
                    similarity_score=round(sim, 4),
                    reliability_weighted_score=weighted_score,
                    retrieval_method=method,
                    dense_score=round(d_sim, 4),
                    bm25_score=round(b_raw, 4),
                    rrf_score=round(rrf, 6),
                )
                scored_entries.append((fusion_rank_key, weighted_score, sim, scored))

        # Sort primarily by combined hybrid score + RRF fusion rank, then weighted similarity
        scored_entries.sort(key=lambda item: (item[0], item[1], item[2]), reverse=True)

        top_matches = [item[3] for item in scored_entries[:top_k]]
        elapsed_ms = (time.perf_counter() - start_time) * 1000

        return RetrievalResult(
            query=query,
            concept_filter=concept_id,
            matches=top_matches,
            retrieval_time_ms=elapsed_ms,
            embedding_dimension=self.embedding_service.dimension,
        )

    def get_concept_ground_truth(self, concept_id: str) -> List[KnowledgeChunk]:
        """Return all authoritative chunks directly tied to a concept."""
        return self.chunks_by_concept.get(concept_id, [])

    def format_context_for_prompt(self, chunks: List[ScoredChunk]) -> str:
        """Format retrieved chunks into clean markdown for Socratic LLM grounding."""
        if not chunks:
            return "No specific reference chunks retrieved."

        lines = ["### Verified Subject Ground Truth (Authoritative References):"]
        for idx, item in enumerate(chunks, 1):
            c = item.chunk
            lines.append(f"\n[Reference {idx}: {c.source_title}]")
            lines.append(f"- Reliability Score: {c.reliability_score:.2f} | Semantic Match: {item.similarity_score:.2f}")
            if c.citations:
                lines.append(f"- Citations: {'; '.join(c.citations)}")
            lines.append(f"- Factual Content: {c.content}")

        return "\n".join(lines)

    def ingest_document(
        self,
        file_path: Union[str, Path],
        linker: Optional[Any] = None,
        default_concept_id: str = "py.variables",
    ) -> IngestionSummary:
        """Dynamically ingest a Markdown or PDF document, auto-link to DAG concepts, and index."""
        from app.services.document_ingestion import DocumentIngestionService

        ingestion_service = DocumentIngestionService()
        chunks, summary = ingestion_service.ingest_file(file_path)

        linkage_results = []
        if linker is not None:
            linkage_results = linker.link_batch(chunks)

        # Convert to KnowledgeChunks
        knowledge_chunks = [c.to_knowledge_chunk(fallback_concept_id=default_concept_id) for c in chunks]

        # Compute embeddings
        contents = [kc.content for kc in knowledge_chunks]
        embeddings = self.embedding_service.embed_batch(contents)

        for idx, (doc_chunk, kc, emb) in enumerate(zip(chunks, knowledge_chunks, embeddings)):
            self.chunks_by_id[kc.id] = kc
            if kc.concept_id not in self.chunks_by_concept:
                self.chunks_by_concept[kc.concept_id] = []
            self.chunks_by_concept[kc.concept_id].append(kc)
            self.chunk_vectors[kc.id] = emb

            link_meta = linkage_results[idx] if idx < len(linkage_results) else None
            self.chunk_metadata[kc.id] = {
                "heading_path": " > ".join(doc_chunk.heading_path) if doc_chunk.heading_path else kc.source_title,
                "page_number": doc_chunk.page_number,
                "word_count": doc_chunk.word_count,
                "confidence": link_meta.confidence if link_meta else doc_chunk.metadata.get("linkage_confidence", 0.75),
                "reasoning": link_meta.reasoning if link_meta else f"Linked to {kc.concept_id}.",
            }

            if self.repository is not None:
                h = self._hash_content(kc)
                self.repository.save_chunk_embedding(
                    chunk_id=kc.id,
                    concept_id=kc.concept_id,
                    provider_name=self.embedding_service.provider_name,
                    dimension=self.embedding_service.dimension,
                    embedding=emb,
                    content_hash=h,
                )

        summary.linked_chunks = sum(1 for c in chunks if c.concept_id)
        summary.unlinked_chunks = sum(1 for c in chunks if not c.concept_id)
        return summary

