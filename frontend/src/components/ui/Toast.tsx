import { createContext, useCallback, useContext, useState, type ReactNode } from "react";
import { X } from "lucide-react";
import { triggerTactileFeedback } from "./preferences";

interface ToastItem {
  id: number;
  message: string;
  tone: "ok" | "err";
}

interface ToastContextValue {
  pushToast: (message: string, tone?: "ok" | "err") => void;
}

const ToastContext = createContext<ToastContextValue>({ pushToast: () => {} });

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<ToastItem[]>([]);

  const pushToast = useCallback((message: string, tone: "ok" | "err" = "ok") => {
    const id = Date.now() + Math.floor(Math.random() * 1000);
    setToasts((prev) => [...prev.slice(-3), { id, message, tone }]);
    triggerTactileFeedback();
    setTimeout(() => {
      setToasts((prev) => prev.filter((t) => t.id !== id));
    }, 3200);
  }, []);

  return (
    <ToastContext.Provider value={{ pushToast }}>
      {children}
      <div className="pl-toast-stack" aria-live="polite" aria-atomic="true">
        {toasts.map((t) => (
          <div key={t.id} className={`pl-toast ${t.tone === "err" ? "pl-toast-err" : ""}`}>
            <span>{t.message}</span>
            <button
              type="button"
              className="pl-btn pl-btn-ghost pl-btn-icon pl-btn-sm"
              aria-label="Dismiss notification"
              onClick={() => setToasts((prev) => prev.filter((x) => x.id !== t.id))}
            >
              <X size={14} strokeWidth={1.5} />
            </button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}

export function useToast() {
  return useContext(ToastContext);
}
