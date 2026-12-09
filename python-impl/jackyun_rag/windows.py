"""Digest helper for checked-in citation windows."""
import hashlib


def signature(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()
