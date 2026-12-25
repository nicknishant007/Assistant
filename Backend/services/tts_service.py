import logging
import os
import tempfile

import edge_tts


logger = logging.getLogger(__name__)


async def text_to_speech(text: str) -> str:
    temp_file = tempfile.NamedTemporaryFile(
        suffix=".mp3",
        delete=False
    )
    audio_path = temp_file.name

    try:
        temp_file.close()
        communicate = edge_tts.Communicate(
            text=text,
            voice="en-US-AriaNeural"
        )

        await communicate.save(audio_path)
        return audio_path
    except BaseException:
        try:
            os.remove(audio_path)
        except FileNotFoundError:
            pass
        except OSError as exc:
            logger.warning(
                "tts_temp_file_cleanup_failed error_type=%s",
                type(exc).__name__,
            )
        raise
