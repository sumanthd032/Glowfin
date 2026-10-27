---
title: Local models
description: The search and checking models Glowfin runs on your machine, and the alternatives.
sidebar:
  order: 9
---

Glowfin runs these models on the CPU with ONNX Runtime; no GPU or PyTorch is needed. Each is
pinned to an exact revision of its Hugging Face repository, downloaded once
(`glowfin models pull`, or automatically on first use) and loaded from the local cache after
that. `glowfin models list` shows which are cached.

<!-- generated:models -->

| Model | What Glowfin uses it for | File |
|---|---|---|
| [`jinaai/jina-embeddings-v2-small-en`](https://huggingface.co/jinaai/jina-embeddings-v2-small-en/tree/44e7d1d6caec8c883c2d4b207588504d519788d0) | embeds code and text for semantic search | `model.onnx` |
| [`cross-encoder/ms-marco-MiniLM-L-6-v2`](https://huggingface.co/cross-encoder/ms-marco-MiniLM-L6-v2/tree/233902d25c440f23af6f7d6e94d2946bac0bee0a) | reranks search results | `onnx/model_O2.onnx` |
| [`Alibaba-NLP/gte-reranker-modernbert-base`](https://huggingface.co/Alibaba-NLP/gte-reranker-modernbert-base/tree/f7481e6055501a30fb19d090657df9ec1f79ab2c) | re-scores the best search results (trained on code as well as text) | `onnx/model_int8.onnx` |
| [`cross-encoder/nli-deberta-v3-small`](https://huggingface.co/cross-encoder/nli-deberta-v3-small/tree/fa2804872c3b4bd748f38c0185cc85775361e735) | checks answers and doc claims against the code | `onnx/model_O2.onnx` |

Alternatives you can choose by name:

| Model | What it does | File |
|---|---|---|
| [`jinaai/jina-embeddings-v2-base-code`](https://huggingface.co/jinaai/jina-embeddings-v2-base-code/tree/516f4baf13dec4ddddda8631e019b5737c8bc250) | embeds code for semantic search (larger, slower) | `onnx/model_quantized.onnx` |
| [`Alibaba-NLP/gte-modernbert-base`](https://huggingface.co/Alibaba-NLP/gte-modernbert-base/tree/e7f32e3c00f91d699e8c43b53106206bcc72bb22) | embeds code and text for semantic search | `onnx/model.onnx` |

<!-- /generated -->

Choose another model with `embedding_model` in [`[index]`](/docs/reference/configuration/#index)
or `reranker` and `precise_reranker` in
[`[retrieval]`](/docs/reference/configuration/#retrieval). Changing the embedding model means
indexing again, which `glowfin doctor` points out.
