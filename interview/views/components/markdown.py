import re

_SPECIAL = re.compile(r"([\\`*_{}\[\]()#+\-.!|<>~$:])")
_CODE_SPAN = re.compile(r"(`[^`\n]+`)")


def escape_markdown(text: str, keep_code: bool = False) -> str:
    """Escape Markdown in LLM-produced text (CV profile, answer options), so widgets render it as plain text.
    With `keep_code`, inline code spans (`like_this`) stay code: their content is literal anyway."""
    if not keep_code:
        return _SPECIAL.sub(r"\\\1", text)
    return "".join(part if _CODE_SPAN.fullmatch(part) else _SPECIAL.sub(r"\\\1", part)
                   for part in _CODE_SPAN.split(text))
