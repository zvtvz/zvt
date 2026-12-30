# -*- coding: utf-8 -*-
from sqlalchemy import Column, String, Integer, Float
from sqlalchemy.orm import declarative_base

from zvt.contract import Mixin
from zvt.contract.register import register_schema

CrowdAttentionBase = declarative_base()


class CrowdAttention(CrowdAttentionBase, Mixin):
    #: daily crowd attention of an asset: how much it is talked about and how bullish the posts are
    __tablename__ = "crowd_attention"

    code = Column(String(length=32))
    name = Column(String(length=128))
    #: crypto, stock, etf ...
    asset_class = Column(String(length=16))
    #: number of mentions on that day
    mentions = Column(Integer)
    #: 0 = very bearish, 100 = very bullish; empty when there were too few posts to tell
    sentiment = Column(Float)


register_schema(db_name="crowd_attention", schema_base=CrowdAttentionBase)


# the __all__ is generated
__all__ = ["CrowdAttention"]
