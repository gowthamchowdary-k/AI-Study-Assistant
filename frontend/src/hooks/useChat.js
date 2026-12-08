import { useState, useEffect } from "react";
import toast from "react-hot-toast";

import {
    sendMessage,
    resetChat,
    getHistory
} from "../services/api";

export default function useChat(userId = null) {
    const [messages, setMessages] = useState([]);
    const [loading, setLoading] = useState(false);
    const [error, setError] = useState("");

    useEffect(() => {
        if (!userId) {
            setMessages([]);
            return;
        }

        let cancelled = false;

        async function loadHistory() {
            try {
                const response = await getHistory();
                if (!cancelled && response.success) {
                    setMessages(response.messages || []);
                }
            } catch (err) {
                if (!cancelled) {
                    console.error(err);
                    toast.error("Couldn't load previous chat.");
                }
            }
        }

        loadHistory();

        return () => {
            cancelled = true;
        };
    }, [userId]);

    async function ask(question, actionId = null) {
        const text = question.trim();
        if (!text || loading) return;

        setLoading(true);
        setError("");

        const clientMsgId = `msg-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
        const userMessage = {
            id: clientMsgId,
            role: "user",
            content: text,
        };

        // Remove any prior unpersisted failed attempt of the same question before appending
        setMessages((prev) => [
            ...prev.filter((m) => !(m.failed && m.role === "user" && m.content === text)),
            userMessage,
        ]);

        try {
            const response = await sendMessage(text, actionId);

            const assistantMessage = {
                role: "assistant",
                content: response.answer || "No response received.",
                sources: response.sources || [],
            };

            setMessages((prev) => [...prev, assistantMessage]);
        } catch (err) {
            // Remove unpersisted failed user message from visible chat so retries do not duplicate
            // and UI state stays consistent with persisted backend history.
            setMessages((prev) => prev.filter((m) => m.id !== clientMsgId));

            const message = err.message || "Something went wrong.";
            setError(message);
            toast.error(message);
        } finally {
            setLoading(false);
        }
    }

    async function clearConversation() {
        try {
            await resetChat();
            setMessages([]);
            setError("");
            toast.success("Conversation cleared.");
        } catch (err) {
            const message = err.message || "Unable to clear conversation.";
            setError(message);
            toast.error(message);
        }
    }

    return {
        messages,
        loading,
        error,
        ask,
        clearConversation,
    };
}
