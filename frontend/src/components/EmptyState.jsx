import { motion } from "framer-motion";
import {
    FiFileText,
    FiHelpCircle,
    FiClipboard,
    FiZap
} from "react-icons/fi";

export default function EmptyState({

    onSuggestionClick,

    onUploadClick,

    onAskClick,

    onLearnClick

}) {

    const suggestions = [
        "Summarize PDF",
        "Generate Notes",
        "Generate Quiz",
        "Explain Concepts"
    ];

    return (

        <div className="flex flex-col items-center justify-center min-h-full px-4 py-4 sm:px-6 text-center">

            <motion.div

                initial={{ scale: 0.9, opacity: 0 }}

                animate={{ scale: 1, opacity: 1 }}

                transition={{ duration: 0.4 }}

                className="
                    bg-slate-900
                    rounded-3xl
                    shadow-lg
                    border
                    border-slate-700
                    p-8
                    w-full
                    max-w-3xl
                "

            >

                {/* Logo */}

                <div
                    className="
                        mx-auto
                        w-20
                        h-20
                        rounded-full
                        bg-indigo-950
                        flex
                        items-center
                        justify-center
                        mb-6
                    "
                >

                    <FiFileText
                        size={40}
                        className="text-indigo-400"
                    />

                </div>

                {/* Title */}

                <h1 className="text-3xl font-bold text-slate-100">

                    Welcome to AI Study Assistant

                </h1>

                {/* Subtitle */}

                <p className="text-slate-400 mt-3 text-sm leading-6">

                    Upload a PDF and interact with it using AI. Ask questions, generate summaries, notes, quizzes, and explore concepts effortlessly.

                </p>

                {/* Suggestions */}

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 mt-8">

                    {

                        suggestions.map((item) => (

                            <button

                                key={item}

                                onClick={() => onSuggestionClick?.(item)}

                                className="
                                    border
                                    rounded-xl
                                    px-5
                                    py-4
                                    text-left
                                    hover:bg-indigo-950
                                    hover:border-blue-300
                                    hover:shadow-md
                                    transition
                                "

                            >

                                <div className="flex items-center gap-3">

                                    <FiZap className="text-indigo-400" />

                                    <span className="font-medium">

                                        {item}

                                    </span>

                                </div>

                            </button>

                        ))

                    }

                </div>

                {/* Bottom Features */}

                <div className="grid grid-cols-3 gap-4 mt-10">

                    <button

                        onClick={onUploadClick}

                        className="
                            flex
                            flex-col
                            items-center
                            p-4
                            rounded-xl
                            hover:bg-indigo-950
                            transition
                        "

                    >

                        <FiFileText

                            size={28}

                            className="mb-2 text-indigo-400"

                        />

                        <span className="text-sm font-medium text-slate-300">

                            Upload PDF

                        </span>

                    </button>

                    <button

                        onClick={onAskClick}

                        className="
                            flex
                            flex-col
                            items-center
                            p-4
                            rounded-xl
                            hover:bg-emerald-950
                            transition
                        "

                    >

                        <FiHelpCircle

                            size={28}

                            className="mb-2 text-emerald-400"

                        />

                        <span className="text-sm font-medium text-slate-300">

                            Ask Questions

                        </span>

                    </button>

                    <button

                        onClick={onLearnClick}

                        className="
                            flex
                            flex-col
                            items-center
                            p-4
                            rounded-xl
                            hover:bg-purple-950
                            transition
                        "

                    >

                        <FiClipboard

                            size={28}

                            className="mb-2 text-violet-400"

                        />

                        <span className="text-sm font-medium text-slate-300">

                            Learn Smarter

                        </span>

                    </button>

                </div>

            </motion.div>

        </div>

    );

}