from typing import Literal

from pydantic import BaseModel, Field


class TocEntry(BaseModel):
    level: int
    title: str
    page: int  # 1-based


class ParsedTable(BaseModel):
    page: int  # 1-based
    index: int  # table index on the page
    rows: list[list[str | None]]


class ParsedPage(BaseModel):
    number: int  # 1-based
    text: str
    method: Literal["text", "ocr", "empty"]
    width: float
    height: float
    tables: list[ParsedTable] = Field(default_factory=list)


class ParsedDocument(BaseModel):
    filename: str
    page_count: int
    metadata: dict[str, str] = Field(default_factory=dict)
    toc: list[TocEntry] = Field(default_factory=list)
    pages: list[ParsedPage] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)

    @property
    def full_text(self) -> str:
        return "\n\n".join(p.text for p in self.pages if p.text)
