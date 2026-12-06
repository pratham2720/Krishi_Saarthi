// src/context/AuthContext.tsx
import React, { createContext, useContext, useState, useEffect, ReactNode, useRef, useCallback } from "react";
import { useToast } from "@/hooks/use-toast";
import { apiGet, apiPost, setUnauthorizedHandler } from "@/lib/api";
const SESSION_TIMEOUT_MS = 30 * 60 * 1000; // 30 minutes

interface User {
    id: number;
    username: string;
    email?: string;
}

interface AuthContextType {
    user: User | null;
    token: string | null;
    isAuthenticated: boolean;
    isLoading: boolean;
    login: (username: string, password: string) => Promise<{ success: boolean; error?: string }>;
    signup: (username: string, email: string, password: string) => Promise<{ success: boolean; error?: string }>;
    logout: () => void;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

export const AuthProvider = ({ children }: { children: ReactNode }) => {
    const [token, setToken] = useState<string | null>(() => localStorage.getItem("authToken"));
    const [user, setUser] = useState<User | null>(() => {
        try {
            const raw = localStorage.getItem("authUser");
            return raw ? JSON.parse(raw) : null;
        } catch {
            return null;
        }
    });
    const [isLoading, setIsLoading] = useState(false);
    const { toast } = useToast();

    // Use refs for timers and listeners to avoid stale closures
    const logoutTimerRef = useRef<NodeJS.Timeout | null>(null);

    const logout = useCallback(async () => {
        const currentToken = localStorage.getItem("authToken");
        localStorage.removeItem("authToken");
        localStorage.removeItem("authUser");
        setToken(null);
        setUser(null);
        if (currentToken) {
            try {
                await apiPost("/logout", {});
            } catch { /* best-effort */ }
        }
        if (logoutTimerRef.current) clearTimeout(logoutTimerRef.current);
    }, []);

    // Register global 401 interceptor so API calls auto-logout on expired tokens
    useEffect(() => {
        setUnauthorizedHandler(() => {
            logout();
            toast({
                title: "Session Expired",
                description: "Your session has expired. Please log in again.",
                variant: "destructive",
            });
        });
    }, [logout, toast]);

    const resetTimer = useCallback(() => {
        const currentToken = localStorage.getItem("authToken");
        if (!currentToken) return;

        if (logoutTimerRef.current) clearTimeout(logoutTimerRef.current);

        logoutTimerRef.current = setTimeout(() => {
            logout();
            toast({
                title: "Session Expired",
                description: "You have been logged out due to inactivity.",
                variant: "destructive",
            });
        }, SESSION_TIMEOUT_MS);
    }, [logout, toast]);

    // Validate token on mount only
    useEffect(() => {
        const validateToken = async () => {
            const storedToken = localStorage.getItem("authToken");
            if (!storedToken) return;

            try {
                await apiGet("/test_token");
            } catch (error: any) {
                if (error?.status === 401) {
                    logout();
                }
            }
        };

        validateToken();
    }, [logout]);

    // Setup activity listeners when authenticated
    useEffect(() => {
        if (!token) return;

        const events = ['mousedown', 'keydown', 'scroll', 'touchstart'];
        resetTimer();

        let lastReset = 0;
        const handleActivity = () => {
            const now = Date.now();
            if (now - lastReset > 30000) {
                resetTimer();
                lastReset = now;
            }
        };

        events.forEach(event => document.addEventListener(event, handleActivity));

        return () => {
            if (logoutTimerRef.current) clearTimeout(logoutTimerRef.current);
            events.forEach(event => document.removeEventListener(event, handleActivity));
        };
    }, [token, resetTimer]);

    const login = async (username: string, password: string): Promise<{ success: boolean; error?: string }> => {
        try {
            const data = await apiPost<{ token: string; user: User }>("/login", { username, password });

            localStorage.setItem("authToken", data.token);
            localStorage.setItem("authUser", JSON.stringify(data.user));
            setToken(data.token);
            setUser(data.user);

            return { success: true };
        } catch (error: any) {
            const message = (error?.data && (error.data.error || error.data.detail)) || error?.message || "Invalid credentials. Please try again.";
            return { success: false, error: message };
        }
    };

    const signup = async (username: string, email: string, password: string): Promise<{ success: boolean; error?: string }> => {
        try {
            const data = await apiPost<{ token?: string; user?: User; message?: string; email_verification_required?: boolean }>(
                "/signup",
                { username, email, password }
            );

            if (data.email_verification_required) {
                return { success: true };
            }

            if (!data.token || !data.user) {
                return { success: false, error: data.message || "Signup failed" };
            }

            localStorage.setItem("authToken", data.token);
            localStorage.setItem("authUser", JSON.stringify(data.user));
            setToken(data.token);
            setUser(data.user);

            return { success: true };
        } catch (error: any) {
            const message = error?.message || (error instanceof Error ? error.message : "Signup failed. Please try again.");
            return { success: false, error: message };
        }
    };

    return (
        <AuthContext.Provider
            value={{
                user,
                token,
                isAuthenticated: !!token,
                isLoading,
                login,
                signup,
                logout,
            }}
        >
            {isLoading ? (
                <div className="min-h-screen flex items-center justify-center bg-background">
                    <div className="w-8 h-8 rounded-full border-4 border-l-transparent border-green-600 animate-spin" />
                </div>
            ) : (
                children
            )}
        </AuthContext.Provider>
    );
};

export const useAuth = () => {
    const context = useContext(AuthContext);
    if (!context) {
        throw new Error("useAuth must be used within an AuthProvider");
    }
    return context;
};
