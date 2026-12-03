"""Speak with a microphone that sends only silence (2 Dec 2026: AirPods as a
Mac's input, or the mic permission off) says what to fix, instead of
"Didn't catch anything"."""
import array
import io
import wave

import deps
import workers


def _wav(samples) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(array.array("h", samples).tobytes())
    return buf.getvalue()


def test_all_zero_take_is_silent():
    assert deps.silent_recording(_wav([0] * 16000))
    assert deps.silent_recording(_wav([0, 1, -1] * 100))


def test_room_noise_is_not_silent():
    assert not deps.silent_recording(_wav([0, 3, -4, 12, -8] * 3200))


def test_empty_or_broken_take_is_not_called_silent_by_mistake():
    assert deps.silent_recording(_wav([]))          # nothing recorded at all
    assert not deps.silent_recording(b"not a wav")


def test_message_names_the_device_and_what_to_do():
    msg = deps.silent_mic_message("Test AirPods")
    assert "Test AirPods" in msg
    assert "Microphone" in msg or "microphone" in msg
    assert "Speak again" in msg
    assert "pip" not in msg.lower()
    assert deps.silent_mic_message("")              # still a full sentence


def _run(monkeypatch, wav: bytes):
    import core_bridge as CB
    heard = []
    monkeypatch.setattr(CB.voice, "record_until", lambda stop: wav)
    monkeypatch.setattr(CB.voice, "transcribe",
                        lambda w, cfg: heard.append(w) or ("hello", "en"))
    monkeypatch.setattr(deps, "input_device_name", lambda: "Test Mic")
    w = workers.RecordWorker({})
    out = {"done": [], "failed": []}
    w.done.connect(lambda t, l: out["done"].append(t))
    w.failed.connect(out["failed"].append)
    w.run()                                          # in this thread, no event loop
    return out, heard


def test_silent_take_never_reaches_whisper(monkeypatch):
    out, heard = _run(monkeypatch, _wav([0] * 16000))
    assert heard == [] and out["done"] == []
    assert len(out["failed"]) == 1 and "Test Mic" in out["failed"][0]


def test_real_take_is_transcribed(monkeypatch):
    out, heard = _run(monkeypatch, _wav([0, 50, -40, 200] * 4000))
    assert out["done"] == ["hello"] and out["failed"] == [] and len(heard) == 1
