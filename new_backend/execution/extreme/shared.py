"""EXtreme-owned shared helpers.

These helpers are intentionally copied into the EXtreme package so the
executor no longer depends on the Selenium/Playwright/Cypress executor package
for action normalization, key mapping, or locator parsing.
"""

from __future__ import annotations

from dataclasses import dataclass
import re


_XPATH_CONCATENATED_WITH_INDEX = re.compile(r"^//[^(\s]+\s+\((//[^)]+)\)\[(\d+)\]$")
_XPATH_CONCATENATED_SIMPLE = re.compile(r"^//[^(\s]+\s+\((//[^)]+)\)$")

_ACTION_ALIAS_MAP = {
    "DOUBLECLICK": "DOUBLE_CLICK",
    "RIGHTCLICK": "RIGHT_CLICK",
    "MOUSEOVER": "MOUSE_OVER",
    "MOUSE_HOVER": "MOUSE_OVER",
    "HOVER": "MOUSE_OVER",
    "HOVER_MOUSE_OVER": "MOUSE_OVER",
    "CLEAR_TYPE": "CLEAR_AND_TYPE",
    "TYPE_AND_CLEAR": "CLEAR_AND_TYPE",
    "RADIO": "RADIO_BUTTON",
    "RADIOBUTTON": "RADIO_BUTTON",
    "HANDLE_RADIO": "RADIO_BUTTON",
    "DRAGDROP": "DRAG_AND_DROP",
    "DRAG_&_DROP": "DRAG_AND_DROP",
    "SWITCH_FRAME": "SWITCH_TO_IFRAME",
    "SWITCH_TO_FRAME": "SWITCH_TO_IFRAME",
    "SWITCH_IFRAME": "SWITCH_TO_IFRAME",
    "SWITCH_TO_DEFAULT_FRAME": "SWITCH_TO_DEFAULT_CONTENT",
    "SWITCH_TO_MAIN_CONTENT": "SWITCH_TO_DEFAULT_CONTENT",
    "SWITCH_DEFAULT_CONTENT": "SWITCH_TO_DEFAULT_CONTENT",
    "DEFAULT_CONTENT": "SWITCH_TO_DEFAULT_CONTENT",
    "OPEN": "OPEN_BROWSER",
    "OPEN_PAGE": "OPEN_BROWSER",
    "OPEN_WEBSITE": "OPEN_BROWSER",
    "LAUNCH_BROWSER": "OPEN_BROWSER",
    "SELECT": "CLICK_AND_SELECT",
    "CHOOSE": "CLICK_AND_SELECT",
    "PICK": "CLICK_AND_SELECT",
    "SELECT_OPTION": "CLICK_AND_SELECT",
    "WAIT_PAGE": "WAIT",
    "WAIT_FOR_PAGE": "WAIT",
    "SMARTWAIT": "SMART_WAIT",
    "KEY": "PRESS_KEY",
    "SEND_KEY": "PRESS_KEY",
    "SEND_KEYS": "PRESS_KEY",
    "VERIFY_VALUE": "VERIFY_INPUT_VALUE",
    "VERIFY_INPUT": "VERIFY_INPUT_VALUE",
    "VERIFY_EXIST": "VERIFY_EXISTS",
    "ASSERT_EXISTS": "VERIFY_EXISTS",
    "ASSERT_VISIBLE": "VERIFY_VISIBLE",
    "ASSERT_ENABLED": "VERIFY_ENABLED",
    "VERIFY_URL": "VERIFY_URL_CONTAINS",
    "ASSERT_TEXT": "VERIFY_TEXT",
    "ASSERT_VALUE": "VERIFY_INPUT_VALUE",
    "ASSERT_URL": "VERIFY_URL_CONTAINS",
    "ASSERT_TITLE": "VERIFY_PAGE_TITLE",
    "ASSERT_ATTRIBUTE": "VERIFY_ATTRIBUTE",
    "SCROLLDOWN": "SCROLL_DOWN",
    "SCROLL_UP_PAGE": "SCROLL_UP",
    "SCROLL_DOWN_PAGE": "SCROLL_DOWN",
    "SCROLL_ELEMENT": "SCROLL_TO_ELEMENT",
    "GETTEXT": "GET_TEXT",
    "GET_VALUE_TEXT": "GET_VALUE",
    "READ_TEXT": "GET_TEXT",
    "READ_VALUE": "GET_VALUE",
}

