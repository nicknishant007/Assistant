import { apiClient } from "./client";


// ==========================================
// AUDIO CONFIGURATION
// ==========================================

export const MAX_AUDIO_BYTES = 25 * 1024 * 1024;


// ==========================================
// VOICE RESPONSE
// ==========================================

export interface VoiceResponse {
  conversation_id: string;
  response: string;
  user_message: string;
  audio_base64: string;
}


// ==========================================
// VOICE API
// ==========================================

export const voiceApi = {

  async send(
    blob: Blob,
    conversationId?: string | null,
    signal?: AbortSignal
  ): Promise<VoiceResponse> {

    // Validate audio size.
    if (!blob.size || blob.size > MAX_AUDIO_BYTES) {
      throw new Error(
        "Record a non-empty clip up to 25 MiB."
      );
    }

    // Detect actual recording format.
    const mime = (blob.type.split(";")[0] ?? "").toLowerCase();
    const ext = mime.includes("mp4")
      ? "mp4"
      : mime.includes("ogg")
      ? "ogg"
      : mime.includes("wav")
      ? "wav"
      : mime.includes("webm")
      ? "webm"
      : "bin";

    // Prepare multipart request.
    const form = new FormData();

    form.append(
      "file",
      blob,
      "recording." + ext
    );

    if (conversationId) {
      form.append(
        "conversation_id",
        conversationId
      );
    }

    // Send audio to backend.
    const { data } = await apiClient.post<VoiceResponse>(
      "/voice",
      form,
      { signal }
    );

    return data;
  }
};