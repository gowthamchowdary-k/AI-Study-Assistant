from __future__ import annotations

import re
from typing import Dict


class IntentRouter:
    """Classifies learning action modes separately from document-relevance decisions."""

    ACTION_KEYWORDS: Dict[str, list[str]] = {
        "generate_mcqs": ["quiz", "mcq", "multiple choice", "questions"],
        "summary": ["summarize", "summary", "overview", "executive summary"],
        "explain": ["explain", "what is", "why", "how does", "describe"],
        "flashcards": ["flashcard", "flashcards", "memorize", "recall"],
        "revision": ["revision", "quick revision", "last minute", "cram"],
        "formula_sheet": ["formula", "equation", "derivation", "formula sheet"],
        "interview": ["interview", "viva", "oral", "defend"],
        "mindmap": ["mind map", "concept map", "diagram"],
        "study_plan": ["study plan", "schedule", "revision plan", "prepare for exam"],
        "comparison": ["compare", "difference between", "contrast"],
        "notes": ["notes", "chapter notes", "important topics"],
    }

    BROAD_DOCUMENT_ACTIONS = {
        "summary",
        "notes",
        "generate_mcqs",
        "flashcards",
        "quiz",
        "revision",
        "formula_sheet",
        "interview",
        "mindmap",
        "study_plan",
        "comparison",
    }

    _EXPLICIT_DOC_PHRASE_RE = re.compile(
        r"\b(uploaded\s+(pdf|document|file)|this\s+(pdf|document|file)|the\s+(pdf|document|file)|from\s+(my|the)\s+(pdf|document|notes)|summarize\s+(this|the|my)?\s*(pdf|document|chapter)?|study\s+guide)\b",
        re.IGNORECASE,
    )

    def classify(self, question: str) -> str:
        cleaned = re.sub(r"\s+", " ", question.strip().lower())
        if not cleaned:
            return "general"

        for action, keywords in self.ACTION_KEYWORDS.items():
            if any(keyword in cleaned for keyword in keywords):
                return action

        return "general"

    def is_explicit_document_action(self, question: str, action_id: str | None = None) -> bool:
        """
        Returns True when the user explicitly invoked a document learning mode (e.g., via
        suggestion card / action_id) or explicitly asked to process their uploaded document.
        Standalone questions like 'What is the capital of France?' return False even though
        classify() maps 'what is' to 'explain'.
        """
        if action_id and action_id != "general":
            return True

        cleaned = re.sub(r"\s+", " ", (question or "").strip().lower())
        if not cleaned:
            return False

        if self._EXPLICIT_DOC_PHRASE_RE.search(cleaned):
            return True

        action = self.classify(cleaned)
        if action in ("summary", "notes", "generate_mcqs", "flashcards", "revision", "formula_sheet", "mindmap", "study_plan"):
            # Only treat as explicit document action if it does not look like a generic topic request
            # or explicitly mentions document/study terms
            return any(
                term in cleaned
                for term in ("pdf", "document", "chapter", "notes", "flashcard", "mcq", "quiz", "revision", "study plan", "mind map", "summarize", "summary", "formula sheet")
            )

        return False
