"use client";

import {
  useEffect,
  useRef,
  useState
} from "react";

import {
  Mic,
  Square,
  X,
  Loader2
} from "lucide-react";

import {
  RECORD_SECONDS,
  mutePendingReply,
  stopAndSend,
  useVoiceStore
} from "@/store/voiceStore";

import {
  useConversationStore
} from "@/store/conversationStore";

import {
  IconButton
} from "@/components/ui/IconButton";


// ==========================================
// VOICE RECORDER COMPONENT
// ==========================================

export function VoiceRecorder({
  conversationId,
  onSent
}: {
  conversationId?: string | null;
  onSent?: (conversationId?: string) => void;
}) {

  const {
    recordingState,
    startedAt,
    startRecording,
    cancelRecording,
    send,
    error
  } = useVoiceStore();

  const [elapsed, setElapsed] = useState(0);

  const view = useRef(0);


  // ==========================================
  // CONVERSATION AND PAGE CLEANUP
  // ==========================================

  useEffect(() => {

    view.current += 1;

    const leave = () => {

      view.current += 1;

      const store = useVoiceStore.getState();

      if (store.recordingState !== "processing") {

        store.cancelRecording();

      } else {

        mutePendingReply();
      }
    };

    window.addEventListener(
      "pagehide",
      leave
    );

    return () => {

      window.removeEventListener(
        "pagehide",
        leave
      );

      leave();
    };

  }, [conversationId]);


  // ==========================================
  // RECORDING TIMER
  // ==========================================

  useEffect(() => {

    if (recordingState !== "recording") {
      return;
    }

    const tick = () => {

      setElapsed(
        Math.floor(
          (Date.now() - startedAt) / 1000
        )
      );
    };

    tick();

    const timer = window.setInterval(
      tick,
      250
    );

    return () => window.clearInterval(timer);

  }, [startedAt, recordingState]);


  // ==========================================
  // SUBMIT OR RETRY RECORDING
  // ==========================================

  async function submit() {

    const originalView = view.current;

    const id = conversationId ?? null;

    const result =
      recordingState === "ready"
        ? await send(id)
        : await stopAndSend(id);

    // Avoid switching conversations if the user
    // navigated away during processing.

    if (
      result &&
      view.current === originalView
    ) {

      useConversationStore
        .getState()
        .setActive(result);

      onSent?.(result);
    }
  }


  // ==========================================
  // IDLE STATE
  // ==========================================

  if (recordingState === "idle") {

    return (
      <IconButton
        type="button"
        aria-label="Start voice recording"
        tone="mint"
        onClick={startRecording}
      >
        <Mic size={18} />
      </IconButton>
    );
  }


  // ==========================================
  // RECORDING OR READY STATE
  // ==========================================

  if (
    recordingState === "recording" ||
    recordingState === "ready"
  ) {

    const ready = recordingState === "ready";

    return (
      <div
        className="
          flex items-center gap-2
          rounded-md border-3 border-ink
          bg-pink px-3 py-1.5
          text-sm shadow-sm
        "
      >

        {/* Recording waveform */}

        {!ready && (

          <div
            className="flex items-center gap-0.5"
            aria-hidden
          >

            {[6, 12, 8, 14, 5].map((h, i) => (

              <span
                key={i}
                className="
                  w-1 animate-pulse
                  rounded-full bg-ink
                "
                style={{
                  height: h,
                  animationDelay: `${i * 100}ms`
                }}
              />

            ))}

          </div>

        )}


        {/* Recording duration or retry message */}

        <span role="status">

          {ready
            ? error ?? "Recording stopped"
            : `${Math.max(
                0,
                RECORD_SECONDS - elapsed
              )}s left`}

        </span>


        {/* Discard recording */}

        <button
          type="button"
          aria-label="Discard recording"
          onClick={cancelRecording}
          className="text-ink/70 hover:text-danger"
        >

          <X size={16} />

        </button>


        {/* Stop, send or retry recording */}

        <button
          type="button"
          aria-label={
            ready
              ? error
                ? "Retry voice recording"
                : "Send recording"
              : "Stop and send recording"
          }
          onClick={submit}
          className="text-ink font-medium"
        >

          {ready
            ? error
              ? "Retry"
              : "Send"
            : <Square size={16} />}

        </button>

      </div>
    );
  }


  // ==========================================
  // STARTING OR PROCESSING STATE
  // ==========================================

  if (
    recordingState === "starting" ||
    recordingState === "processing"
  ) {

    return (
      <div
        role="status"
        className="
          flex items-center gap-2
          rounded-md border-3 border-ink
          bg-surface px-3 py-1.5
          text-sm shadow-sm
        "
      >

        <Loader2
          size={16}
          className="animate-spin"
        />

        {recordingState === "starting" ? (

          <button
            type="button"
            onClick={cancelRecording}
          >

            Cancel microphone request

          </button>

        ) : (

          "Processing…"

        )}

      </div>
    );
  }


  // ==========================================
  // ERROR STATE
  // ==========================================

  return (
    <div
      role="alert"
      className="
        flex items-center gap-2
        rounded-md border-3 border-ink
        bg-surface px-3 py-1.5
        text-sm text-danger shadow-sm
      "
    >

      {error ?? "Voice failed."}

      <button
        type="button"
        onClick={startRecording}
        className="underline"
      >

        Record again

      </button>

    </div>
  );
}