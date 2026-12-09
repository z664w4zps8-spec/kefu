"""进程启动最早执行：规避 FAISS / torch 等多份 OpenMP 冲突"""

from __future__ import annotations

import os

# 必须在 import faiss / numpy OpenMP 绑定之前设置
os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
