# embedder.py
# Turns text into embeddings with all-MiniLM-L6-v2, using ONNX Runtime.
# It doesn't need PyTorch, so it uses much less memory.

import numpy as np
import onnxruntime
from huggingface_hub import hf_hub_download
from tokenizers import Tokenizer

MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"
MODEL_VERSION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"  # always use this exact version
MAX_TOKENS = 256  # the model ignores anything after this
BATCH_SIZE = 32   # texts to embed at a time


class Embedder:
    def __init__(self):
        # The files are downloaded once (about 91 MB), then read from this computer.
        model_file = hf_hub_download(MODEL_NAME, "onnx/model.onnx", revision=MODEL_VERSION)
        tokenizer_file = hf_hub_download(MODEL_NAME, "tokenizer.json", revision=MODEL_VERSION)
        self.session = onnxruntime.InferenceSession(
            model_file, providers=["CPUExecutionProvider"])
        self.tokenizer = Tokenizer.from_file(tokenizer_file)
        self.tokenizer.enable_truncation(MAX_TOKENS)
        self.tokenizer.enable_padding()
        self.counter = Tokenizer.from_file(tokenizer_file)  # a copy that never cuts text
        self.counter.no_truncation()
        self.counter.no_padding()

    def count_tokens(self, texts):
        return [len(encoded.ids) for encoded in self.counter.encode_batch(texts)]

    def encode(self, texts):
        """Return one row of 384 numbers for each text."""
        batches = [self.encode_batch(texts[start:start + BATCH_SIZE])
                   for start in range(0, len(texts), BATCH_SIZE)]
        return np.concatenate(batches)

    def encode_batch(self, texts):
        encoded = self.tokenizer.encode_batch(texts)
        ids = np.array([item.ids for item in encoded], dtype=np.int64)
        mask = np.array([item.attention_mask for item in encoded], dtype=np.int64)
        words = self.session.run(None, {
            "input_ids": ids, "attention_mask": mask, "token_type_ids": np.zeros_like(ids),
        })[0]
        # Average the real words, leaving out the padding, then scale each row to length 1.
        real = mask[:, :, np.newaxis]
        averages = (words * real).sum(axis=1) / real.sum(axis=1)
        return averages / np.linalg.norm(averages, axis=1, keepdims=True)
