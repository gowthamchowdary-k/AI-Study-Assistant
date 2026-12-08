import { FiTrash2, FiFileText, FiRefreshCw } from "react-icons/fi";
import { motion } from "framer-motion";

function getStatusBadge(doc) {
    const status = doc.status || "Indexed";
    const total = Number(doc.total_chunks || 0);
    const indexed = Number(doc.indexed_chunks || 0);
    const progressLabel =
        total > 0 ? `Processing (${indexed}/${total})...` : "Processing...";

    switch (status) {
        case "Uploading":
            return (
                <span className="inline-flex items-center px-2 py-0.5 rounded-full text-[10px] font-semibold bg-indigo-950 text-indigo-300 border border-indigo-800 animate-pulse">
                    Uploading...
                </span>
            );
        case "Uploaded":
            return (
                <span className="inline-flex items-center px-2 py-0.5 rounded-full text-[10px] font-semibold bg-slate-800 text-slate-200 border border-slate-700">
                    Uploaded
                </span>
            );
        case "Processing":
        case "Indexing":
            return (
                <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold bg-indigo-950 text-indigo-300 border border-indigo-800 animate-pulse">
                    <span className="w-1 h-1 bg-indigo-600 rounded-full animate-ping"></span>
                    {progressLabel}
                </span>
            );
        case "Indexed":
        case "Ready":
            return (
                <span className="inline-flex items-center px-2 py-0.5 rounded-full text-[10px] font-semibold bg-emerald-950 text-emerald-300 border border-emerald-800">
                    Indexed
                </span>
            );
        case "Failed":
            return (
                <span
                    className="inline-flex items-center px-2 py-0.5 rounded-full text-[10px] font-semibold bg-rose-950 text-rose-300 border border-rose-800 cursor-help"
                    title={doc.error_message || "Indexing failed."}
                >
                    Failed ⚠️
                </span>
            );
        default:
            return null;
    }
}

export default function DocumentList({
    documents,
    onDelete,
    onRetry,
}) {
    if (documents.length === 0) {
        return (
            <div className="text-center py-10">
                <FiFileText
                    className="mx-auto text-slate-400 mb-3"
                    size={40}
                />
                <p className="text-slate-400 text-sm">
                    No study materials uploaded.
                </p>
                <p className="text-xs text-slate-400 mt-2">
                    Upload a PDF (max 10 MB) to start studying.
                </p>
            </div>
        );
    }

    return (
        <div className="space-y-3">
            {documents.map((doc) => {
                const filename = doc.filename || doc;
                const originalName = doc.original_filename || filename;
                const status = doc.status || "Indexed";
                const errorMsg = doc.error_message || "";

                return (
                    <motion.div
                        key={filename}
                        whileHover={{ scale: 1.02 }}
                        whileTap={{ scale: 0.98 }}
                        className="
                            bg-slate-900
                            border
                            border-slate-700
                            rounded-xl
                            shadow-sm
                            hover:shadow-md
                            transition-all
                            duration-200
                            p-3
                        "
                    >
                        <div className="flex items-center justify-between gap-2">
                            <div className="flex items-center gap-3 flex-1 min-w-0">
                                <div className="p-2 rounded-lg flex-shrink-0 bg-indigo-950 text-indigo-400">
                                    <FiFileText size={20} />
                                </div>

                                <div className="min-w-0">
                                    <p
                                        className="text-sm font-medium text-slate-100 truncate"
                                        title={originalName}
                                    >
                                        {originalName}
                                    </p>

                                    <div className="flex items-center gap-2 mt-0.5 flex-wrap">
                                        <span className="text-xs text-slate-400">
                                            PDF Document
                                        </span>
                                        {getStatusBadge(doc)}
                                    </div>

                                    {status === "Failed" && errorMsg && (
                                        <p className="text-[11px] text-rose-400 mt-1 break-words">
                                            {errorMsg}
                                        </p>
                                    )}
                                </div>
                            </div>

                            <div className="flex items-center gap-1 flex-shrink-0">
                                {status === "Failed" && onRetry && (
                                    <button
                                        onClick={() => onRetry(filename)}
                                        className="
                                            text-indigo-400
                                            hover:bg-indigo-950
                                            p-2
                                            rounded-lg
                                            transition
                                        "
                                        title="Retry Indexing"
                                    >
                                        <FiRefreshCw size={16} />
                                    </button>
                                )}

                                <button
                                    onClick={() => onDelete(filename)}
                                    className="
                                        text-rose-400
                                        hover:bg-rose-950
                                        hover:text-rose-300
                                        p-2
                                        rounded-lg
                                        transition
                                    "
                                    title="Delete Document"
                                >
                                    <FiTrash2 size={18} />
                                </button>
                            </div>
                        </div>
                    </motion.div>
                );
            })}
        </div>
    );
}
