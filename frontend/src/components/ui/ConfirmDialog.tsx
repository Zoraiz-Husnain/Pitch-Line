import { useEffect } from "react";
import { AnimatePresence, motion } from "motion/react";
import { Button } from "./Button";
import { MOTION_DURATION, PITCHLINE_EASE } from "./motionTokens";

interface ConfirmDialogProps {
  open: boolean;
  title: string;
  description: string;
  confirmLabel?: string;
  cancelLabel?: string;
  danger?: boolean;
  loading?: boolean;
  onConfirm: () => void;
  onClose: () => void;
}

export function ConfirmDialog({
  open,
  title,
  description,
  confirmLabel = "Confirm",
  cancelLabel = "Keep running",
  danger = false,
  loading = false,
  onConfirm,
  onClose,
}: ConfirmDialogProps) {
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  return (
    <AnimatePresence>
      {open && (
        <motion.div
          className="pl-dialog-backdrop"
          role="dialog"
          aria-modal="true"
          aria-labelledby="pl-dialog-title"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          transition={{ duration: MOTION_DURATION.fast, ease: PITCHLINE_EASE }}
          onClick={onClose}
        >
          <motion.div
            className="pl-dialog"
            initial={{ opacity: 0, y: 6 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: 6 }}
            transition={{ duration: MOTION_DURATION.fast, ease: PITCHLINE_EASE }}
            onClick={(e) => e.stopPropagation()}
          >
            <h2 id="pl-dialog-title" className="pl-h2">{title}</h2>
            <p className="pl-text-sec" style={{ margin: "8px 0 20px" }}>{description}</p>
            <div className="pl-row" style={{ justifyContent: "flex-end" }}>
              <Button variant="secondary" onClick={onClose}>{cancelLabel}</Button>
              <Button variant={danger ? "danger" : "primary"} loading={loading} onClick={onConfirm}>
                {confirmLabel}
              </Button>
            </div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
