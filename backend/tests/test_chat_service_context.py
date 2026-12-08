import unittest
from unittest.mock import patch

from services.chat_service import process_chat


class ChatServiceContextTests(unittest.TestCase):
    @patch("services.chat_service.save_context")
    @patch("services.chat_service.ask_ai")
    @patch("services.chat_service.search_chunks_pgvector")
    @patch("services.chat_service.get_sources")
    @patch("services.chat_service.get_context")
    @patch("services.chat_service.get_user_documents")
    def test_process_chat_uses_retrieved_context_in_prompt(
        self,
        mock_get_user_documents,
        mock_get_context,
        mock_get_sources,
        mock_search_chunks,
        mock_ask_ai,
        mock_save_context,
    ):
        mock_get_user_documents.return_value = [
            {
                "id": 1,
                "user_id": 7,
                "filename": "paper_3.pdf",
                "original_filename": "paper_3.pdf",
                "status": "Indexed",
            }
        ]
        mock_get_context.return_value = ""
        mock_get_sources.return_value = []
        mock_search_chunks.return_value = [
            {
                "distance": 0.25,
                "text": "Document information about cellular respiration.",
                "file": "paper_3.pdf",
                "page": 1,
                "chunk_id": "paper_3.pdf::p1::c1",
            }
        ]
        mock_ask_ai.return_value = "Grounded answer"

        result = process_chat("Explain respiration from the uploaded document", action_id="explain", user_id=7)

        passed_context = mock_ask_ai.call_args[0][1]
        self.assertIn("Document information about cellular respiration.", passed_context)
        self.assertNotIn("prompt", result)
        self.assertEqual(result["sources"], ["paper_3.pdf"])
        self.assertEqual(result["pages"], [1])
        self.assertEqual(result["chunksRetrieved"], 1)
        self.assertEqual(result["answerSource"], "document")
        mock_save_context.assert_called_once()


if __name__ == "__main__":
    unittest.main()
