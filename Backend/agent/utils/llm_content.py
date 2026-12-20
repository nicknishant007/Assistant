"""Normalize LangChain message content across provider response formats."""


def message_content_to_text(content) -> str:
    """Extract text from a string or a sequence of LangChain content blocks."""
    return _content_text(content).strip()


def _content_text(content) -> str:
    if isinstance(content, str):
        return content

    if isinstance(content, dict):
        text = content.get("text")
        if isinstance(text, str):
            return text
        nested_content = content.get("content")
        if nested_content is not None:
            return _content_text(nested_content)
        return ""

    if isinstance(content, (list, tuple)):
        return "".join(_content_text(part) for part in content)

    text = getattr(content, "text", None)
    if isinstance(text, str):
        return text

    raise TypeError(
        f"Unsupported LLM response content type: {type(content).__name__}"
    )
