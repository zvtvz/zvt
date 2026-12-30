# -*- coding: utf-8 -*-
import os

import pandas as pd

from zvt.contract.api import df_to_db
from zvt.contract.recorder import Recorder
from zvt.domain.misc.crowd_attention import CrowdAttention

API_DOCS = (
    "https://assetfeed.com/market-data/api?utm_source=github&utm_medium=pr&utm_campaign=integrations&utm_content=zvt"
)


class AssetFeedError(Exception):
    pass


class AssetFeedCrowdAttentionRecorder(Recorder):
    """
    Record daily mention counts and sentiment from AssetFeed, one row per asset and day.

    Set the environment variable ASSETFEED_API_KEY, then::

        >>> AssetFeedCrowdAttentionRecorder(codes=["BTC", "ETH"]).run()
        >>> CrowdAttention.query_data(provider="assetfeed", codes=["BTC"])

    codes are coin symbols for asset_class="crypto", tickers for "stock" and "etf".
    The data is delayed, so the latest day can be the day before yesterday. Each run reads the last 7 days;
    pass days= (3, 7, 14, 30, 90, 180 or 365) to ask for another period, if your key allows it.

    API reference: see API_DOCS in this module.
    """

    provider = "assetfeed"
    data_schema = CrowdAttention
    url = "https://api.assetfeed.com/api/v2/get_chart_data"

    def __init__(self, codes=None, asset_class="crypto", days=7, force_update=True, sleeping_time=1) -> None:
        if not codes:
            raise ValueError("pass codes, e.g. AssetFeedCrowdAttentionRecorder(codes=['BTC']).run()")
        api_key = os.environ.get("ASSETFEED_API_KEY", "").strip()
        if not api_key:
            raise ValueError(f"set the environment variable ASSETFEED_API_KEY, see {API_DOCS}")

        super().__init__(force_update=force_update, sleeping_time=sleeping_time)
        self.api_key = api_key
        self.codes = [codes] if isinstance(codes, str) else list(codes)
        self.asset_class = asset_class
        self.days = days

    def fetch(self, code, kind):
        response = self.http_session.get(
            self.url,
            params={"class": self.asset_class, "identifier": code, "kind": kind, "days": self.days},
            headers={"Authorization": f"Bearer {self.api_key}"},
            timeout=30,
        )
        try:
            body = response.json()
        except ValueError:
            body = {}
        if response.status_code != 200 or not body.get("success"):
            plain = {
                401: "AssetFeed rejected the key, check ASSETFEED_API_KEY",
                403: f"the key does not allow {self.days} days of history",
                402: "the request limit of the key is reached",
                429: "the request limit of the key is reached",
            }
            message = (
                plain.get(response.status_code)
                or (body.get("error") or {}).get("message")
                or body.get("message")
                or response.reason
            )
            raise AssetFeedError(f"AssetFeed returned {response.status_code} for {code} {kind}: {message}")
        return body["data"]

    def record(self, code):
        mentions = self.fetch(code, "mentions")
        index = self.fetch(code, "index")

        days = {point["date"]: {"mentions": point["value"]} for point in mentions["series"]}
        for point in index["series"]:
            days.setdefault(point["date"], {})["sentiment"] = point["value"]

        entity_id = f"{self.asset_class}_assetfeed_{code.upper()}"
        rows = [
            {
                "id": f"{entity_id}_{day}",
                "entity_id": entity_id,
                "timestamp": pd.Timestamp(day),
                "code": code.upper(),
                "name": mentions["asset"]["name"],
                "asset_class": self.asset_class,
                "mentions": values.get("mentions"),
                # None stays empty in the database: it is not a zero
                "sentiment": values.get("sentiment"),
            }
            for day, values in sorted(days.items())
        ]
        df_to_db(
            df=pd.DataFrame(rows),
            data_schema=self.data_schema,
            provider=self.provider,
            force_update=self.force_update,
        )

    def run(self):
        for position, code in enumerate(self.codes):
            if position:
                self.sleep()
            self.record(code)
            self.logger.info(f"recorded crowd attention for {code}")


# the __all__ is generated
__all__ = ["AssetFeedError", "AssetFeedCrowdAttentionRecorder"]
