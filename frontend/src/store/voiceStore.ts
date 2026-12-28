import { create } from "zustand";

import {
  voiceApi,
  MAX_AUDIO_BYTES
} from "@/lib/api/voice";

import {
  ApiError
} from "@/lib/api/client";

import type {
  RecordingState
} from "@/types";

import { useChatStore } from "./chatStore";

import {
  useConversationStore
} from "./conversationStore";

import { useAuthStore } from "./authStore";


// ==========================================
// RECORDING CONFIGURATION
// ==========================================

// Backend allows 120 seconds.
// Leave a small margin for audio encoding.

export const RECORD_SECONDS = 119;


// ==========================================
// VOICE STATE
// ==========================================

interface VoiceState {

  recordingState:
    | RecordingState
    | "starting"
    | "ready";

  error: string | null;

  startedAt: number;

  startRecording: () => Promise<void>;

  cancelRecording: () => void;

  send: (
    id: string | null
  ) => Promise<string | undefined>;
}


// ==========================================
// INTERNAL RECORDING RESOURCES
// ==========================================

let recorder: MediaRecorder | undefined;

let ready: Blob | undefined;

let timer:
  | ReturnType<typeof setTimeout>
  | undefined;

let generation = 0;

let sending: {
  id: string | null;
  controller: AbortController;
  muted?: boolean;
} | undefined;

let player: HTMLAudioElement | undefined;


// ==========================================
// RELEASE MICROPHONE AND RECORDER
// ==========================================

function releaseRecorder() {

  clearTimeout(timer);

  timer = undefined;

  const active = recorder;

  recorder = undefined;

  if (!active) {
    return;
  }

  active.ondataavailable = null;

  active.onstop = null;

  active.onerror = null;

  try {

    if (active.state !== "inactive") {

      active.stop();
    }

  } finally {

    active.stream
      .getTracks()
      .forEach((track) => track.stop());
  }
}


// ==========================================
// STOP CURRENT AUDIO PLAYBACK
// ==========================================

function stopPlayback() {

  if (!player) {
    return;
  }

  player.pause();

  player.removeAttribute("src");

  player.load();

  player = undefined;
}


// ==========================================
// PLAY ASSISTANT AUDIO RESPONSE
// ==========================================

export function playReply(url: string) {

  stopPlayback();

  const audio = new Audio(url);

  player = audio;

  const clearPlayer = () => {

    if (player === audio) {

      player = undefined;
    }
  };

  audio.onended = clearPlayer;

  audio.onerror = clearPlayer;

  void audio.play().catch(() => {

    if (player === audio) {

      player = undefined;
    }
  });
}


// ==========================================
// CONVERT BASE64 AUDIO TO BLOB URL
// ==========================================

function replyUrl(
  base64?: string
): string | undefined {

  if (!base64?.trim()) {

    return undefined;
  }

  try {

    const bytes = Uint8Array.from(
      atob(base64),
      (c) => c.charCodeAt(0)
    );

    if (!bytes.length) {

      return undefined;
    }

    const audioBlob = new Blob(
      [bytes],
      {
        type: "audio/mpeg"
      }
    );

    return URL.createObjectURL(audioBlob);

  } catch {

    // Preserve the text response even if
    // audio decoding fails.

    return undefined;
  }
}


// ==========================================
// VOICE STORE
// ==========================================

