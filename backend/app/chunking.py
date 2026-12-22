def chunk_text(text: str, size: int = 900, overlap: int = 150) -> list[str]:
    """Character windows, preferably split at a word boundary."""
    if not 0 <= overlap < size:
        raise ValueError("Invalid chunk configuration")
    text = " ".join(text.split())
    chunks, start = [], 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            boundary = text.rfind(" ", start + size // 2, end)
            if boundary > start + overlap:
                end = boundary
        chunk = text[start:end].strip()
        if chunk:
            chunks.append(chunk)
        if end == len(text):
            break
        next_start = max(start + 1, end - overlap)
        if next_start < len(text) and text[next_start - 1] != " ":
            boundary = text.find(" ", next_start, end)
            if boundary != -1:
                next_start = boundary + 1
        start = next_start
    return chunks
