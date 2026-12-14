# -*- coding: utf-8 -*-
import logging
import smtplib

from zvt import zvt_config
from zvt.informer.informer import EmailInformer


class _Boom(Exception):
    pass


def _formatted(caplog):
    #: what a real handler does with every record; raises when args do not fit the message
    return [record.getMessage() for record in caplog.records]


def test_email_failure_is_logged_with_its_cause(monkeypatch, caplog):
    for key in ("smtp_host", "smtp_port", "email_username", "email_password"):
        monkeypatch.setitem(zvt_config, key, "x")

    class FakeSMTP:
        def __init__(self, *args, **kwargs):
            pass

        def connect(self, *args, **kwargs):
            pass

        def login(self, *args, **kwargs):
            raise _Boom("bad credentials")

        def sendmail(self, *args, **kwargs):
            raise _Boom("bad credentials")

        def quit(self):
            raise _Boom("already closed")

    monkeypatch.setattr(smtplib, "SMTP_SSL", FakeSMTP)

    with caplog.at_level(logging.ERROR):
        EmailInformer().send_message_("a@example.com", "title", "body")

    messages = _formatted(caplog)
    assert any("send email failed" in m and "bad credentials" in m for m in messages)
    assert any("smtp_client quit failed" in m and "already closed" in m for m in messages)