export const useVoiceStore = create<VoiceState>(
  (set, get) => ({

    recordingState: "idle",

    error: null,

    startedAt: 0,


    // ======================================
    // CANCEL RECORDING OR REQUEST
    // ======================================

    cancelRecording: () => {

      ++generation;

      sending?.controller.abort();

      sending = undefined;

      releaseRecorder();

      ready = undefined;

      set({
        recordingState: "idle",
        startedAt: 0,
        error: null
      });
    },


    // ======================================
    // START MICROPHONE RECORDING
    // ======================================

    startRecording: async () => {

      if (
        !["idle", "error"].includes(
          get().recordingState
        )
      ) {

        return;
      }

      stopPlayback();

      const current = ++generation;

      set({
        recordingState: "starting",
        error: null
      });

      let stream: MediaStream | undefined;


      // ==================================
      // RECORDING FAILURE HANDLER
      // ==================================

      const fail = (message: string) => {

        if (generation !== current) {

          return;
        }

        get().cancelRecording();

        set({
          recordingState: "error",
          error: message
        });
      };


      try {

        // Request microphone access.

        stream = await navigator.mediaDevices
          .getUserMedia({
            audio: true
          });


        // User cancelled while waiting
        // for microphone permission.

        if (current !== generation) {

          stream.getTracks().forEach(
            (track) => track.stop()
          );

          return;
        }


        // Create browser audio recorder.

        const active = new MediaRecorder(stream);

        recorder = active;

        const chunks: Blob[] = [];

        let bytes = 0;


        // ==================================
        // COLLECT AUDIO CHUNKS
        // ==================================

        active.ondataavailable = (event) => {

          if (
            current !== generation ||
            !event.data.size
          ) {

            return;
          }

          bytes += event.data.size;

          if (bytes > MAX_AUDIO_BYTES) {

            fail(
              "Recording exceeds 25 MiB. Record a shorter message."
            );

            return;
          }

          chunks.push(event.data);
        };


        // ==================================
        // HANDLE RECORDING ERRORS
        // ==================================

        active.onerror = () => {

          fail(
            "Recording failed. Please record again."
          );
        };


        // ==================================
        // FINALIZE RECORDING
        // ==================================

        active.onstop = () => {

          if (current !== generation) {

            return;
          }

          const blob = new Blob(
            chunks,
            {
              type:
                active.mimeType ||
                chunks[0]?.type ||
                "audio/webm"
            }
          );

          chunks.length = 0;

          releaseRecorder();

          if (!blob.size) {

            return fail(
              "No audio was recorded."
            );
          }

          ready = blob;

          set({
            recordingState: "ready",
            error: null
          });
        };


        // ==================================
        // START CHUNK COLLECTION
        // ==================================

        active.start(1000);


        // ==================================
        // AUTOMATIC RECORDING STOP
        // ==================================

        timer = setTimeout(() => {

          if (
            recorder === active &&
            active.state === "recording"
          ) {

            active.stop();
          }

        }, RECORD_SECONDS * 1000);


        set({
          recordingState: "recording",
          startedAt: Date.now()
        });

      } catch {

        stream?.getTracks().forEach(
          (track) => track.stop()
        );

        fail(
          "Microphone access or recording is unavailable."
        );
      }
    },


    // ======================================
    // SEND RECORDING TO BACKEND
    // ======================================

    send: async (id) => {

      if (
        get().recordingState !== "ready" ||
        !ready
      ) {

        return;
      }

      const current = generation;

      const controller = new AbortController();

      sending = {
        id,
        controller
      };

      // Keep the recording locally until
      // the backend request finishes.

      const blob = ready;

      ready = undefined;

      set({
        recordingState: "processing",
        error: null
      });


      try {

        // ==================================
        // SEND AUDIO REQUEST
        // ==================================

        const reply = await voiceApi.send(
          blob,
          id,
          controller.signal
        );


        // Ignore cancelled or outdated requests.

        if (current !== generation) {

          return;
        }


        // ==================================
        // PREPARE RESPONSE AUDIO
        // ==================================

        const url = replyUrl(
          reply.audio_base64
        );

        const chat = useChatStore.getState();


        // ==================================
        // APPEND USER TRANSCRIPTION
        // ==================================

        chat.appendMessage(
          reply.conversation_id,
          "user",
          reply.user_message
        );


        // ==================================
        // APPEND ASSISTANT RESPONSE
        // ==================================

        chat.appendMessage(
          reply.conversation_id,
          "assistant",
          reply.response,
          url
        );


        // ==================================
        // UPDATE CONVERSATION STORE
        // ==================================

        useConversationStore
          .getState()
          .upsertLocal({
            id: reply.conversation_id,
            title: reply.user_message.slice(
              0,
              50
            ),
            updatedAt: new Date().toISOString()
          });


        // ==================================
        // PLAY RESPONSE AUDIO
        // ==================================

        if (url && !sending?.muted) {

          playReply(url);
        }


        // ==================================
        // RESET RECORDING STATE
        // ==================================

        set({
          recordingState: "idle",
          startedAt: 0,
          error: null
        });

        return reply.conversation_id;


      } catch (err) {

        // Ignore cancelled or outdated requests.

        if (generation !== current) {

          return;
        }


        // ==================================
        // BACKEND CAPACITY EXCEEDED
        // ==================================

        // Restore the recording only when
        // admission was explicitly rejected.

        if (
          err instanceof ApiError &&
          err.status === 503 &&
          err.code === "VOICE_CAPACITY_EXCEEDED" &&
          sending?.controller === controller &&
          !sending.muted
        ) {

          ready = blob;

          set({
            recordingState: "ready",
            startedAt: 0,
            error:
              "Voice service is busy. Recording retained. Please retry."
          });

          return;
        }


        // ==================================
        // OTHER REQUEST FAILURES
        // ==================================

        // Avoid replaying requests that might
        // have already executed agent actions.

        set({
          recordingState: "error",
          startedAt: 0,
          error:
            err instanceof Error
              ? err.message
              : "Voice request failed."
        });


      } finally {

        if (
          sending?.controller === controller
        ) {

          sending = undefined;
        }
      }
    }
  })
);


