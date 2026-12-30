# -*- coding: utf-8 -*-
import datetime

import pandas as pd
import pytest

from zvt.contract.api import get_db_session
from zvt.domain import CrowdAttention
from zvt.recorders.assetfeed import AssetFeedCrowdAttentionRecorder, AssetFeedError


def window(end_offset=2):
    """7 days ending the day before yesterday"""
    end = datetime.date.today() - datetime.timedelta(days=end_offset)
    return [(end - datetime.timedelta(days=6 - i)).isoformat() for i in range(7)]


def payload(kind, days, values):
    return {
        "success": True,
        "data": {
            "asset": {"class": "crypto", "identifier": "bitcoin", "name": "Bitcoin"},
            "kind": kind,
            "days": 7,
            "series": [{"date": day, "value": value} for day, value in zip(days, values)],
        },
        "meta": None,
    }


class FakeResponse:
    def __init__(self, body, status_code=200):
        self.body = body
        self.status_code = status_code
        self.reason = "Error"

    def json(self):
        return self.body


class FakeSession:
    def __init__(self, days, mentions, sentiment):
        self.responses = {
            "mentions": FakeResponse(payload("mentions", days, mentions)),
            "index": FakeResponse(payload("index", days, sentiment)),
        }
        self.calls = []

    def get(self, url, params, headers, timeout):
        self.calls.append((url, params, headers))
        return self.responses[params["kind"]]

    def close(self):
        pass


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.setenv("ASSETFEED_API_KEY", "test-key")
    session = get_db_session(provider="assetfeed", data_schema=CrowdAttention)
    session.query(CrowdAttention).delete()
    session.commit()


def run(http_session, codes=("BTC",)):
    recorder = AssetFeedCrowdAttentionRecorder(codes=list(codes), sleeping_time=0)
    recorder.http_session = http_session
    recorder.run()


def query():
    return CrowdAttention.query_data(provider="assetfeed", codes=["BTC"], order=CrowdAttention.timestamp.asc())


def test_record_and_query():
    days = window()
    http_session = FakeSession(days, [10, 20, 30, 40, 50, 60, 70], [41, 42, 43, 44, 45, 46, 47])

    run(http_session)

    df = query()
    assert df["timestamp"].tolist() == [pd.Timestamp(day) for day in days]
    assert df["mentions"].tolist() == [10, 20, 30, 40, 50, 60, 70]
    assert df["sentiment"].tolist() == [41, 42, 43, 44, 45, 46, 47]
    assert df["name"].iloc[0] == "Bitcoin"
    assert df["entity_id"].iloc[0] == "crypto_assetfeed_BTC"

    assert [params["kind"] for _, params, _ in http_session.calls] == ["mentions", "index"]
    for url, params, headers in http_session.calls:
        assert url == "https://api.assetfeed.com/api/v2/get_chart_data"
        assert (params["class"], params["identifier"], params["days"]) == ("crypto", "BTC", 7)
        assert headers == {"Authorization": "Bearer test-key"}


def test_null_sentiment_is_not_zero():
    http_session = FakeSession(window(), [10, 20, 30, 40, 50, 60, 70], [60, 60, 60, None, 60, 60, None])

    run(http_session)

    df = query()
    assert df["sentiment"].isna().tolist() == [False, False, False, True, False, False, True]
    assert df["sentiment"].mean() == 60


def test_second_run_refreshes_without_duplicates():
    run(FakeSession(window(end_offset=3), [1] * 7, [50] * 7))
    run(FakeSession(window(), [2] * 7, [None] * 7))

    df = query()
    assert len(df) == 8
    assert df["mentions"].tolist() == [1, 2, 2, 2, 2, 2, 2, 2]
    assert df["sentiment"].iloc[0] == 50
    assert df["sentiment"].iloc[1:].isna().all()


def test_api_error_stores_nothing():
    http_session = FakeSession(window(), [1] * 7, [50] * 7)
    http_session.responses["index"] = FakeResponse(
        {"success": False, "error": {"code": "unavailable", "message": "No crypto found"}}, status_code=422
    )

    with pytest.raises(AssetFeedError, match="422.*No crypto found"):
        run(http_session)

    assert query() is None or query().empty


def test_key_and_codes_are_required(monkeypatch):
    with pytest.raises(ValueError, match="codes"):
        AssetFeedCrowdAttentionRecorder()

    monkeypatch.delenv("ASSETFEED_API_KEY")
    with pytest.raises(ValueError, match="ASSETFEED_API_KEY"):
        AssetFeedCrowdAttentionRecorder(codes=["BTC"])


@pytest.mark.parametrize(
    "status, expected",
    [
        (401, "rejected the key"),
        (403, "does not allow 7 days of history"),
        (402, "request limit of the key is reached"),
        (429, "request limit of the key is reached"),
    ],
)
def test_key_and_limit_errors_are_explained(status, expected):
    http_session = FakeSession(window(), [1] * 7, [50] * 7)
    http_session.responses["mentions"] = FakeResponse({"success": False}, status_code=status)

    with pytest.raises(AssetFeedError, match=expected):
        run(http_session)
