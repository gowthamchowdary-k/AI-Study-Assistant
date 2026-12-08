import {
    FiX,
    FiCode,
    FiBookOpen
} from "react-icons/fi";

export default function AboutModal({ open, onClose }) {

    if (!open) return null;

    return (

        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 backdrop-blur-sm px-4">

            <div className="bg-slate-900 rounded-2xl shadow-2xl w-full max-w-lg max-h-[90vh] overflow-y-auto p-7 relative">

                {/* Close Button */}

                <button
                    onClick={onClose}
                    className="absolute right-5 top-5 text-slate-400 hover:text-rose-400 transition"
                >
                    <FiX size={22} />
                </button>

                {/* Logo */}

                <div className="flex justify-center">

                    <div className="w-20 h-20 rounded-full bg-indigo-950 flex items-center justify-center">

                        <FiBookOpen
                            size={38}
                            className="text-indigo-400"
                        />

                    </div>

                </div>

                {/* Title */}

                <h2 className="text-3xl font-bold text-center mt-5 text-slate-100">

                    AI Study Assistant

                </h2>

                {/* Version Badge */}

                <div className="flex justify-center mt-3">

                    <span className="bg-indigo-950 text-indigo-300 px-4 py-1 rounded-full text-sm font-semibold">

                        Version 1.0

                    </span>

                </div>

                {/* Description */}

                <p className="mt-6 text-center text-slate-300 leading-8">

    An AI-powered study companion that helps students
    learn from PDF documents using
    <span className="font-semibold"> Retrieval-Augmented Generation (RAG)</span>,
    semantic search, and
    <span className="font-semibold"> Large Language Models (LLMs)</span>.

</p>

                {/* Developers */}

               <div className="mt-8 text-center">

    <h3 className="text-lg font-semibold text-slate-100 mb-4">

        Developed By

    </h3>

    <p className="text-lg font-semibold text-slate-50">

        Kunta Gowtham Chowdary

    </p>

    <p className="text-lg font-semibold text-slate-50 mt-2">

        Nukavarapu Eswar Chowdary

    </p>

    <p className="text-slate-400 mt-4">

        KL University

    </p>

</div>
                {/* Technology Stack */}

                <div className="mt-8">

                    <h3 className="font-semibold text-lg flex items-center gap-2 text-slate-100">

                        <FiCode />

                        Technology Stack

                    </h3>

                    <div className="grid grid-cols-2 gap-3 mt-4">

                        <div className="bg-indigo-950 text-indigo-300 rounded-lg px-3 py-2 text-sm font-medium">
                            React
                        </div>

                        <div className="bg-emerald-950 text-emerald-300 rounded-lg px-3 py-2 text-sm font-medium">
                            Flask
                        </div>

                        <div className="bg-purple-950 text-purple-300 rounded-lg px-3 py-2 text-sm font-medium">
                            Gemini 3.5 Flash Lite
                        </div>

                        <div className="bg-orange-950 text-orange-300 rounded-lg px-3 py-2 text-sm font-medium">
                            Supabase PostgreSQL + pgvector
                        </div>

                        <div className="bg-indigo-950 text-indigo-300 rounded-lg px-3 py-2 text-sm font-medium">
                            Gemini Embeddings
                        </div>

                        <div className="bg-cyan-950 text-cyan-300 rounded-lg px-3 py-2 text-sm font-medium">
                            Tailwind CSS
                        </div>

                        <div className="bg-rose-950 text-rose-300 rounded-lg px-3 py-2 text-sm font-medium">
                            Python
                        </div>

                        <div className="bg-slate-950 text-slate-200 rounded-lg px-3 py-2 text-sm font-medium">
                            PyPDF
                        </div>

                    </div>

                </div>

                {/* Footer */}

                <p className="text-center text-xs text-slate-400 mt-8">

                    Version 1.0 • © 2026 AI Study Assistant

                </p>

            </div>

        </div>

    );

}