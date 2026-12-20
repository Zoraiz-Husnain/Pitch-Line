import { useEffect, useRef, useState } from "react";
import { ChevronDown } from "lucide-react";
import { Button } from "./Button";

export interface DropdownOption {
  id: string;
  label: string;
  available: boolean;
  hint?: string | null;
  onSelect: () => void;
}

interface DropdownMenuProps {
  label: string;
  items: DropdownOption[];
  disabled?: boolean;
}

export function DropdownMenu({ label, items, disabled = false }: DropdownMenuProps) {
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const handleOutside = (e: MouseEvent) => {
      if (rootRef.current && !rootRef.current.contains(e.target as Node)) setOpen(false);
    };
    const handleKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    window.addEventListener("mousedown", handleOutside);
    window.addEventListener("keydown", handleKey);
    return () => {
      window.removeEventListener("mousedown", handleOutside);
      window.removeEventListener("keydown", handleKey);
    };
  }, [open]);

  return (
    <div className="pl-dropdown" ref={rootRef}>
      <Button
        size="sm"
        disabled={disabled}
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => setOpen((o) => !o)}
      >
        <span>{label}</span>
        <ChevronDown size={14} strokeWidth={1.5} aria-hidden="true" />
      </Button>
      {open && (
        <div className="pl-dropdown-menu" role="menu">
          {items.map((item) => (
            <button
              key={item.id}
              type="button"
              role="menuitem"
              className="pl-dropdown-item"
              title={item.hint || undefined}
              onClick={() => {
                setOpen(false);
                item.onSelect();
              }}
            >
              <span>{item.label}</span>
              {!item.available && <span className="pl-text-muted">Unavailable</span>}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
