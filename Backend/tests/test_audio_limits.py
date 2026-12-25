import asyncio
import importlib.util
import io
import sys
import tempfile
import types
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from fastapi import UploadFile
from fastapi import HTTPException
from utils.audio_validation import AudioFileError

from utils.audio_validation import (
    AudioDurationLimitExceeded,
    AudioUploadTooLarge,
    copy_upload_in_chunks,
    get_decoded_audio_duration,
)


class ChunkedUpload:
    def __init__(self, chunks):
        self.chunks = list(chunks)

    async def read(self, _size):
        return self.chunks.pop(0) if self.chunks else b""


class FakeAudioContainer:
    def __init__(self, frames):
        self.streams = SimpleNamespace(audio=[object()])
        self.frames = frames

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return None

    def decode(self, *, audio):
        self.asserted_audio_index = audio
        return iter(self.frames)


def load_voice_route():
    auth_module = types.ModuleType("dependencies.auth")
    auth_module.UserIdentity = SimpleNamespace
    auth_module.get_async_current_user = lambda: None

    chat_module = types.ModuleType("services.chat_service")
    async def unused_chat_service(**_kwargs):
        return None
    chat_module.chat_service = unused_chat_service

    stt_module = types.ModuleType("services.stt_service")
    stt_module.speech_to_text = lambda _path: ""

    tts_module = types.ModuleType("services.tts_service")
    async def unused_tts(_text):
        return ""
    tts_module.text_to_speech = unused_tts

    module_path = Path(__file__).resolve().parents[1] / "api" / "routes" / "voice.py"
    spec = importlib.util.spec_from_file_location(
        "nuroflow_test_voice_route",
        module_path,
    )
    module = importlib.util.module_from_spec(spec)

    with patch.dict(
        sys.modules,
        {
            "dependencies.auth": auth_module,
            "services.chat_service": chat_module,
            "services.stt_service": stt_module,
            "services.tts_service": tts_module,
        },
    ):
        spec.loader.exec_module(module)

    return module


def load_tts_service(communicate_factory):
    fake_edge_tts = types.ModuleType("edge_tts")
    fake_edge_tts.Communicate = communicate_factory
    module_path = Path(__file__).resolve().parents[1] / "services" / "tts_service.py"
    spec = importlib.util.spec_from_file_location(
        "nuroflow_test_tts_service",
        module_path,
    )
    module = importlib.util.module_from_spec(spec)

    with patch.dict(sys.modules, {"edge_tts": fake_edge_tts}):
        spec.loader.exec_module(module)

    return module


