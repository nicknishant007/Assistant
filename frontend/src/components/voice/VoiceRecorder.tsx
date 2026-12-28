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


  // ========================================
  // CLEANUP ON NAVIGATION
  // ========================================

  useEffect(() => {

    view.current += 1;

    const leave = () => {

      view.current += 1;

      const store = useVoiceStore.getState();

      if (store.recordingState !== "processing") {

        store.cancelRecording();

      } else {

        // The backend may already have executed
        // a Calendar or Notion operation.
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


  // ========================================
  // RECORDING TIMER
  // ========================================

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


  // ========================================
  // SUBMIT AUDIO
  // ========================================

  async function submit() {

    const originalView = view.current;

    const id = conversationId ?? null;

    const result =
      recordingState === "ready"
        ? await send(id)
        : await stopAndSend(id);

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


  // ========================================
  // IDLE STATE
  // ========================================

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


  // ========================================
  // RECORDING AND READY STATE
  // ========================================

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
            className="flex items-end gap-0.5"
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


        {/* Remaining recording time */}

        <span>

          {ready
            ? "Recording stopped"
            : `${Math.max(
                0,
                RECORD_SECONDS - elapsed
              )}s left`}

        </span>


        {/* Cancel recording */}

        <button
          type="button"
          aria-label="Discard recording"
          onClick={cancelRecording}
          className="text-ink/70 hover:text-danger"
        >

          <X size={16} />

        </button>


        {/* Stop or send recording */}

        <button
          type="button"
          aria-label={
            ready
              ? "Send recording"
              : "Stop and send recording"
          }
          onClick={submit}
          className="text-ink"
        >

          {ready
            ? "Send"
            : <Square size={16} />
          }

        </button>

      </div>
    );
  }


  // ========================================
  // MICROPHONE AND PROCESSING STATE
  // ========================================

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


  // ========================================
  // ERROR STATE
  // ========================================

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