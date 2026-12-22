"""orjson has unfixed memory errors, so exchange answers must not go through it."""

import json

from ccxt.async_support.base.ws import client as ws_client
from ccxt.base import exchange

import app  # noqa: F401 - switches orjson off


def test_ccxt_reads_answers_with_the_standard_parser():
    assert exchange.json_parser is json
    assert ws_client.json_parser is json
