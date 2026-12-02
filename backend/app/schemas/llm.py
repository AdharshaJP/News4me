"""Validation schemas for LLM output. Nothing from a model is stored or shown unvalidated."""
from pydantic import BaseModel, Field


class SummaryLLM(BaseModel):
    summary: str = Field(min_length=10, max_length=1500)


class EditionStoryLLM(BaseModel):
    article_id: str
    summary: str = Field(min_length=10, max_length=1500)
    why_it_matters: str = Field(default="", max_length=500)


class EditionLLM(BaseModel):
    stories: list[EditionStoryLLM]


class ExplanationItem(BaseModel):
    article_id: str
    why_recommended: str = Field(min_length=5, max_length=300)


class ExplainLLM(BaseModel):
    explanations: list[ExplanationItem]


class WhatChangedLLM(BaseModel):
    has_meaningful_change: bool = True
    yesterday: str = Field(default="", max_length=800)
    today: str = Field(default="", max_length=800)
    new: str = Field(default="", max_length=800)
    still_unclear: str = Field(default="", max_length=600)


class TranslatedItem(BaseModel):
    id: str
    text: str = Field(min_length=1, max_length=4000)


class TranslateLLM(BaseModel):
    items: list[TranslatedItem]
