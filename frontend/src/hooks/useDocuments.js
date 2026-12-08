import { useCallback, useEffect, useRef, useState } from "react";
import toast from "react-hot-toast";

import {
    abortUpload,
    completeUpload,
    deleteDocument,
    getDocuments,
    indexDocumentBatch,
    initUpload,
    uploadFileToSignedUrl,
} from "../services/api";

const MAX_PDF_BYTES = 10 * 1024 * 1024; // 10 MB

export default function useDocuments(userId = null) {
    const [documents, setDocuments] = useState([]);
    const [loading, setLoading] = useState(false);
    const [error, setError] = useState("");
    const activeIndexingRef = useRef(false);

    const refreshDocuments = useCallback(async () => {
        if (!userId) {
            setDocuments([]);
            return;
        }
        try {
            setLoading(true);
            setError("");
            const response = await getDocuments();
            setDocuments(response.documents || []);
        } catch (err) {
            const message = err.message || "Failed to load documents.";
            setError(message);
            toast.error(message);
        } finally {
            setLoading(false);
        }
    }, [userId]);

    const driveIndexing = useCallback(async (initialDoc) => {
        if (!initialDoc || activeIndexingRef.current) return initialDoc;

        let currentDoc = initialDoc;
        activeIndexingRef.current = true;
        try {
            while (currentDoc && currentDoc.status === "Processing") {
                setDocuments([currentDoc]);
                const nextRes = await indexDocumentBatch(currentDoc.filename);
                currentDoc = nextRes.document;
                if (currentDoc) {
                    setDocuments([currentDoc]);
                }
            }
            return currentDoc;
        } finally {
            activeIndexingRef.current = false;
        }
    }, []);

    // ----------------------------
    // Upload PDF via Signed URL + Bounded Indexing
    // ----------------------------
    async function upload(file) {
        if (!file) return;

        if (documents.length >= 1) {
            toast.error("A PDF is already uploaded. Please remove the existing PDF before uploading another.");
            return;
        }

        const isPdfExt = file.name.toLowerCase().endsWith(".pdf");
        const validMime = !file.type || file.type === "application/pdf";
        if (!isPdfExt || !validMime) {
            toast.error("Only PDF files (.pdf) are supported.");
            return;
        }

        if (file.size <= 0) {
            toast.error("The selected PDF file is empty.");
            return;
        }

        if (file.size > MAX_PDF_BYTES) {
            toast.error("Maximum PDF size is 10 MB.");
            return;
        }

        const tempId = `temp-${Date.now()}`;
        const tempDoc = {
            filename: tempId,
            original_filename: file.name,
            status: "Uploading",
            created_at: new Date().toISOString(),
        };
        setDocuments([tempDoc]);

        let reservedFilename = null;

        try {
            setError("");
            const initRes = await initUpload(file);
            reservedFilename = initRes.filename;

            await uploadFileToSignedUrl(initRes.signed_url, file);

            const completeRes = await completeUpload(reservedFilename);
            let doc = completeRes.document;
            setDocuments(doc ? [doc] : []);

            if (doc && doc.status === "Processing") {
                doc = await driveIndexing(doc);
            }

            if (doc && doc.status === "Indexed") {
                toast.success(`${doc.original_filename || file.name} indexed and ready!`);
            } else if (doc && doc.status === "Failed") {
                const errMsg = doc.error_message || "Indexing failed.";
                setError(errMsg);
                toast.error(errMsg);
            }
        } catch (err) {
            const shouldAbort =
                reservedFilename &&
                (!err.status || (err.status >= 400 && err.status < 500 && err.status !== 429));
            if (shouldAbort) {
                try {
                    await abortUpload(reservedFilename);
                } catch {
                    // Best-effort cleanup
                }
            }

            await refreshDocuments();
            const message = err.message || "Upload failed.";
            setError(message);
            toast.error(message);
        }
    }

    // ----------------------------
    // Retry Indexing
    // ----------------------------
    async function retry(filename) {
        try {
            setError("");
            setDocuments((prev) =>
                prev.map((doc) =>
                    doc.filename === filename
                        ? { ...doc, status: "Processing", error_message: null }
                        : doc
                )
            );
            const res = await indexDocumentBatch(filename);
            let doc = res.document;
            if (doc && doc.status === "Processing") {
                doc = await driveIndexing(doc);
            } else if (doc) {
                setDocuments([doc]);
            }

            if (doc && doc.status === "Indexed") {
                toast.success(`${doc.original_filename || filename} indexed and ready!`);
            } else if (doc && doc.status === "Failed") {
                toast.error(doc.error_message || "Indexing retry failed.");
            }
        } catch (err) {
            await refreshDocuments();
            const message = err.message || "Unable to retry indexing.";
            setError(message);
            toast.error(message);
        }
    }

    // ----------------------------
    // Delete Document
    // ----------------------------
    async function remove(filename) {
        try {
            setLoading(true);
            setError("");
            await deleteDocument(filename);
            setDocuments((prev) => prev.filter((doc) => (doc.filename || doc) !== filename));
            toast.success("Document deleted.");
        } catch (err) {
            const message = err.message || "Delete failed.";
            setError(message);
            toast.error(message);
        } finally {
            setLoading(false);
        }
    }

    // Initial fetch on mount / user change
    useEffect(() => {
        if (!userId) {
            setDocuments([]);
            return;
        }
        let cancelled = false;

        async function loadInitial() {
            try {
                const response = await getDocuments();
                if (!cancelled) {
                    const docs = response.documents || [];
                    setDocuments(docs);
                    const pending = docs.find((d) => d.status === "Processing");
                    if (pending) {
                        driveIndexing(pending).catch((err) => {
                            if (!cancelled) {
                                toast.error(err.message || "Resuming indexing failed.");
                            }
                        });
                    }
                }
            } catch (err) {
                if (!cancelled) {
                    const message = err.message || "Failed to load documents.";
                    setError(message);
                    toast.error(message);
                }
            }
        }

        loadInitial();

        return () => {
            cancelled = true;
        };
    }, [userId, driveIndexing]);

    return {
        documents,
        loading,
        error,
        upload,
        remove,
        retry,
        refreshDocuments,
    };
}
