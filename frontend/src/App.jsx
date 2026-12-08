import { useEffect, useState, useCallback } from "react";
import toast from "react-hot-toast";

import LoginPage from "./pages/LoginPage";
import RegisterPage from "./pages/RegisterPage";
import StudyBuddyPage from "./pages/StudyBuddyPage";
import { getCurrentUser, setUnauthorizedHandler } from "./services/api";

export default function App() {
    const [user, setUser] = useState(null);
    const [checkingAuth, setCheckingAuth] = useState(true);
    const [authView, setAuthView] = useState("login");

    const handleLogout = useCallback(() => {
        localStorage.removeItem("token");
        setUser(null);
        setAuthView("login");
    }, []);

    useEffect(() => {
        setUnauthorizedHandler(() => {
            setUser(null);
            setAuthView("login");
        });

        let cancelled = false;

        async function verifySession() {
            const token = localStorage.getItem("token");
            if (!token) {
                if (!cancelled) setCheckingAuth(false);
                return;
            }

            try {
                const res = await getCurrentUser();
                if (!cancelled && res.success && res.user) {
                    setUser(res.user);
                } else if (!cancelled) {
                    localStorage.removeItem("token");
                    setUser(null);
                }
            } catch {
                if (!cancelled) {
                    localStorage.removeItem("token");
                    setUser(null);
                }
            } finally {
                if (!cancelled) setCheckingAuth(false);
            }
        }

        verifySession();

        return () => {
            cancelled = true;
            setUnauthorizedHandler(null);
        };
    }, []);

    function handleAuthSuccess(_token, authedUser) {
        setUser(authedUser);
    }

    function onLogoutClick() {
        handleLogout();
        toast.success("Logged out.");
    }

    if (checkingAuth) {
        return (
            <div className="min-h-screen flex items-center justify-center bg-slate-950 text-white">
                <div className="flex flex-col items-center gap-3">
                    <div className="w-8 h-8 border-2 border-blue-500/30 border-t-blue-500 rounded-full animate-spin"></div>
                    <p className="text-sm text-slate-400">Loading your study workspace...</p>
                </div>
            </div>
        );
    }

    if (!user) {
        if (authView === "register") {
            return (
                <RegisterPage
                    onRegisterSuccess={handleAuthSuccess}
                    onNavigateToLogin={() => setAuthView("login")}
                />
            );
        }

        return (
            <LoginPage
                onLoginSuccess={handleAuthSuccess}
                onNavigateToRegister={() => setAuthView("register")}
            />
        );
    }

    return (
        <StudyBuddyPage
            user={user}
            onLogout={onLogoutClick}
        />
    );
}