_KEY_ALIAS_MAP = {
    "RETURN": "ENTER",
    "ESC": "ESCAPE",
    "CTRL": "CONTROL",
    "CMD": "META",
    "COMMAND": "META",
    "OPTION": "ALT",
    "SPACEBAR": "SPACE",
    "SPACE_BAR": "SPACE",
    "PGUP": "PAGE_UP",
    "PAGEUP": "PAGE_UP",
    "PGDN": "PAGE_DOWN",
    "PAGEDOWN": "PAGE_DOWN",
    "UP": "ARROW_UP",
    "UPARROW": "ARROW_UP",
    "ARROWUP": "ARROW_UP",
    "DOWN": "ARROW_DOWN",
    "DOWNARROW": "ARROW_DOWN",
    "ARROWDOWN": "ARROW_DOWN",
    "LEFT": "ARROW_LEFT",
    "LEFTARROW": "ARROW_LEFT",
    "ARROWLEFT": "ARROW_LEFT",
    "RIGHT": "ARROW_RIGHT",
    "RIGHTARROW": "ARROW_RIGHT",
    "ARROWRIGHT": "ARROW_RIGHT",
}

_PLAYWRIGHT_KEY_MAP = {
    "CONTROL": "Control",
    "ALT": "Alt",
    "SHIFT": "Shift",
    "META": "Meta",
    "ENTER": "Enter",
    "TAB": "Tab",
    "ESCAPE": "Escape",
    "SPACE": "Space",
    "BACKSPACE": "Backspace",
    "DELETE": "Delete",
    "HOME": "Home",
    "END": "End",
    "PAGE_UP": "PageUp",
    "PAGE_DOWN": "PageDown",
    "ARROW_UP": "ArrowUp",
    "ARROW_DOWN": "ArrowDown",
    "ARROW_LEFT": "ArrowLeft",
    "ARROW_RIGHT": "ArrowRight",
}

_CYPRESS_KEY_MAP = {
    "CONTROL": "{ctrl}",
    "ALT": "{alt}",
    "SHIFT": "{shift}",
    "META": "{meta}",
    "ENTER": "{enter}",
    "TAB": "{tab}",
    "ESCAPE": "{esc}",
    "SPACE": "{space}",
    "BACKSPACE": "{backspace}",
    "DELETE": "{del}",
    "HOME": "{home}",
    "END": "{end}",
    "PAGE_UP": "{pageup}",
    "PAGE_DOWN": "{pagedown}",
    "ARROW_UP": "{uparrow}",
    "ARROW_DOWN": "{downarrow}",
    "ARROW_LEFT": "{leftarrow}",
    "ARROW_RIGHT": "{rightarrow}",
}

_KEY_COMBO_SPLIT_RE = re.compile(r"\s*\+\s*")

_EXPLICIT_PREFIXES = {
    "xpath=": "xpath",
    "css=": "css",
    "id=": "id",
    "name=": "name",
    "link_text=": "link_text",
    "partial_link_text=": "partial_link_text",
    "tag=": "tag",
    "class_name=": "class_name",
}


@dataclass(frozen=True)
class ParsedLocator:
    raw: str
    strategy: str
    value: str

    @property
    def is_xpath(self) -> bool:
        return self.strategy == "xpath"

    @property
    def is_css(self) -> bool:
        return self.strategy == "css"


