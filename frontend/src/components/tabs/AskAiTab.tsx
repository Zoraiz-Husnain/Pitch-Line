import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Bot, Mic, MicOff, Send, Square, Trash2, Volume2, VolumeX } from "lucide-react";
import { useAskMatchQuestion, useHealth } from "../../hooks/usePitchLine";
import type { ChatTurn, MatchChatResponse } from "../../types/api";
import { Badge } from "../ui/Badge";
import { Button } from "../ui/Button";
import { Card } from "../ui/Card";

interface SpeechRecognitionAlternativeLike {
  transcript: string;
}

interface SpeechRecognitionResultLike {
  isFinal: boolean;
  length: number;
  [index: number]: SpeechRecognitionAlternativeLike;
}

interface SpeechRecognitionEventLike {
  results: ArrayLike<SpeechRecognitionResultLike>;
}

interface SpeechRecognitionErrorEventLike {
  error: string;
}

interface SpeechRecognitionLike {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  onresult: ((ev: SpeechRecognitionEventLike) => void) | null;
  onerror: ((ev: SpeechRecognitionErrorEventLike) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
  abort: () => void;
}

type SpeechRecognitionCtor = new () => SpeechRecognitionLike;

function getSpeechRecognitionCtor(): SpeechRecognitionCtor | null {
  if (typeof window === "undefined") return null;
  const w = window as unknown as {
    SpeechRecognition?: SpeechRecognitionCtor;
    webkitSpeechRecognition?: SpeechRecognitionCtor;
  };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null;
}

function cleanForSpeech(text: string): string {
  return text
    .replace(/[#*_`~>-]+/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

interface Props {
  jobId: string;
  defaultModel: string | null;
}

interface ChatMessageEntry {
  id: string;
  role: "user" | "assistant";
  content: string;
  meta?: MatchChatResponse;
}

const STARTER_PROMPTS = [
  "Give me a plain-English summary of this clip",
  "Which visual tracks moved the most and when",
  "How well was the ball tracked and where was it lost",
  "Which candidate moments should I review first",
];

export function AskAiTab({ jobId, defaultModel }: Props) {
  const healthQuery = useHealth();
  const askMutation = useAskMatchQuestion(jobId);

  const installedModels = useMemo(() => healthQuery.data?.ollama.models ?? [], [healthQuery.data]);
  const ollamaAvailable = healthQuery.data?.ollama.available ?? false;
  const fallbackModelName = defaultModel || installedModels[0] || "qwen2.5:0.5b";

  const [selectedModel, setSelectedModel] = useState<string>(fallbackModelName);
  const [input, setInput] = useState("");
  const [messages, setMessages] = useState<ChatMessageEntry[]>([]);
  const [voiceReplyEnabled, setVoiceReplyEnabled] = useState(true);
  const [isListening, setIsListening] = useState(false);
  const [speakingMessageId, setSpeakingMessageId] = useState<string | null>(null);
  const [voiceError, setVoiceError] = useState<string | null>(null);

  const recognitionRef = useRef<SpeechRecognitionLike | null>(null);
  const sttSupported = getSpeechRecognitionCtor() !== null;
  const ttsSupported = typeof window !== "undefined" && "speechSynthesis" in window && typeof SpeechSynthesisUtterance !== "undefined";

  const stopSpeaking = useCallback(() => {
    if (ttsSupported) {
      window.speechSynthesis.cancel();
    }
    setSpeakingMessageId(null);
  }, [ttsSupported]);

  const speakText = useCallback(
    (text: string, messageId: string) => {
      if (!ttsSupported) return;
      const cleaned = cleanForSpeech(text);
      if (!cleaned) return;
      window.speechSynthesis.cancel();
      const utterance = new SpeechSynthesisUtterance(cleaned);
      utterance.lang = "en-US";
      utterance.rate = 1.02;
      utterance.onend = () => setSpeakingMessageId((curr) => (curr === messageId ? null : curr));
      utterance.onerror = () => setSpeakingMessageId((curr) => (curr === messageId ? null : curr));
      setSpeakingMessageId(messageId);
      window.speechSynthesis.speak(utterance);
    },
    [ttsSupported]
  );

  const stopListening = useCallback(() => {
    if (recognitionRef.current) {
      recognitionRef.current.onresult = null;
      recognitionRef.current.onerror = null;
      recognitionRef.current.onend = null;
      try {
        recognitionRef.current.stop();
      } catch {
        // Ignore if already stopped.
      }
      recognitionRef.current = null;
    }
    setIsListening(false);
  }, []);

  useEffect(() => {
    setMessages([]);
    stopListening();
    stopSpeaking();
  }, [jobId, stopListening, stopSpeaking]);

  useEffect(() => {
    return () => {
      stopListening();
      stopSpeaking();
    };
  }, [stopListening, stopSpeaking]);

  useEffect(() => {
    if (installedModels.length > 0 && !installedModels.includes(selectedModel)) {
      setSelectedModel(defaultModel && installedModels.includes(defaultModel) ? defaultModel : installedModels[0]);
    }
  }, [defaultModel, installedModels, selectedModel]);

  const modelOptions = Array.from(
    new Set([fallbackModelName, ...installedModels].filter((m): m is string => Boolean(m)))
  );

  const submitQuestion = async (rawQuestion: string) => {
    const trimmed = rawQuestion.trim();
    if (!trimmed || askMutation.isPending) return;

    stopListening();
    stopSpeaking();
    setVoiceError(null);

    const userMsg: ChatMessageEntry = {
      id: `u-${Date.now()}`,
      role: "user",
      content: trimmed,
    };
    const history: ChatTurn[] = messages.map((m) => ({ role: m.role, content: m.content }));
    setMessages((prev) => [...prev, userMsg]);
    setInput("");

    try {
      const reply = await askMutation.mutateAsync({
        question: trimmed,
        model: selectedModel,
        history,
      });
      const assistantId = `a-${Date.now()}`;
      setMessages((prev) => [
        ...prev,
        {
          id: assistantId,
          role: "assistant",
          content: reply.answer,
          meta: reply,
        },
      ]);
      if (voiceReplyEnabled) {
        speakText(reply.answer, assistantId);
      }
    } catch {
      // Error state is rendered via askMutation.error below.
    }
  };

  const toggleDictation = () => {
    if (isListening) {
      stopListening();
      return;
    }
    const Ctor = getSpeechRecognitionCtor();
    if (!Ctor) {
      setVoiceError("Voice dictation is not supported in this browser. Use Microsoft Edge or Google Chrome.");
      return;
    }

    stopSpeaking();
    setVoiceError(null);

    const recognition = new Ctor();
    recognition.lang = "en-US";
    recognition.interimResults = true;
    recognition.continuous = false;

    recognition.onresult = (event) => {
      let transcript = "";
      let isFinal = false;
      for (let i = 0; i < event.results.length; i++) {
        const res = event.results[i];
        transcript += res[0]?.transcript ?? "";
        if (res.isFinal) isFinal = true;
      }
      setInput(transcript);
      if (isFinal && transcript.trim()) {
        stopListening();
        void submitQuestion(transcript);
      }
    };

    recognition.onerror = (event) => {
      if (event.error === "not-allowed" || event.error === "service-not-allowed") {
        setVoiceError("Microphone access was blocked. Allow microphone permission in the browser to dictate.");
      } else if (event.error === "no-speech") {
        setVoiceError("No speech detected. Click Dictate and speak clearly near your microphone.");
      } else if (event.error !== "aborted") {
        setVoiceError(`Voice input error (${event.error}). You can still type your question below.`);
      }
      stopListening();
    };

    recognition.onend = () => {
      recognitionRef.current = null;
      setIsListening(false);
    };

    try {
      recognitionRef.current = recognition;
      setIsListening(true);
      recognition.start();
    } catch {
      setVoiceError("Could not start microphone dictation. Check microphone permissions.");
      stopListening();
    }
  };

  return (
    <div className="pl-stack">
      <Card>
        <div className="pl-between" style={{ flexWrap: "wrap", gap: 12, marginBottom: 14 }}>
          <div>
            <h3 className="pl-h3">Ask PitchLine AI about this clip</h3>
            <p className="pl-text-muted" style={{ margin: "4px 0 0" }}>
              Answers are grounded strictly in measured tracking metrics and candidate moments (raw video is never sent).
            </p>
          </div>
          <div className="pl-row" style={{ gap: 10 }}>
            <Badge status={ollamaAvailable ? "completed" : "warning"}>
              {ollamaAvailable ? "Ollama connected" : "Ollama offline · local fallback"}
            </Badge>
            <select
              aria-label="Ollama model"
              className="pl-select"
              style={{ width: "auto", minWidth: 165 }}
              value={selectedModel}
              onChange={(e) => setSelectedModel(e.target.value)}
            >
              {modelOptions.map((m) => (
                <option key={m} value={m}>
                  {m}
                </option>
              ))}
            </select>
            {ttsSupported && (
              <Button
                size="sm"
                variant={voiceReplyEnabled ? "primary" : "secondary"}
                aria-pressed={voiceReplyEnabled}
                onClick={() => {
                  const next = !voiceReplyEnabled;
                  setVoiceReplyEnabled(next);
                  if (!next) stopSpeaking();
                }}
                title="Automatically read AI answers aloud"
              >
                {voiceReplyEnabled ? <Volume2 size={14} strokeWidth={1.5} /> : <VolumeX size={14} strokeWidth={1.5} />}
                <span>{voiceReplyEnabled ? "Voice replies on" : "Voice replies off"}</span>
              </Button>
            )}
            {messages.length > 0 && (
              <Button
                size="sm"
                variant="secondary"
                onClick={() => {
                  stopSpeaking();
                  setMessages([]);
                }}
              >
                <Trash2 size={14} strokeWidth={1.5} />
                <span>Clear</span>
              </Button>
            )}
          </div>
        </div>

        <div className="pl-row" style={{ flexWrap: "wrap", gap: 8, marginBottom: 14 }}>
          {STARTER_PROMPTS.map((prompt) => (
            <button
              key={prompt}
              type="button"
              className="pl-btn pl-btn-sm pl-btn-secondary"
              disabled={askMutation.isPending}
              onClick={() => submitQuestion(prompt)}
            >
              {prompt}
            </button>
          ))}
        </div>

        <div
          style={{
            border: "1px solid var(--border)",
            borderRadius: "var(--radius-md)",
            background: "var(--surface-raised)",
            padding: 16,
            minHeight: 240,
            maxHeight: 420,
            overflowY: "auto",
            display: "flex",
            flexDirection: "column",
            gap: 12,
          }}
        >
          {messages.length === 0 ? (
            <div className="pl-text-muted" style={{ margin: "auto", textAlign: "center", maxWidth: 460 }}>
              <Bot size={22} strokeWidth={1.5} style={{ marginBottom: 8, color: "var(--green)" }} />
              <div style={{ fontWeight: 500, color: "var(--ink-secondary)", marginBottom: 4 }}>
                Ask any question about track activity, ball visibility, or moments to inspect
              </div>
              <div>
                Pick a starter question above or type your own question below.
              </div>
            </div>
          ) : (
            messages.map((msg) => (
              <div
                key={msg.id}
                style={{
                  alignSelf: msg.role === "user" ? "flex-end" : "flex-start",
                  maxWidth: "85%",
                  background: msg.role === "user" ? "var(--green-soft)" : "var(--surface)",
                  border: `1px solid ${msg.role === "user" ? "var(--ok-border)" : "var(--border)"}`,
                  borderRadius: "var(--radius-md)",
                  padding: "12px 16px",
                }}
              >
                <div className="pl-between" style={{ gap: 10, marginBottom: 6 }}>
                  <span style={{ fontSize: "0.78rem", fontWeight: 600, color: "var(--ink-secondary)" }}>
                    {msg.role === "user" ? "You" : "PitchLine Assistant"}
                  </span>
                  <div className="pl-row" style={{ gap: 6 }}>
                    {msg.meta && (
                      <Badge status={msg.meta.fallback_used ? "warning" : "completed"}>
                        {msg.meta.provider === "ollama" ? `Ollama · ${msg.meta.model}` : "Local fallback"}
                      </Badge>
                    )}
                    {msg.role === "assistant" && ttsSupported && (
                      <Button
                        size="sm"
                        variant="ghost"
                        aria-label={speakingMessageId === msg.id ? "Stop speaking" : "Read answer aloud"}
                        onClick={() =>
                          speakingMessageId === msg.id ? stopSpeaking() : speakText(msg.content, msg.id)
                        }
                      >
                        {speakingMessageId === msg.id ? (
                          <>
                            <Square size={12} strokeWidth={1.5} />
                            <span>Stop</span>
                          </>
                        ) : (
                          <>
                            <Volume2 size={13} strokeWidth={1.5} />
                            <span>Speak</span>
                          </>
                        )}
                      </Button>
                    )}
                  </div>
                </div>
                <div style={{ whiteSpace: "pre-wrap", fontSize: "0.9rem", lineHeight: 1.55, color: "var(--ink)" }}>
                  {msg.content}
                </div>
                {msg.meta?.fallback_used && msg.meta.fallback_reason && (
                  <div className="pl-text-muted" style={{ marginTop: 6, fontSize: "0.78rem" }}>
                    Local fallback reason: {msg.meta.fallback_reason}
                  </div>
                )}
              </div>
            ))
          )}

          {askMutation.isPending && (
            <div className="pl-text-sec" style={{ fontSize: "0.85rem" }}>
              Querying {selectedModel} with measured clip metrics...
            </div>
          )}
        </div>

        {voiceError && (
          <div className="pl-banner pl-banner-warn" style={{ marginTop: 12 }}>
            {voiceError}
          </div>
        )}

        {askMutation.isError && (
          <div className="pl-banner pl-banner-err" style={{ marginTop: 12 }}>
            {askMutation.error.message}
          </div>
        )}

        <form
          onSubmit={(e) => {
            e.preventDefault();
            submitQuestion(input);
          }}
          className="pl-row"
          style={{ marginTop: 12, gap: 10, alignItems: "flex-end" }}
        >
          <div className="pl-field" style={{ flex: 1 }}>
            <label htmlFor="ask-ai-input">Your question</label>
            <textarea
              id="ask-ai-input"
              className="pl-input"
              rows={2}
              placeholder={
                isListening
                  ? "Listening... speak your question now"
                  : "Type a question or click Dictate to speak..."
              }
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  submitQuestion(input);
                }
              }}
              style={{ resize: "vertical", minHeight: 46, paddingTop: 10, paddingBottom: 10 }}
            />
          </div>
          <Button
            type="button"
            variant={isListening ? "danger" : "secondary"}
            disabled={!sttSupported || askMutation.isPending}
            title={
              !sttSupported
                ? "Voice dictation requires Microsoft Edge or Google Chrome"
                : isListening
                  ? "Stop dictating"
                  : "Dictate your question with your microphone"
            }
            onClick={toggleDictation}
          >
            {isListening ? <MicOff size={14} strokeWidth={1.5} /> : <Mic size={14} strokeWidth={1.5} />}
            <span>{isListening ? "Stop" : "Dictate"}</span>
          </Button>
          <Button type="submit" variant="primary" loading={askMutation.isPending} disabled={!input.trim()}>
            <Send size={14} strokeWidth={1.5} />
            <span>Ask</span>
          </Button>
        </form>
      </Card>
    </div>
  );
}
