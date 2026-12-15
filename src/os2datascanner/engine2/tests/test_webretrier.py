# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

import unittest
from unittest.mock import Mock
import requests

from datetime import datetime, timedelta, timezone
from email.utils import format_datetime

from os2datascanner.engine2.utilities.backoff import (
        MAX_RETRY_AFTER, WebRetrier, retry_after_seconds)
from parameterized import parameterized


class TestWebRetrier(unittest.TestCase):
    Retry_Codes = WebRetrier.RETRY_CODES

    def setUp(self):
        self.retrier = WebRetrier()

    @parameterized.expand([(code,) for code in Retry_Codes])
    def test_should_retry(self, value):
        """Provided one of WebRetrier's RETRY_CODES, should_retry should return True."""
        ex = requests.exceptions.HTTPError(
            response=Mock(status_code=value),
            request=Mock()
        )
        self.assertTrue(self.retrier._should_retry(ex),
                        f"status code {value} should have triggered a retry")

    def test_should_not_retry(self):
        """Provided an HTTP code that is not a part of WebRetrier's RETRY_CODES, should_not_retry
        should return False."""
        ex = requests.exceptions.HTTPError(
            response=Mock(status_code=100),
            request=Mock()
        )
        self.assertFalse(self.retrier._should_retry(ex))

    def test_test_return_value_with_retry_code(self):
        """Provided on of WebRetrier's RETRY_CODES, raises an HTTP error exception as
        expected and passes."""
        response = requests.Response()
        response.status_code = 503
        with self.assertRaises(requests.exceptions.HTTPError):
            self.retrier._test_return_value(response)

    def test_test_return_value_with_response(self):
        """Successful HTTP responses are not treated as back-off errors."""
        response = requests.Response()
        response.status_code = 200
        try:
            self.retrier._test_return_value(response)
        except requests.exceptions.HTTPError:
            self.fail("a successful HTTP response was treated as an error")

    @parameterized.expand([
            (requests.exceptions.Timeout("The operation timed out"),),
            (requests.exceptions.SSLError("Unable to open a TLS connection"),),
    ])
    def test_exception_handling(self, ex):
        """WebRetrier understands and handles common timeout exceptions."""
        first_call = True

        def _operation():
            nonlocal first_call
            try:
                if first_call:
                    raise ex
            finally:
                first_call = False
            return True

        self.assertEqual(
                WebRetrier().run(_operation),
                True,
                "operation was not successfully completed")


NOW = datetime(2026, 12, 9, 12, 0, 0, tzinfo=timezone.utc)


class TestRetryAfter(unittest.TestCase):
    @parameterized.expand([
        ("seconds", "120", 120.0),
        ("an HTTP date", format_datetime(NOW + timedelta(seconds=90), usegmt=True), 90.0),
        ("a date more than a day away is capped", format_datetime(
                NOW + timedelta(days=2), usegmt=True), MAX_RETRY_AFTER),
        ("a date in the past means now", format_datetime(
                NOW - timedelta(minutes=5), usegmt=True), 0.0),
        ("negative seconds mean now", "-5", 0.0),
        ("too many seconds are capped", "99999999", MAX_RETRY_AFTER),
    ])
    def test_values(self, _name, raw, expected):
        self.assertEqual(retry_after_seconds(raw, now=NOW), expected)

    @parameterized.expand([("nonsense",), ("inf",), ("nan",), ("",)])
    def test_unreadable_values_fall_back(self, raw):
        self.assertIsNone(retry_after_seconds(raw, now=NOW))
