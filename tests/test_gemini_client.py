import json
import unittest
from unittest.mock import Mock

import requests

from utils.gemini_client import (
    GEMINI_INTERACTIONS_URL,
    GeminiSummaryClient,
    GeminiSummaryError,
    IPv4HTTPAdapter,
    build_gemini_http_client,
    clean_generated_summary,
    is_valid_article_url,
)
from utils.summarizer import generate_article_summary


class FakeResponse:
    def __init__(self, payload=None, error=None):
        self.payload = payload or {}
        self.error = error

    def raise_for_status(self):
        if self.error:
            raise self.error

    def json(self):
        return self.payload


class FakeHttpClient:
    def __init__(self, response):
        self.response = response
        self.calls = []

    def post(self, url, **kwargs):
        self.calls.append((url, kwargs))
        return self.response


class GeminiSummaryClientTests(unittest.TestCase):
    @staticmethod
    def http_error(status, headers=None):
        response = requests.Response()
        response.status_code = status
        response.url = "https://generativelanguage.googleapis.com/v1beta/interactions"
        response.headers.update(headers or {})
        return response

    def test_two_timeouts_open_circuit_and_articles_use_fallback(self):
        http = Mock()
        http.post.side_effect = requests.ReadTimeout("secret-key in raw exception")
        client = GeminiSummaryClient("secret-key", http_client=http)

        with self.assertLogs("cron_push_logger", level="WARNING") as captured:
            for index in range(3):
                summary = generate_article_summary(
                    title="Titre",
                    description="Une description française suffisamment longue pour servir de résumé.",
                    url=f"https://example.com/{index}?token=private-token",
                    language="french",
                    min_characters=10,
                    gemini_client=client,
                )
                self.assertTrue(summary)

        self.assertEqual(http.post.call_count, 2)
        logs = "\n".join(captured.output)
        self.assertIn("category=read_timeout", logs)
        self.assertIn("duration=", logs)
        self.assertIn("circuit opened", logs)
        self.assertNotIn("secret-key", logs)
        self.assertNotIn("private-token", logs)

        new_run = GeminiSummaryClient("secret-key", http_client=http)
        with self.assertRaisesRegex(GeminiSummaryError, "read_timeout"):
            new_run.summarize_discussion("title", "body", [])
        self.assertEqual(http.post.call_count, 3)

    def test_http_auth_billing_and_daily_quota_open_circuit_without_exposing_response(self):
        cases = [
            (401, {"error": {"code": "authentication", "message": "secret-key"}}, "api_key_invalid"),
            (402, {"error": {"code": "payment_required", "message": "secret-key"}}, "payment_required"),
            (403, {"error": {"code": "permission_denied", "message": "secret-key"}}, "permission_denied"),
            (404, {"error": {"code": "model_not_found", "message": "secret-key"}}, "model_not_found"),
            (429, {"error": {"code": "quota_exceeded", "message": "secret-key"}}, "quota_exceeded"),
        ]
        for status, payload, expected_reason in cases:
            with self.subTest(status=status, reason=expected_reason):
                response = self.http_error(status, {"Retry-After": "17"})
                response._content = json.dumps(payload).encode("utf-8")
                http = Mock()
                http.post.return_value = response
                sleeps = []
                client = GeminiSummaryClient("secret-key", http_client=http, sleep_fn=sleeps.append)
                with self.assertLogs("cron_push_logger", level="WARNING") as captured:
                    with self.assertRaisesRegex(GeminiSummaryError, f"HTTP {status}"):
                        client.summarize_discussion("title", "body", [])
                    with self.assertRaisesRegex(GeminiSummaryError, "circuit is open"):
                        client.summarize_discussion("title", "body", [])
                self.assertEqual(http.post.call_count, 1)
                self.assertEqual(sleeps, [])
                logs = "\n".join(captured.output)
                self.assertIn(f"status={status}", logs)
                self.assertIn(f"reason={expected_reason}", logs)
                self.assertIn("retry_after=17", logs)
                self.assertNotIn("secret-key", logs)

    def test_transient_429_rate_limit_retries_with_retry_after_and_succeeds(self):
        rate_limited = self.http_error(429, {"Retry-After": "55"})
        rate_limited._content = json.dumps(
            {"error": {"code": "rate_limit_exceeded", "message": "RPM exceeded secret-key"}}
        ).encode("utf-8")
        http = Mock()
        http.post.side_effect = [rate_limited, self._text_response("Résumé après attente.")]
        sleeps = []
        client = GeminiSummaryClient("secret-key", http_client=http, sleep_fn=sleeps.append)

        with self.assertLogs("cron_push_logger", level="WARNING") as captured:
            summary = client.summarize_discussion("title", "body", [])

        self.assertEqual(summary, "Résumé après attente.")
        self.assertEqual(http.post.call_count, 2)
        self.assertEqual(sleeps, [56.0])
        self.assertFalse(client._circuit_open)
        logs = "\n".join(captured.output)
        self.assertIn("status=429", logs)
        self.assertIn("reason=rate_limit_exceeded", logs)
        self.assertIn("retry_after=55", logs)
        self.assertNotIn("secret-key", logs)

    def test_429_with_excessive_retry_after_opens_circuit_without_sleeping(self):
        rate_limited = self.http_error(429, {"Retry-After": "3600"})
        rate_limited._content = json.dumps(
            {"error": {"code": "rate_limit_exceeded", "message": "Try again tomorrow"}}
        ).encode("utf-8")
        http = Mock()
        http.post.return_value = rate_limited
        sleeps = []
        client = GeminiSummaryClient("secret-key", http_client=http, sleep_fn=sleeps.append)

        with self.assertRaisesRegex(GeminiSummaryError, "HTTP 429, rate_limit_exceeded"):
            client.summarize_discussion("title", "body", [])
        with self.assertRaisesRegex(GeminiSummaryError, "circuit is open"):
            client.summarize_discussion("title", "body", [])

        self.assertEqual(http.post.call_count, 1)
        self.assertEqual(sleeps, [])

    def test_transient_503_retries_with_retry_after_and_succeeds(self):
        overloaded = self.http_error(503, {"Retry-After": "30"})
        overloaded._content = json.dumps(
            {"error": {"code": "service_unavailable", "message": "Overloaded"}}
        ).encode("utf-8")
        http = Mock()
        http.post.side_effect = [overloaded, self._text_response("Résumé après 503.")]
        sleeps = []
        client = GeminiSummaryClient("key", http_client=http, sleep_fn=sleeps.append)

        with self.assertLogs("cron_push_logger", level="WARNING") as captured:
            summary = client.summarize_discussion("title", "body", [])

        self.assertEqual(summary, "Résumé après 503.")
        self.assertEqual(http.post.call_count, 2)
        self.assertEqual(sleeps, [30.0])
        self.assertFalse(client._circuit_open)
        self.assertIn("reason=service_unavailable", "\n".join(captured.output))

    def test_503_without_retry_after_uses_exponential_backoff_and_respects_budget(self):
        overloaded = self.http_error(503)
        overloaded._content = json.dumps({"error": {"code": "service_unavailable"}}).encode("utf-8")
        http = Mock()
        http.post.side_effect = [overloaded, overloaded, self._text_response("Résumé 3e essai.")]
        sleeps = []
        client = GeminiSummaryClient("key", http_client=http, sleep_fn=sleeps.append)

        summary = client.summarize_discussion("title", "body", [])

        self.assertEqual(summary, "Résumé 3e essai.")
        self.assertEqual(http.post.call_count, 3)
        self.assertEqual(sleeps, [5.0, 10.0])

    def test_429_retry_budget_stops_second_long_sleep_and_503_long_retry_after_skips_sleep(self):
        rate_limited = self.http_error(429, {"Retry-After": "55"})
        rate_limited._content = json.dumps({"error": {"code": "too_many_requests"}}).encode("utf-8")
        http_429 = Mock()
        http_429.post.return_value = rate_limited
        sleeps_429 = []
        client_429 = GeminiSummaryClient("key", http_client=http_429, sleep_fn=sleeps_429.append)

        with self.assertRaisesRegex(GeminiSummaryError, "HTTP 429, too_many_requests"):
            client_429.summarize_discussion("title", "body", [])
        self.assertEqual(http_429.post.call_count, 2)
        self.assertEqual(sleeps_429, [56.0])

        long_503 = self.http_error(503, {"Retry-After": "3600"})
        long_503._content = json.dumps({"error": {"code": "service_unavailable"}}).encode("utf-8")
        http_503 = Mock()
        http_503.post.return_value = long_503
        sleeps_503 = []
        client_503 = GeminiSummaryClient("key", http_client=http_503, sleep_fn=sleeps_503.append)

        with self.assertRaisesRegex(GeminiSummaryError, "HTTP 503, service_unavailable"):
            client_503.summarize_discussion("title", "body", [])
        self.assertEqual(http_503.post.call_count, 1)
        self.assertEqual(sleeps_503, [])

    def test_server_errors_open_circuit_after_retries_but_bad_request_does_not(self):
        http = Mock()
        http.post.side_effect = [
            self.http_error(400),
            self.http_error(503, {"Retry-After": "30"}),
            self.http_error(503, {"Retry-After": "30"}),
            self.http_error(503, {"Retry-After": "30"}),
            self.http_error(503, {"Retry-After": "30"}),
            self.http_error(503, {"Retry-After": "30"}),
            self.http_error(503, {"Retry-After": "30"}),
        ]
        sleeps = []
        client = GeminiSummaryClient("key", http_client=http, sleep_fn=sleeps.append)
        for status in (400, 503, 503):
            with self.assertRaisesRegex(GeminiSummaryError, f"HTTP {status}"):
                client.summarize_discussion("title", "body", [])
        with self.assertRaisesRegex(GeminiSummaryError, "circuit is open"):
            client.summarize_discussion("title", "body", [])
        self.assertEqual(http.post.call_count, 7)
        self.assertEqual(sleeps, [30.0, 30.0, 30.0, 30.0])

    def test_location_unsupported_400_logs_safe_reason_and_opens_circuit_immediately(self):
        response = self.http_error(400)
        response._content = json.dumps(
            {
                "error": {
                    "message": "User location is not supported for the API use. secret-key",
                    "code": "invalid_request",
                }
            }
        ).encode("utf-8")
        http = Mock()
        http.post.return_value = response
        client = GeminiSummaryClient("secret-key", http_client=http)

        with self.assertLogs("cron_push_logger", level="WARNING") as captured:
            with self.assertRaisesRegex(GeminiSummaryError, "HTTP 400, location_unsupported"):
                client.summarize_discussion("title", "body", [])
            with self.assertRaisesRegex(GeminiSummaryError, "circuit is open"):
                client.summarize_discussion("title", "body", [])

        self.assertEqual(http.post.call_count, 1)
        logs = "\n".join(captured.output)
        self.assertIn("status=400", logs)
        self.assertIn("reason=location_unsupported", logs)
        self.assertNotIn("secret-key", logs)

    def test_generic_invalid_request_400_logs_safe_reason_without_opening_circuit(self):
        response = self.http_error(400)
        response._content = json.dumps(
            {
                "error": {
                    "message": "Bad payload containing secret-key",
                    "code": "invalid_request",
                }
            }
        ).encode("utf-8")
        http = Mock()
        http.post.return_value = response
        client = GeminiSummaryClient("secret-key", http_client=http)

        with self.assertLogs("cron_push_logger", level="WARNING") as captured:
            for _ in range(2):
                with self.assertRaisesRegex(GeminiSummaryError, "HTTP 400, invalid_request"):
                    client.summarize_discussion("title", "body", [])

        self.assertEqual(http.post.call_count, 2)
        self.assertFalse(client._circuit_open)
        logs = "\n".join(captured.output)
        self.assertIn("reason=invalid_request", logs)
        self.assertNotIn("secret-key", logs)

    def test_error_reason_classifier_covers_allowlisted_google_errors(self):
        cases = [
            ({"error": {"message": "API key not valid."}}, "api_key_invalid"),
            ({"error": {"code": "authentication"}}, "api_key_invalid"),
            ({"error": {"code": "payment_required"}}, "payment_required"),
            ({"error": {"code": "rate_limit_exceeded", "message": "Per-minute quota"}}, "rate_limit_exceeded"),
            ({"error": {"code": "too_many_requests"}}, "too_many_requests"),
            ({"error": {"code": "quota_exceeded"}}, "quota_exceeded"),
            ({"error": {"code": "service_unavailable"}}, "service_unavailable"),
            ({"error": {"code": "model_not_found"}}, "model_not_found"),
            ({"error": {"code": "api_error"}}, "api_error"),
            ({"error": {"code": "deadline_exceeded"}}, "deadline_exceeded"),
            ({"error": {"status": "RESOURCE_EXHAUSTED"}}, "quota_exceeded"),
            ({"error": {"status": "FAILED_PRECONDITION"}}, "failed_precondition"),
            ({"error": {"status": "PERMISSION_DENIED"}}, "permission_denied"),
            ({"error": {"status": "NOT_FOUND"}}, "not_found"),
            ({"error": {"status": "UNAVAILABLE"}}, "service_unavailable"),
            ({"error": {"status": "DEADLINE_EXCEEDED"}}, "deadline_exceeded"),
            ({"error": {"message": "unrecognized raw detail"}}, "unknown"),
        ]
        for payload, expected in cases:
            with self.subTest(expected=expected):
                response = self.http_error(400)
                response._content = json.dumps(payload).encode("utf-8")
                self.assertEqual(GeminiSummaryClient._extract_http_error_reason(response), expected)

    def test_default_http_client_forces_ipv4_when_enabled(self):
        session = build_gemini_http_client(force_ipv4=True)
        try:
            self.assertIsInstance(session, requests.Session)
            https_adapter = session.get_adapter("https://generativelanguage.googleapis.com")
            self.assertIsInstance(https_adapter, IPv4HTTPAdapter)
            self.assertEqual(
                https_adapter.poolmanager.connection_pool_kw.get("source_address"),
                ("0.0.0.0", 0),
            )
        finally:
            session.close()

        self.assertIs(build_gemini_http_client(force_ipv4=False), requests)

        client = GeminiSummaryClient("key")
        self.assertIsInstance(client.http_client, requests.Session)
        client.close()

    def test_success_resets_consecutive_failures(self):
        http = Mock()
        http.post.side_effect = [
            requests.ConnectTimeout(),
            FakeResponse({"status": "completed", "steps": [{"type": "model_output", "content": [{"type": "text", "text": "Résumé valide."}]}]}),
            requests.ConnectionError(),
            FakeResponse({"status": "completed", "steps": [{"type": "model_output", "content": [{"type": "text", "text": "Autre résumé."}]}]}),
        ]
        client = GeminiSummaryClient("key", http_client=http)
        with self.assertRaisesRegex(GeminiSummaryError, "connect_timeout"):
            client.summarize_discussion("title", "body", [])
        self.assertEqual(client.summarize_discussion("title", "body", []), "Résumé valide.")
        with self.assertRaisesRegex(GeminiSummaryError, "connection"):
            client.summarize_discussion("title", "body", [])
        self.assertEqual(client.summarize_discussion("title", "body", []), "Autre résumé.")

    def test_invalid_json_is_distinguished_and_does_not_open_circuit(self):
        response = self.http_error(200)
        response._content = b"not JSON"
        http = Mock()
        http.post.return_value = response
        client = GeminiSummaryClient("key", http_client=http)
        for _ in range(3):
            with self.assertRaisesRegex(GeminiSummaryError, "invalid JSON"):
                client.summarize_discussion("title", "body", [])
        self.assertEqual(http.post.call_count, 3)

    def test_unavailable_article_does_not_open_circuit(self):
        response = FakeResponse({
            "status": "completed",
            "steps": [{"type": "url_context_result", "result": [{"status": "paywall"}]}],
        })
        http = FakeHttpClient(response)
        client = GeminiSummaryClient("key", http_client=http)
        for _ in range(3):
            with self.assertRaisesRegex(GeminiSummaryError, "could not retrieve"):
                client.summarize_url("https://example.com/article", "title")
        self.assertEqual(len(http.calls), 3)

    @staticmethod
    def _url_context_error_response():
        return FakeResponse({
            "status": "completed",
            "steps": [{"type": "url_context_result", "result": [{"status": "error"}]}],
        })

    @staticmethod
    def _text_response(text="Résumé français généré à partir de l'extrait."):
        return FakeResponse({
            "status": "completed",
            "steps": [{"type": "model_output", "content": [{"type": "text", "text": text}]}],
        })

    def test_url_context_failure_falls_back_to_rss_excerpt(self):
        http = FakeHttpClient(None)
        http.post = Mock(side_effect=[self._url_context_error_response(), self._text_response()])
        client = GeminiSummaryClient("key", http_client=http)
        excerpt = "The company announced a new product with several notable features today."

        summary = client.summarize_url("https://example.com/a", "Title", excerpt)

        self.assertIn("Résumé français", summary)
        self.assertEqual(http.post.call_count, 2)
        self.assertEqual(http.post.call_args_list[0].kwargs["json"]["tools"], [{"type": "url_context"}])
        fallback_request = http.post.call_args_list[1].kwargs["json"]
        self.assertNotIn("tools", fallback_request)
        self.assertIn(excerpt, fallback_request["input"])

    def test_short_excerpt_does_not_trigger_excerpt_fallback(self):
        http = FakeHttpClient(self._url_context_error_response())
        client = GeminiSummaryClient("key", http_client=http)
        with self.assertRaisesRegex(GeminiSummaryError, "could not retrieve"):
            client.summarize_url("https://example.com/a", "Title", "Too short")
        self.assertEqual(len(http.calls), 1)

    def test_failing_source_skips_url_context_without_affecting_other_sources(self):
        excerpt = "The company announced a new product with several notable features today."
        http = FakeHttpClient(None)
        http.post = Mock(side_effect=[
            self._url_context_error_response(), self._text_response(),
            self._url_context_error_response(), self._text_response(),
            self._text_response(),  # third article of the source: excerpt only
            self._url_context_error_response(), self._text_response(),  # other source
        ])
        client = GeminiSummaryClient("key", http_client=http)

        for path in ("a", "b", "c"):
            client.summarize_url(f"https://www.hackernoon.com/{path}", "Title", excerpt)
        self.assertEqual(http.post.call_count, 5)
        self.assertNotIn("tools", http.post.call_args_list[4].kwargs["json"])

        client.summarize_url("https://example.org/x", "Title", excerpt)
        self.assertEqual(http.post.call_count, 7)
        self.assertEqual(
            http.post.call_args_list[5].kwargs["json"]["tools"], [{"type": "url_context"}]
        )
        self.assertFalse(client._circuit_open)

    def test_url_context_success_resets_source_failure_count(self):
        excerpt = "The company announced a new product with several notable features today."
        success = FakeResponse({
            "status": "completed",
            "steps": [
                {"type": "url_context_result", "result": [{"status": "success"}]},
                {"type": "model_output", "content": [{"type": "text", "text": "Résumé."}]},
            ],
        })
        http = FakeHttpClient(None)
        http.post = Mock(side_effect=[
            self._url_context_error_response(), self._text_response(), success,
            self._url_context_error_response(), self._text_response(),
            success,
        ])
        client = GeminiSummaryClient("key", http_client=http)
        for path in ("a", "b", "c", "d"):
            client.summarize_url(f"https://example.com/{path}", "Title", excerpt)
        self.assertEqual(http.post.call_count, 6)
        self.assertEqual(client._url_context_failures["example.com"], 0)

    def test_local_article_text_is_summarized_without_url_context(self):
        http = FakeHttpClient(self._text_response("Résumé fondé sur le texte local."))
        fetcher = Mock(return_value="Texte complet de l'article. " * 30)
        client = GeminiSummaryClient("key", http_client=http, article_fetcher=fetcher)

        summary = client.summarize_url("https://example.com/a", "Title", "excerpt")

        self.assertIn("texte local", summary)
        fetcher.assert_called_once_with("https://example.com/a")
        self.assertEqual(len(http.calls), 1)
        request = http.calls[0][1]["json"]
        self.assertNotIn("tools", request)
        self.assertIn("Texte complet de l'article.", request["input"])

    def test_local_fetch_failure_falls_back_to_url_context_then_excerpt(self):
        excerpt = "The company announced a new product with several notable features today."
        http = FakeHttpClient(None)
        http.post = Mock(side_effect=[self._url_context_error_response(), self._text_response()])
        client = GeminiSummaryClient(
            "key", http_client=http, article_fetcher=Mock(return_value="")
        )
        client.summarize_url("https://example.com/a", "Title", excerpt)
        self.assertEqual(http.post.call_count, 2)
        self.assertEqual(
            http.post.call_args_list[0].kwargs["json"]["tools"], [{"type": "url_context"}]
        )

    def test_summarize_url_uses_url_context_without_storing_interaction(self):
        http_client = FakeHttpClient(
            FakeResponse(
                {
                    "status": "completed",
                    "steps": [
                        {
                            "type": "url_context_result",
                            "result": {
                                "url": "https://example.com/article",
                                "status": "success",
                            },
                        },
                        {
                            "type": "model_output",
                            "content": [
                                {
                                    "type": "text",
                                    "text": "Résumé : Une nouvelle architecture réduit les délais de notification.",
                                }
                            ],
                        },
                    ],
                }
            )
        )
        client = GeminiSummaryClient(
            "secret-key",
            thinking_level="medium",
            http_client=http_client,
        )

        summary = client.summarize_url(
            "https://example.com/article",
            "Un titre",
            "Un extrait",
            max_characters=180,
        )

        self.assertEqual(summary, "Une nouvelle architecture réduit les délais de notification.")
        self.assertEqual(len(http_client.calls), 1)
        url, request = http_client.calls[0]
        self.assertEqual(url, GEMINI_INTERACTIONS_URL)
        self.assertEqual(request["headers"]["x-goog-api-key"], "secret-key")
        self.assertEqual(request["headers"]["Api-Revision"], "2026-05-20")
        self.assertEqual(request["json"]["tools"], [{"type": "url_context"}])
        self.assertEqual(
            request["json"]["generation_config"],
            {"thinking_level": "medium"},
        )
        self.assertFalse(request["json"]["store"])
        self.assertIn("https://example.com/article", request["json"]["input"])
        self.assertIn("fait principal", request["json"]["input"])
        self.assertNotIn("secret-key", str(request["json"]))

    def test_summarize_url_rejects_missing_key(self):
        client = GeminiSummaryClient("")

        with self.assertRaisesRegex(GeminiSummaryError, "not configured"):
            client.summarize_url("https://example.com/article", "Title")

    def test_summarize_url_wraps_http_errors(self):
        http_client = FakeHttpClient(
            FakeResponse(error=requests.HTTPError("429 Too Many Requests"))
        )
        client = GeminiSummaryClient("secret-key", http_client=http_client)

        with self.assertRaisesRegex(GeminiSummaryError, "request failed"):
            client.summarize_url("https://example.com/article", "Title")

    def test_summarize_url_rejects_empty_model_output(self):
        http_client = FakeHttpClient(
            FakeResponse(
                {
                    "status": "completed",
                    "steps": [
                        {"type": "url_context_result", "status": "success"},
                    ],
                }
            )
        )
        client = GeminiSummaryClient("secret-key", http_client=http_client)

        with self.assertRaisesRegex(GeminiSummaryError, "empty summary"):
            client.summarize_url("https://example.com/article", "Title")

    def test_summarize_url_rejects_unretrieved_article(self):
        http_client = FakeHttpClient(
            FakeResponse(
                {
                    "status": "completed",
                    "steps": [
                        {
                            "type": "url_context_result",
                            "result": {
                                "url": "https://example.com/article",
                                "status": "paywall",
                            },
                        },
                        {
                            "type": "model_output",
                            "content": [{"type": "text", "text": "Résumé inventé"}],
                        },
                    ],
                }
            )
        )
        client = GeminiSummaryClient("secret-key", http_client=http_client)

        with self.assertRaisesRegex(GeminiSummaryError, "url_context=paywall"):
            client.summarize_url("https://example.com/article", "Title")

    def test_url_context_failure_distinguishes_missing_results_and_statuses(self):
        cases = [
            ([], "no_result"),
            ([{"type": "url_context_result", "result": [{}]}], "missing_status"),
            ([{"type": "url_context_result", "result": [{"status": "error"}]}], "error"),
            ([{"type": "url_context_result", "result": [{"status": "unsafe"}]}], "unsafe"),
            ([{"type": "url_context_result", "result": [{"status": "secret-key"}]}], "other"),
        ]
        for steps, reason in cases:
            with self.subTest(reason=reason):
                client = GeminiSummaryClient(
                    "secret-key",
                    http_client=FakeHttpClient(FakeResponse({"status": "completed", "steps": steps})),
                )
                with self.assertRaises(GeminiSummaryError) as raised:
                    client.summarize_url("https://example.com/article?token=private", "Title")
                self.assertIn(f"url_context={reason}", str(raised.exception))
                self.assertNotIn("secret-key", str(raised.exception))
                self.assertNotIn("private", str(raised.exception))

    def test_summarize_url_rejects_failed_interaction(self):
        http_client = FakeHttpClient(FakeResponse({"status": "failed", "steps": []}))
        client = GeminiSummaryClient("secret-key", http_client=http_client)

        with self.assertRaisesRegex(GeminiSummaryError, "did not complete"):
            client.summarize_url("https://example.com/article", "Title")

    def test_summarize_discussion_uses_post_and_comments_without_url_context(self):
        http_client = FakeHttpClient(
            FakeResponse(
                {
                    "status": "completed",
                    "steps": [
                        {
                            "type": "model_output",
                            "content": [
                                {
                                    "type": "text",
                                    "text": (
                                        "Un joueur partage son expérience et reçoit "
                                        "plusieurs conseils bienveillants."
                                    ),
                                }
                            ],
                        }
                    ],
                }
            )
        )
        client = GeminiSummaryClient("secret-key", http_client=http_client)

        summary = client.summarize_discussion(
            title="A personal story",
            body="The author explains their situation.",
            comments=["A detailed and supportive public reaction."],
        )

        self.assertIn("plusieurs conseils", summary)
        request_payload = http_client.calls[0][1]["json"]
        self.assertNotIn("tools", request_payload)
        self.assertIn("The author explains their situation.", request_payload["input"])
        self.assertIn(
            "A detailed and supportive public reaction.",
            request_payload["input"],
        )


class SummaryCleaningTests(unittest.TestCase):
    def test_clean_generated_summary_truncates_on_word_boundary(self):
        summary = clean_generated_summary(
            "Une phrase volontairement beaucoup trop longue pour la limite.",
            max_characters=35,
        )

        self.assertLessEqual(len(summary), 36)
        self.assertTrue(summary.endswith("…"))

    def test_article_url_requires_http_scheme_and_host(self):
        self.assertTrue(is_valid_article_url("https://example.com/news"))
        self.assertFalse(is_valid_article_url("javascript:alert(1)"))
        self.assertFalse(is_valid_article_url("https:///missing-host"))


if __name__ == "__main__":
    unittest.main()
