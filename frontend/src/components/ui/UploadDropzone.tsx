import { useRef, useState } from "react";
import { Film, Upload } from "lucide-react";

interface UploadDropzoneProps {
  file: File | null;
  onFileSelected: (file: File | null) => void;
}

const ALLOWED_EXTS = [".mp4", ".mov", ".avi", ".mkv"];

export function UploadDropzone({ file, onFileSelected }: UploadDropzoneProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const [validationError, setValidationError] = useState<string | null>(null);

  const acceptFile = (candidate: File | null) => {
    setValidationError(null);
    if (!candidate) {
      onFileSelected(null);
      return;
    }
    const lower = candidate.name.toLowerCase();
    if (!ALLOWED_EXTS.some((ext) => lower.endsWith(ext))) {
      setValidationError("Unsupported video format. Choose an MP4, MOV, AVI, or MKV file.");
      onFileSelected(null);
      return;
    }
    onFileSelected(candidate);
  };

  return (
    <div>
      <div
        role="button"
        tabIndex={0}
        aria-label="Upload match video dropzone"
        className={`pl-dropzone ${dragging ? "pl-dropzone-active" : ""}`}
        onClick={() => inputRef.current?.click()}
        onKeyDown={(e) => {
          if (e.key === "Enter" || e.key === " ") {
            e.preventDefault();
            inputRef.current?.click();
          }
        }}
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragging(false);
          acceptFile(e.dataTransfer.files?.[0] ?? null);
        }}
      >
        <input
          ref={inputRef}
          type="file"
          accept=".mp4,.mov,.avi,.mkv"
          style={{ display: "none" }}
          onChange={(e) => acceptFile(e.target.files?.[0] ?? null)}
        />
        {file ? (
          <div className="pl-row" style={{ justifyContent: "center" }}>
            <Film size={18} strokeWidth={1.5} style={{ color: "var(--green)" }} />
            <span style={{ fontWeight: 500 }}>{file.name}</span>
            <span className="pl-text-muted pl-mono">
              ({(file.size / (1024 * 1024)).toFixed(1)} MB)
            </span>
          </div>
        ) : (
          <div>
            <Upload size={18} strokeWidth={1.5} style={{ color: "var(--ink-muted)" }} />
            <div style={{ fontWeight: 500, marginTop: 8 }}>
              Drop a football video here, or click to browse
            </div>
            <div className="pl-text-muted" style={{ marginTop: 4 }}>
              Supports MP4, MOV, AVI, and MKV files stored locally on this machine
            </div>
          </div>
        )}
      </div>
      {validationError && (
        <div className="pl-banner pl-banner-err" style={{ marginTop: 8 }}>
          {validationError}
        </div>
      )}
    </div>
  );
}
