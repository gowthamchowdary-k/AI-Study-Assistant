import { useRef, useEffect } from "react";
import DocumentList from "./DocumentList";

export default function Sidebar({
    documents,
    upload,
    remove,
    retry,
    uploadTrigger,
}) {
    const fileInput = useRef(null);
    const hasExistingDocument = documents.length >= 1;

    function chooseFile() {
        fileInput.current?.click();
    }

    useEffect(() => {
        if (uploadTrigger) {
            uploadTrigger.current = chooseFile;
        }
    }, [uploadTrigger]);

    async function handleFile(event) {
        const file = event.target.files[0];
        if (!file) return;

        try {
            await upload(file);
        } finally {
            event.target.value = "";
        }
    }

    return (
        <aside
            className="
                w-full
                md:w-80
                bg-slate-900
                border-b
                md:border-b-0
                md:border-r
                p-4
                md:p-5
                shadow-sm
                flex
                flex-col
                h-full
            "
        >
            {/* Sidebar Title */}
            <h2 className="text-lg md:text-xl font-semibold mb-4">
                📄 Document
            </h2>

            {/* Upload Button */}
            <button
                onClick={chooseFile}
                disabled={hasExistingDocument}
                title={
                    hasExistingDocument
                        ? "Remove your existing PDF before uploading a new one."
                        : "Upload a PDF (max 10 MB)"
                }
                className="
                    w-full
                    bg-indigo-600
                    hover:bg-indigo-700
                    disabled:bg-slate-800 disabled:text-slate-400
                    disabled:cursor-not-allowed
                    transition
                    text-white
                    py-2.5
                    rounded-lg
                    font-medium
                "
            >
                Upload PDF
            </button>

            <input
                ref={fileInput}
                type="file"
                accept=".pdf,application/pdf"
                hidden
                onChange={handleFile}
            />

            {/* Document List */}
            <div className="mt-5 flex-1 overflow-y-auto">
                <DocumentList
                    documents={documents}
                    onDelete={remove}
                    onRetry={retry}
                />
            </div>

            {/* Footer */}
            <div className="mt-6 pt-4 border-t border-slate-700 text-center">
                <p className="text-[11px] text-slate-400">
                    AI Study Assistant v1.0
                </p>
            </div>
        </aside>
    );
}
