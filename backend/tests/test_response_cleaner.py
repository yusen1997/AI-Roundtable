import unittest
from types import SimpleNamespace

from app.core.response_cleaner import (
    StreamingResponseCleaner,
    sanitize_response,
    sanitize_text,
)


class ResponseCleanerTests(unittest.TestCase):
    def test_sanitize_text_removes_thinking_blocks(self):
        self.assertEqual(
            sanitize_text("<think>private reasoning</think>\n\nfinal answer"),
            "final answer",
        )
        self.assertEqual(
            sanitize_text("<analysis>hidden</analysis>visible"),
            "visible",
        )
        self.assertEqual(
            sanitize_text("<reasoning>hidden</reasoning>visible"),
            "visible",
        )

    def test_sanitize_text_removes_special_thought_tokens_and_markdown(self):
        self.assertEqual(
            sanitize_text("<|begin▁of▁thought|>secret<|end▁of▁thought|>OK"),
            "OK",
        )
        self.assertEqual(
            sanitize_text("[Thinking]secret[/Thinking]\nOK"),
            "OK",
        )

    def test_sanitize_response_ignores_minimax_style_reasoning_content(self):
        response = SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(
                        content="visible answer",
                        reasoning_content="private reasoning",
                    )
                )
            ]
        )

        self.assertEqual(sanitize_response(response), "visible answer")

    def test_sanitize_response_supports_text_and_answer_fields(self):
        self.assertEqual(sanitize_response({"text": "plain text"}), "plain text")
        self.assertEqual(sanitize_response({"answer": "plain answer"}), "plain answer")

    def test_sanitize_response_empty_or_reasoning_only_returns_empty(self):
        self.assertEqual(sanitize_response(None), "")
        self.assertEqual(sanitize_response({"reasoning_content": "private"}), "")
        self.assertEqual(sanitize_response({"choices": [{"message": {"thinking": "private"}}]}), "")

    def test_streaming_cleaner_filters_reasoning_without_blocking_normal_tokens(self):
        cleaner = StreamingResponseCleaner()

        self.assertEqual(cleaner.feed("hello "), "hello ")
        self.assertEqual(cleaner.feed("<thi"), "")
        self.assertEqual(cleaner.feed("nk>secret</think>world"), "world")
        self.assertEqual(cleaner.finish(), "")


if __name__ == "__main__":
    unittest.main()