def clean_xpath(xpath: str | None) -> str | None:
    if xpath is None:
        return xpath

    cleaned = str(xpath).strip()
    if not cleaned:
        return cleaned

    if cleaned.lower().startswith("xpath="):
        cleaned = cleaned[6:].strip()

    match = _XPATH_CONCATENATED_WITH_INDEX.match(cleaned)
    if match:
        return f"({match.group(1)})[{match.group(2)}]"

    match = _XPATH_CONCATENATED_SIMPLE.match(cleaned)
    if match:
        return match.group(1)

    lowered = cleaned.lower()
    relative_xpath_starts = (
        "ancestor::",
        "descendant::",
        "following::",
        "following-sibling::",
        "preceding::",
        "preceding-sibling::",
        "parent::",
        "self::",
        "child::",
        "attribute::",
        "text()",
        "node()",
        "*",
        "@",
    )
    if not cleaned.startswith(("/", ".//", "(", "./", "..")) and not lowered.startswith(relative_xpath_starts):
        cleaned = "//" + cleaned

    return cleaned


def normalize_action_type(action_type: str | None, legacy_select_actions: set[str] | None = None) -> str:
    raw = (action_type or "").upper().strip()
    normalized = re.sub(r"[\s\-/]+", "_", raw)
    normalized = normalized.replace("&", "_&_")
    normalized = re.sub(r"_+", "_", normalized).strip("_")

    if normalized in (legacy_select_actions or set()):
        return "CLICK_AND_SELECT"

    return _ACTION_ALIAS_MAP.get(normalized, normalized)


def normalize_key_name(key_name: str | None) -> str:
    raw = str(key_name or "").strip() or "ENTER"
    if len(raw) == 1:
        return raw

    normalized = re.sub(r"[\s\-]+", "_", raw.upper()).strip("_")
    return _KEY_ALIAS_MAP.get(normalized, normalized)


def parse_key_sequence(key_name: str | None) -> list[str]:
    raw = str(key_name or "").strip() or "ENTER"
    if "+" not in raw:
        return [normalize_key_name(raw)]

    tokens = [segment.strip() for segment in _KEY_COMBO_SPLIT_RE.split(raw) if segment.strip()]
    normalized_tokens = [normalize_key_name(token) for token in tokens]
    return normalized_tokens or ["ENTER"]


def to_playwright_key(key_name: str | None) -> str:
    sequence = parse_key_sequence(key_name)
    mapped_tokens: list[str] = []
    for normalized in sequence:
        if len(normalized) == 1:
            mapped_tokens.append(normalized)
        else:
            mapped_tokens.append(_PLAYWRIGHT_KEY_MAP.get(normalized, normalized))
    return "+".join(mapped_tokens)


def to_cypress_key(key_name: str | None) -> str:
    sequence = parse_key_sequence(key_name)
    mapped_tokens: list[str] = []
    for normalized in sequence:
        if len(normalized) == 1:
            mapped_tokens.append(normalized)
        else:
            mapped_tokens.append(_CYPRESS_KEY_MAP.get(normalized, f"{{{normalized.lower()}}}"))
    return "".join(mapped_tokens)


def parse_locator(locator: str | None) -> ParsedLocator | None:
    raw = str(locator or "").strip()
    if not raw or raw.upper() == "NA":
        return None

    lowered = raw.lower()
    for prefix, strategy in _EXPLICIT_PREFIXES.items():
        if lowered.startswith(prefix):
            return ParsedLocator(raw=raw, strategy=strategy, value=raw[len(prefix):])

    if raw.startswith(("//", "(//", ".//", "./", "../")):
        return ParsedLocator(raw=raw, strategy="xpath", value=clean_xpath(raw) or raw)

    if raw.startswith("#"):
        return ParsedLocator(raw=raw, strategy="id", value=raw[1:])

    if raw.startswith(".") or raw.startswith("["):
        return ParsedLocator(raw=raw, strategy="css", value=raw)

    return ParsedLocator(raw=raw, strategy="css", value=raw)


def to_playwright_selector(locator: str | None) -> str | None:
    parsed = parse_locator(locator)
    if parsed is None:
        return None
    if parsed.strategy == "xpath":
        return f"xpath={parsed.value}"
    if parsed.strategy == "id":
        return f'[id="{parsed.value}"]'
    if parsed.strategy == "name":
        return f'[name="{parsed.value}"]'
    if parsed.strategy == "class_name":
        return f'.{parsed.value}'
    if parsed.strategy == "tag":
        return parsed.value
    return parsed.value