// ==========================================
// STOP AND SEND RECORDING
// ==========================================

export async function stopAndSend(
  id: string | null
) {

  const active = recorder;

  if (
    !active ||
    active.state !== "recording"
  ) {

    return;
  }

  const current = generation;


  // Wait for the final audio chunk
  // before sending the recording.

  const done = new Promise<void>((resolve) => {

    const unsubscribe = useVoiceStore.subscribe(
      (state) => {

        if (state.recordingState !== "recording") {

          unsubscribe();

          resolve();
        }
      }
    );
  });

  active.stop();

  await done;

  if (current === generation) {

    return useVoiceStore
      .getState()
      .send(id);
  }
}


// ==========================================
// MUTE PENDING RESPONSE
// ==========================================

export function mutePendingReply() {

  if (sending) {

    sending.muted = true;
  }

  stopPlayback();
}


// ==========================================
// CONVERSATION DELETION CLEANUP
// ==========================================

function discardVoiceConversation(
  id: string
) {

  if (sending?.id === id) {

    useVoiceStore
      .getState()
      .cancelRecording();
  }

  useChatStore
    .getState()
    .reset(id);
}


// ==========================================
// LISTEN FOR CONVERSATION REMOVAL
// ==========================================

if (typeof window !== "undefined") {

  window.addEventListener(
    "nuroflow:conversation-removed",
    (event) => {

      const id = (
        event as CustomEvent<string>
      ).detail;

      if (typeof id === "string") {

        discardVoiceConversation(id);
      }
    }
  );
}


// ==========================================
// RELEASE UNUSED AUDIO BLOB URLS
// ==========================================

useChatStore.subscribe((next, previous) => {

  const before = previous.messagesByConversation;

  const after = next.messagesByConversation;

  if (before === after) {

    return;
  }

  for (const id of Object.keys(before)) {

    if (before[id] === after[id]) {

      continue;
    }

    for (const { audioUrl } of before[id] ?? []) {

      if (!audioUrl?.startsWith("blob:")) {

        continue;
      }

      // Keep URL if another message still uses it.

      if (
        Object.values(after).some(
          (rows) => rows.some(
            (message) => message.audioUrl === audioUrl
          )
        )
      ) {

        continue;
      }

      if (player?.src === audioUrl) {

        stopPlayback();
      }

      URL.revokeObjectURL(audioUrl);
    }
  }
});


// ==========================================
// USER LOGOUT AND ACCOUNT CHANGE CLEANUP
// ==========================================

useAuthStore.subscribe((next, previous) => {

  if (
    next.status === "unauthenticated" ||
    (
      previous.user &&
      next.user &&
      previous.user.id !== next.user.id
    )
  ) {

    useVoiceStore
      .getState()
      .cancelRecording();

    stopPlayback();

    useChatStore.setState({
      messagesByConversation: {},
      isAssistantTyping: false,
      error: null
    });
  }
});