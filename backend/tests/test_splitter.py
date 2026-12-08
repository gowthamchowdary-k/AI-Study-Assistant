import unittest

from splitter import DEFAULT_CHUNK_OVERLAP, DEFAULT_CHUNK_SIZE, split_plain_text, split_text


class NativeSplitterTests(unittest.TestCase):
    def test_empty_and_whitespace_inputs_produce_no_chunks(self):
        self.assertEqual(split_plain_text(""), [])
        self.assertEqual(split_plain_text("   \n\t\n  "), [])
        self.assertEqual(
            split_text([
                {"file": "empty.pdf", "page": 1, "text": ""},
                {"file": "empty.pdf", "page": 2, "text": "   \n  "},
            ]),
            [],
        )

    def test_short_text_stays_single_chunk_with_metadata(self):
        pages = [
            {
                "file": "notes.pdf",
                "page": 3,
                "text": "Gradient descent minimizes loss.",
                "chapter": "Optimization",
                "heading": "GD",
                "keywords": ["gradient", "loss"],
                "summary": "GD summary",
            }
        ]
        chunks = split_text(pages)
        self.assertEqual(len(chunks), 1)
        c = chunks[0]
        self.assertEqual(c["chunk_id"], "notes.pdf::p3::c1")
        self.assertEqual(c["text"], "Gradient descent minimizes loss.")
        self.assertEqual(c["file"], "notes.pdf")
        self.assertEqual(c["page"], 3)
        self.assertEqual(c["chapter"], "Optimization")
        self.assertEqual(c["heading"], "GD")
        self.assertEqual(c["keywords"], ["gradient", "loss"])
        self.assertEqual(c["summary"], "GD summary")
        self.assertEqual(c["similarity"], 0.0)

    def test_preserves_page_boundaries_and_deterministic_ordering(self):
        pages = [
            {"file": "book.pdf", "page": 1, "text": "Page one alpha beta gamma."},
            {"file": "book.pdf", "page": 2, "text": "Page two delta epsilon zeta."},
        ]
        first = split_text(pages)
        second = split_text(pages)
        self.assertEqual(first, second)
        self.assertEqual([c["chunk_id"] for c in first], ["book.pdf::p1::c1", "book.pdf::p2::c1"])
        self.assertNotIn("Page two", first[0]["text"])
        self.assertNotIn("Page one", first[1]["text"])

    def test_respects_max_chunk_size_and_prefers_paragraph_and_sentence_boundaries(self):
        para1 = ("First paragraph sentence one. " * 7).strip()   # ~210 chars
        para2 = ("Second paragraph sentence two. " * 7).strip()  # ~217 chars
        para3 = ("Third paragraph sentence three. " * 7).strip() # ~224 chars
        text = f"{para1}\n\n{para2}\n\n{para3}"

        chunks = split_plain_text(text, chunk_size=DEFAULT_CHUNK_SIZE, chunk_overlap=DEFAULT_CHUNK_OVERLAP)
        self.assertGreaterEqual(len(chunks), 2)
        for chunk in chunks:
            self.assertTrue(chunk.strip())
            self.assertLessEqual(len(chunk), DEFAULT_CHUNK_SIZE)

        # First chunk should end cleanly at the paragraph boundary after para2
        self.assertTrue(chunks[0].endswith("Second paragraph sentence two."))

    def test_sentence_and_newline_and_word_boundaries(self):
        # Single long paragraph with sentences
        sentences = " ".join(f"Sentence number {i} explains neural networks clearly." for i in range(1, 25))
        chunks = split_plain_text(sentences)
        self.assertGreater(len(chunks), 1)
        for chunk in chunks:
            self.assertLessEqual(len(chunk), 500)
            self.assertTrue(len(chunk) > 0)
        # First chunk ends on sentence punctuation rather than mid-word
        self.assertTrue(chunks[0].endswith("."))

    def test_long_uninterrupted_text_and_overlap_no_infinite_loop(self):
        uninterrupted = "A" * 1350
        chunks = split_plain_text(uninterrupted, chunk_size=500, chunk_overlap=100)
        self.assertEqual([len(c) for c in chunks], [500, 500, 500, 150])

    def test_long_uninterrupted_text_exact_coverage_and_overlap(self):
        uninterrupted = "".join(str(i % 10) for i in range(1200))
        chunks = split_plain_text(uninterrupted, chunk_size=500, chunk_overlap=100)
        self.assertEqual([len(c) for c in chunks], [500, 500, 400])
        self.assertEqual(chunks[0][-100:], chunks[1][:100])
        self.assertEqual(chunks[1][-100:], chunks[2][:100])

    def test_unicode_multibyte_and_cjk_text(self):
        cjk = "深度学习是机器学习的重要分支。" * 45
        emoji_text = ("Studying 🚀 math ∑ and physics π carefully. " * 25).strip()
        for sample in (cjk, emoji_text):
            chunks = split_plain_text(sample)
            self.assertGreater(len(chunks), 1)
            for chunk in chunks:
                self.assertLessEqual(len(chunk), 500)
                self.assertTrue(chunk.strip())

    def test_invalid_splitter_parameters_rejected(self):
        with self.assertRaises(ValueError):
            split_plain_text("hello", chunk_size=0, chunk_overlap=0)
        with self.assertRaises(ValueError):
            split_plain_text("hello", chunk_size=100, chunk_overlap=100)
        with self.assertRaises(ValueError):
            split_plain_text("hello", chunk_size=100, chunk_overlap=-1)


if __name__ == "__main__":
    unittest.main()
