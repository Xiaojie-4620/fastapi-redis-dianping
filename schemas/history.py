from typing import List

from pydantic import BaseModel, ConfigDict, Field
from schemas.news import NewsItems
from datetime import datetime

class HistoryAddRequest(BaseModel):
    news_id: int = Field(..., alias='newsId')

class HistoryItems(NewsItems):

    view_time: datetime = Field(alias="viewTime")

    model_config = ConfigDict(
        populate_by_name=True,
        from_attributes=True
    )

class HistoryListResponse(BaseModel):
    list: List[HistoryItems]
    total: int
    has_more: bool = Field(alias="hasMore")

    model_config = ConfigDict(
            populate_by_name=True,
            from_attributes=True
        )