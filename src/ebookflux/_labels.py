"""Localized display labels shared by exporters."""

from dataclasses import dataclass

_TRANSLATIONS = {
    'en-us': (
        'Cover',
        'Title page',
        'Body text',
        'Author: ',
        'Producer: ',
        'Publisher: ',
        ', ',
        'Contents',
        'Landmarks',
    ),
    'zh-cn': ('封面', '扉页', '正文', '作者：', '制作：', '发行：', '、', '目录', '阅读导航'),
}


@dataclass(frozen=True, slots=True)
class Labels:
    """Display labels selected by language, defaulting to en-US."""

    cover: str
    title_page: str
    text: str
    author: str
    producer: str
    publisher: str
    name_separator: str
    toc: str
    landmarks: str

    @classmethod
    def for_language(cls, language: str = 'en-US') -> 'Labels':
        return cls(*_TRANSLATIONS.get(language.lower(), _TRANSLATIONS['en-us']))
