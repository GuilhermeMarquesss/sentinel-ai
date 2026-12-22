# 0002. Local retrieval and durable source evidence

Accepted for Phase 2.

Explicit retrieval preserves prompt-only runs. Ingestion stores the exact text and its UTF-8 SHA-256 in a transaction with the chunks. Reposting identical content, source, category, media type and encoder reuses the document ID. Edited versions coexist and can both match. There is no latest-version or deletion policy.

Use sentence-transformers/all-MiniLM-L6-v2 revision c9745ed1d9f207416be6d2e6f8de32d1f16199bf on CPU with normalized 384-dimensional vectors. The encoder runs serially per process, with one model copy in each of the API and worker. The initial download is separate from runtime. Model changes require re-ingestion. The tokenizer can truncate long questions and unusually dense text.

Use up to 240 Unicode code points per span, preferring a space boundary after 160, with 32 characters of overlap. Offsets are zero-based and end-exclusive. PostgreSQL extracts quotes directly from the stored source. Exact pgvector cosine distance search applies metadata and encoder constraints with a provisional similarity floor of 0.35. Ties use document ID then start offset. Exact scans suit a small corpus. Revisit approximate indexing and threshold calibration with larger evaluation data.

The retrieval node checkpoints ranked hits before generation. The worker writes that snapshot with the terminal result. Source, ID, digest, offsets, quote, encoder and score originate in storage. The generator cannot add citations to the evidence array. This gives provenance for supplied context without proving that generated statements follow from it.

Documents and text output remain untrusted. Prompt instructions to ignore embedded commands are insufficient as a security control. Filters provide no authorization. The API limits validated text length after JSON parsing, with no transport-level body cap or rate limiting. Ingestion is synchronous and CPU intensive. Keep services private and use only synthetic content.
