"""Localized navigation labels shared by exporters."""

from dataclasses import dataclass

_TRANSLATIONS = {
    'en-us': ('Cover', 'Title page', 'Body text'),
    'zh-cn': ('封面', '扉页', '正文'),
}


@dataclass(frozen=True, slots=True)
class Labels:
    """Navigation labels selected by language, defaulting to en-US."""

    cover: str
    title_page: str
    text: str

    @classmethod
    def for_language(cls, language: str = 'en-US') -> 'Labels':
        return cls(*_TRANSLATIONS.get(language.lower(), _TRANSLATIONS['en-us']))
