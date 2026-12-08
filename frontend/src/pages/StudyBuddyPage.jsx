import { useState, useRef } from "react";
import toast from "react-hot-toast";

import Header from "../components/Header";
import Sidebar from "../components/Sidebar";
import ChatWindow from "../components/ChatWindow";
import MessageInput from "../components/MessageInput";
import AboutModal from "../components/AboutModal";

import useChat from "../hooks/useChat";
import useDocuments from "../hooks/useDocuments";

export default function StudyBuddyPage({ user, onLogout }) {
    const userId = user?.id || null;

    const {
        messages,
        loading,
        error,
        ask,
        clearConversation,
    } = useChat(userId);

    const {
        documents,
        upload,
        remove,
        retry,
    } = useDocuments(userId);

    const [showSidebar, setShowSidebar] = useState(false);
    const [showAbout, setShowAbout] = useState(false);

    const uploadTrigger = useRef(null);
    const inputFocusRef = useRef(null);

    function ensureIndexedDocument() {
        if (documents.length === 0) {
            toast.error("Please upload a PDF first.");
            return false;
        }
        const doc = documents[0];
        if (doc.status === "Failed") {
            toast.error("PDF indexing failed. Please retry indexing or delete and re-upload.");
            return false;
        }
        if (doc.status !== "Indexed" && doc.status !== "Ready") {
            toast.error("Your PDF is still indexing. Please wait until indexing completes.");
            return false;
        }
        return true;
    }

    const handleSuggestionClick = (prompt) => {
        if (!ensureIndexedDocument()) return;

        let actionId = "general";
        if (prompt.toLowerCase().includes("quiz")) {
            actionId = "generate_mcqs";
        } else if (prompt.toLowerCase().includes("summarize")) {
            actionId = "summary";
        } else if (prompt.toLowerCase().includes("explain")) {
            actionId = "explain";
        } else if (prompt.toLowerCase().includes("notes")) {
            actionId = "notes";
        }

        ask(prompt, actionId);
    };

    const handleUploadClick = () => {
        uploadTrigger.current?.();
    };

    const handleAskClick = () => {
        inputFocusRef.current?.();
    };

    const handleLearnClick = () => {
        if (!ensureIndexedDocument()) return;

        ask(
            "Create a complete study guide from the uploaded PDF including summary, important topics, chapter-wise notes, important formulas, interview questions, MCQs with answers, revision plan, and exam tips.",
            "summary"
        );
    };

    return (
        <div className="h-screen flex flex-col bg-slate-950">
            {/* Header */}
            <Header
                onAbout={() => setShowAbout(true)}
                user={user}
                onLogout={onLogout}
            />

            {/* Mobile Top Bar */}
            <div className="md:hidden flex items-center justify-between bg-slate-900 border-b px-4 py-3">
                <button
                    onClick={() => setShowSidebar(!showSidebar)}
                    className="text-2xl"
                >
                    ☰
                </button>

                <button
                    onClick={clearConversation}
                    className="bg-rose-950 hover:bg-rose-900 text-white px-3 py-2 rounded-lg text-sm transition"
                >
                    Clear Chat
                </button>
            </div>

            <div className="flex flex-1 overflow-hidden">
                {/* Desktop Sidebar */}
                <div className="hidden md:block">
                    <Sidebar
                        documents={documents}
                        upload={upload}
                        remove={remove}
                        retry={retry}
                        uploadTrigger={uploadTrigger}
                    />
                </div>

                {/* Mobile Sidebar */}
                {showSidebar && (
                    <div
                        className="fixed inset-0 z-50 bg-black/40 md:hidden"
                        onClick={() => setShowSidebar(false)}
                    >
                        <div
                            className="w-72 h-full bg-slate-900"
                            onClick={(e) => e.stopPropagation()}
                        >
                            <Sidebar
                                documents={documents}
                                upload={upload}
                                remove={remove}
                                retry={retry}
                                uploadTrigger={uploadTrigger}
                            />
                        </div>
                    </div>
                )}

                <main className="flex flex-col flex-1">
                    {/* Desktop Clear Chat */}
                    <div className="hidden md:flex justify-end p-3 bg-slate-900 border-b">
                        <button
                            onClick={clearConversation}
                            className="
                                bg-rose-950
                                hover:bg-rose-900
                                transition
                                text-white
                                px-4
                                py-2
                                rounded-lg
                            "
                        >
                            Clear Chat
                        </button>
                    </div>

                    {error && (
                        <div className="bg-rose-950 text-rose-300 p-3 text-center">
                            {error}
                        </div>
                    )}

                    <ChatWindow
                        messages={messages}
                        loading={loading}
                        onSuggestionClick={handleSuggestionClick}
                        onUploadClick={handleUploadClick}
                        onAskClick={handleAskClick}
                        onLearnClick={handleLearnClick}
                    />

                    <MessageInput
                        onSend={ask}
                        loading={loading}
                        inputFocusRef={inputFocusRef}
                    />
                </main>
            </div>

            {/* About Modal */}
            <AboutModal
                open={showAbout}
                onClose={() => setShowAbout(false)}
            />
        </div>
    );
}