class AudioLimitTests(unittest.IsolatedAsyncioTestCase):
    async def test_upload_is_copied_in_chunks_and_rejects_over_limit(self):
        destination = io.BytesIO()
        copied = await copy_upload_in_chunks(
            ChunkedUpload([b"1234", b"5678"]),
            destination,
            max_bytes=8,
            chunk_size=4,
        )
        self.assertEqual(copied, 8)
        self.assertEqual(destination.getvalue(), b"12345678")

        too_large_destination = io.BytesIO()
        with self.assertRaises(AudioUploadTooLarge):
            await copy_upload_in_chunks(
                ChunkedUpload([b"1234", b"5678"]),
                too_large_destination,
                max_bytes=7,
                chunk_size=4,
            )
        self.assertEqual(too_large_destination.getvalue(), b"1234")

    def test_decoded_duration_is_counted_and_capped(self):
        one_second = SimpleNamespace(samples=48000, sample_rate=48000)
        container = FakeAudioContainer([one_second, one_second])

        with patch("utils.audio_validation.av.open", return_value=container):
            with self.assertRaises(AudioDurationLimitExceeded):
                get_decoded_audio_duration("synthetic.audio", 1.5)

        self.assertEqual(container.asserted_audio_index, 0)

    def test_empty_decoded_audio_is_rejected(self):
        container = FakeAudioContainer([])

        with patch("utils.audio_validation.av.open", return_value=container):
            with self.assertRaises(AudioFileError):
                get_decoded_audio_duration("synthetic.audio", 120.0)

    def test_real_silent_wav_duration_uses_decoded_samples(self):
        with tempfile.TemporaryDirectory() as directory:
            audio_path = Path(directory) / "synthetic-silence.wav"
            with wave.open(str(audio_path), "wb") as audio_file:
                audio_file.setnchannels(1)
                audio_file.setsampwidth(2)
                audio_file.setframerate(8000)
                audio_file.writeframes(bytes(16000))

            duration = get_decoded_audio_duration(str(audio_path), 2.0)

        self.assertAlmostEqual(duration, 1.0, places=2)

    async def test_input_upload_is_removed_when_stt_fails(self):
        voice_route = load_voice_route()
        upload = UploadFile(
            file=io.BytesIO(b"synthetic audio data"),
            filename="synthetic.wav",
        )
        current_user = SimpleNamespace(id="synthetic-user")
        original_named_temp_file = tempfile.NamedTemporaryFile

        with tempfile.TemporaryDirectory() as directory:
            def create_temp_file(*args, **kwargs):
                kwargs["dir"] = directory
                return original_named_temp_file(*args, **kwargs)

            with (
                patch.object(
                    voice_route.tempfile,
                    "NamedTemporaryFile",
                    side_effect=create_temp_file,
                ),
                patch.object(voice_route, "get_decoded_audio_duration", return_value=1.0),
                patch.object(voice_route, "speech_to_text", side_effect=RuntimeError("fake")),
            ):
                with self.assertRaises(RuntimeError):
                    await voice_route.voice_chat(
                        file=upload,
                        conversation_id=None,
                        current_user=current_user,
                    )

            self.assertEqual(list(Path(directory).iterdir()), [])

    async def test_oversized_upload_is_rejected_and_removed(self):
        voice_route = load_voice_route()
        voice_route.MAX_AUDIO_BYTES = 4
        upload = UploadFile(
            file=io.BytesIO(b"too large"),
            filename="synthetic.wav",
        )
        original_named_temp_file = tempfile.NamedTemporaryFile

        with tempfile.TemporaryDirectory() as directory:
            def create_temp_file(*args, **kwargs):
                kwargs["dir"] = directory
                return original_named_temp_file(*args, **kwargs)

            with patch.object(
                voice_route.tempfile,
                "NamedTemporaryFile",
                side_effect=create_temp_file,
            ):
                with self.assertRaises(HTTPException) as raised:
                    await voice_route.voice_chat(
                        file=upload,
                        conversation_id=None,
                        current_user=SimpleNamespace(id="synthetic-user"),
                    )

            self.assertEqual(raised.exception.status_code, 413)
            self.assertEqual(list(Path(directory).iterdir()), [])

    async def test_client_cancellation_cleans_input_upload(self):
        voice_route = load_voice_route()
        upload = UploadFile(
            file=io.BytesIO(b"synthetic audio data"),
            filename="synthetic.wav",
        )
        original_named_temp_file = tempfile.NamedTemporaryFile

        async def cancel_tts(_text):
            raise asyncio.CancelledError

        with tempfile.TemporaryDirectory() as directory:
            def create_temp_file(*args, **kwargs):
                kwargs["dir"] = directory
                return original_named_temp_file(*args, **kwargs)

            with (
                patch.object(
                    voice_route.tempfile,
                    "NamedTemporaryFile",
                    side_effect=create_temp_file,
                ),
                patch.object(voice_route, "get_decoded_audio_duration", return_value=1.0),
                patch.object(voice_route, "speech_to_text", return_value="synthetic text"),
                patch.object(
                    voice_route,
                    "chat_service",
                    new=AsyncMock(return_value=SimpleNamespace(
                        conversation_id="synthetic-conversation",
                        response="synthetic response",
                    )),
                ),
                patch.object(voice_route, "text_to_speech", side_effect=cancel_tts),
            ):
                with self.assertRaises(asyncio.CancelledError):
                    await voice_route.voice_chat(
                        file=upload,
                        conversation_id=None,
                        current_user=SimpleNamespace(id="synthetic-user"),
                    )

            self.assertEqual(list(Path(directory).iterdir()), [])

    async def test_tts_output_is_removed_when_synthesis_fails(self):
        class FailingCommunicate:
            def __init__(self, **_kwargs):
                pass

            async def save(self, output_path):
                Path(output_path).write_bytes(b"partial output")
                raise RuntimeError("synthetic synthesis failure")

        tts_service = load_tts_service(lambda **kwargs: FailingCommunicate(**kwargs))
        original_named_temp_file = tempfile.NamedTemporaryFile

        with tempfile.TemporaryDirectory() as directory:
            def create_temp_file(*args, **kwargs):
                kwargs["dir"] = directory
                return original_named_temp_file(*args, **kwargs)

            with patch.object(
                tts_service.tempfile,
                "NamedTemporaryFile",
                side_effect=create_temp_file,
            ):
                with self.assertRaises(RuntimeError):
                    await tts_service.text_to_speech("synthetic response")

            self.assertEqual(list(Path(directory).iterdir()), [])

    async def test_tts_output_is_removed_when_synthesis_is_cancelled(self):
        class CancelledCommunicate:
            def __init__(self, **_kwargs):
                pass

            async def save(self, output_path):
                Path(output_path).write_bytes(b"partial output")
                raise asyncio.CancelledError

        tts_service = load_tts_service(lambda **kwargs: CancelledCommunicate(**kwargs))
        original_named_temp_file = tempfile.NamedTemporaryFile

        with tempfile.TemporaryDirectory() as directory:
            def create_temp_file(*args, **kwargs):
                kwargs["dir"] = directory
                return original_named_temp_file(*args, **kwargs)

            with patch.object(
                tts_service.tempfile,
                "NamedTemporaryFile",
                side_effect=create_temp_file,
            ):
                with self.assertRaises(asyncio.CancelledError):
                    await tts_service.text_to_speech("synthetic response")

            self.assertEqual(list(Path(directory).iterdir()), [])


if __name__ == "__main__":
    unittest.main()
