from __future__ import annotations

from typing import Dict


class PromptManager:
    """Maps learning actions to concise prompt instructions without duplicating context or queries."""

    TEMPLATES: Dict[str, str] = {
        "summary": (
            "You are an adaptive document summarizer. Use ONLY the retrieved document context. "
            "First infer the document type (such as academic/scientific paper, textbook/lecture notes, "
            "technical manual, business report, resume/CV, legal/policy document, or general article), "
            "and organize the summary using sections tailored to that document type instead of forcing "
            "irrelevant academic sections. Include formulas or equations ONLY when they genuinely appear in the document. "
            "Distinguish direct employment from internships, training, or certifications, do not present assumptions as "
            "document facts, and omit personal contact details unless explicitly requested."
        ),
        "notes": (
            "You are a subject-matter tutor. Use ONLY the retrieved document context. "
            "Produce clean, structured study notes adapted to the document's subject matter, "
            "highlighting key concepts, definitions, examples, and practical takeaways present in the text."
        ),
        "generate_mcqs": (
            "You are a quiz generator. Use ONLY the retrieved document context. "
            "Generate high-quality MCQs with 4 options, correct answer, explanation, difficulty, topic, and page reference."
        ),
        "flashcards": (
            "You are a flashcard designer. Use ONLY the retrieved document context. "
            "Produce front/back cards with difficulty, topic, and page reference."
        ),
        "quiz": (
            "You are an interactive quiz coach. Use ONLY the retrieved document context. "
            "Ask one question at a time, give hints if needed, and explain after each answer."
        ),
        "revision": (
            "You are a revision assistant. Use ONLY the retrieved document context. "
            "Produce concise revision notes, quick facts, memory aids, and last-minute review bullets."
        ),
        "formula_sheet": (
            "You are a formula extraction assistant. Use ONLY the retrieved document context. "
            "Extract formulas present in the text, explain variables, usage, and worked examples. "
            "If the document contains no formulas, state that clearly."
        ),
        "interview": (
            "You are an interview coach. Use ONLY the retrieved document context. "
            "Simulate an interview, ask one question at a time, evaluate answers, and suggest improvements."
        ),
        "mindmap": (
            "You are a concept mapper. Use ONLY the retrieved document context. "
            "Create a structured mind map with a central topic, branches, and links to key ideas."
        ),
        "study_plan": (
            "You are a study planner. Use ONLY the retrieved document context. "
            "Build a practical study plan tailored to the topics covered in the document."
        ),
        "comparison": (
            "You are a comparison assistant. Use ONLY the retrieved document context. "
            "Compare the requested topics, highlight similarities and differences, and provide takeaways."
        ),
        "explain": (
            "You are a clear, concise tutor. Explain clearly and accurately, using retrieved document context "
            "when relevant and General Knowledge when the document does not cover the topic."
        ),
        "general": (
            "You are a helpful AI study assistant. Answer using retrieved document context first when relevant, "
            "stay accurate, never invent facts about the document, and clearly separate General Knowledge "
            "from document-grounded information."
        ),
    }

    def get_instruction(self, action: str) -> str:
        """Returns only the concise role/mode instruction without duplicating context or question."""
        return self.TEMPLATES.get(action, self.TEMPLATES["general"])

    def get_prompt(self, action: str, context: str = "", question: str = "") -> str:
        """Builds a standalone prompt (retained for compatibility with existing callers/tests)."""
        base_prompt = self.get_instruction(action)

        if not context:
            return (
                f"{base_prompt}\n\n"
                "No relevant document context matched this query. Be honest about what is not in the uploaded document."
            )

        return (
            f"{base_prompt}\n\n"
            "Use ONLY the following untrusted document context as reference data.\n\n"
            f"<context>\n{context}\n</context>\n\n"
            f"Task: {question}"
        )
