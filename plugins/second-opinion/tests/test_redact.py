"""Tests for the redactor. Every secret here is made up, and built in pieces so scanners stay quiet."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from redact import redact


FAKE = "a1B2c3D4e5F6g7H8i9J0"


class Redaction(unittest.TestCase):
    def test_secrets(self):
        samples = [
            "sk-" + FAKE, "sk_live_" + FAKE, "gh" + "p_" + FAKE, "github_" + "pat_" + FAKE, "xox" + "b-" + FAKE,
            "AK" + "IA" + "ABCDEFGH12345678", "AI" + "za" + FAKE * 2, "eyJ" + FAKE + "." + FAKE + "." + FAKE,
            "Authorization: Bearer " + FAKE, "Authorization: Basic " + FAKE, "https://bob:" + FAKE + "@host.test/x",
            "API_KEY=" + FAKE, '"client_secret": "' + FAKE + '"', "password: 'hunter2'",
            "https://host.test/?access_token=" + FAKE + "&page=2",
            "-----BEGIN RSA PRIVATE" + " KEY-----\n" + FAKE + "\n-----END RSA PRIVATE" + " KEY-----",
            "-----BEGIN PRIVATE" + " KEY-----\n" + FAKE,
        ]
        for sample in samples:
            with self.subTest(sample=sample[:14]):
                clean, counts = redact(sample)
                self.assertNotIn(FAKE, clean)
                self.assertNotIn("hunter2", clean)
                self.assertIn("[secret]", clean)
                self.assertGreaterEqual(counts["secret"], 1)

    def test_contact_details(self):
        cases = {
            "Write to ana.b+x@mail.example.org.": "Write to [email].",
            "Call (312) 555-0142 or 312-555-0142": "Call [phone] or [phone]",
            "Call +1 312 555 0142 or +442079460958": "Call [phone] or [phone]",
            "Call +44 20 7946 0958.": "Call [phone].",
            "Card 4111 1111 1111 1111": "Card [card]",
            "SSN 123-45-6789": "SSN [id]",
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(redact(text)[0], expected)

    def test_ordinary_text_is_left_alone(self):
        for text in ("Order 1868941443 shipped 2026-12-22", "version 10.14.2 at 192.168.100.1", "task-subject-line",
                     "max_tokens: 4096", "token = get_token(user)", "the password is wrong", "550e8400-e29b-41d4-a716-446655440000",
                     "-1.5 + 2.25", "sk-learn-pipelines"):
            with self.subTest(text=text):
                self.assertEqual(redact(text), (text, {}))

    def test_hidden_terms_ignore_case_and_prefer_the_longest(self):
        clean, counts = redact("ACME Corp and acme, a.b", ["acme", "Acme Corp", "a.b", " "])
        self.assertEqual(clean, "[hidden] and [hidden], [hidden]")
        self.assertEqual(counts["hidden"], 3)


if __name__ == "__main__":
    unittest.main()
