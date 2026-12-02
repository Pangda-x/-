"""Offline recording preparation and voice cloning for the Windows studio."""
import functools
import io
from pathlib import Path
import re
import subprocess
import tempfile
import threading
import wave

import cn2an
import numpy as np
import sherpa_onnx as sherpa

from tools.voice_audio import trim


LOCAL = Path(".local")
TTS = LOCAL / "sherpa-onnx-zipvoice-distill-int8-zh-en-emilia"
ASR = LOCAL / "sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2024-07-17"
RATE = 24000
recognizer_lock = threading.Lock()


def pcm_bytes(samples):
    return (np.clip(samples, -1, 1) * 32767).round().astype("<i2").tobytes()


def wav_bytes(samples, rate=RATE):
    out = io.BytesIO()
    with wave.open(out, "wb") as wav:
        wav.setparams((1, 2, rate, 0, "NONE", ""))
        wav.writeframes(pcm_bytes(samples))
    return out.getvalue()


def wav_samples(raw):
    with wave.open(io.BytesIO(raw), "rb") as wav:
        return np.frombuffer(wav.readframes(wav.getnframes()), dtype="<i2").astype("float32") / 32768


def convert(raw, args):
    # Phone recordings can store their index at the end. Give the decoder a seekable input.
    with tempfile.NamedTemporaryFile(dir=LOCAL, delete_on_close=False) as source:
        source.write(raw)
        source.close()
        result = subprocess.run(
            [str(LOCAL / "ffmpeg.exe"), "-hide_banner", "-loglevel", "error", "-nostdin",
             "-protocol_whitelist", "file", "-format_whitelist",
             "wav,mp3,mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,ogg,flac,aac,aiff,avi,asf", "-i", source.name,
             "-vn", *args, "-ac", "1", "-ar", str(RATE), "-f", "s16le", "pipe:1"],
            capture_output=True, timeout=60, creationflags=subprocess.CREATE_NO_WINDOW,
        )
    if result.returncode or not result.stdout:
        raise ValueError("这段录音读不出来，请换一个声音文件再试。")
    return np.frombuffer(result.stdout, dtype="<i2").astype("float32") / 32768


@functools.lru_cache(maxsize=1)
def recognizer():
    return sherpa.OfflineRecognizer.from_sense_voice(
        model=str(ASR / "model.int8.onnx"), tokens=str(ASR / "tokens.txt"),
        num_threads=3, language="auto", use_itn=True,
    )


def transcribe(samples):
    with recognizer_lock:
        model = recognizer()
        stream = model.create_stream()
        stream.accept_waveform(RATE, samples)
        model.decode_stream(stream)
        return re.sub(r"<\|[^|]+\|>", "", stream.result.text).strip()


def prepare(raw):
    samples = trim(convert(raw, ["-t", "25", "-af", "highpass=f=65"]), RATE)
    if len(samples) > 14 * RATE:
        # End at a quiet gap near ten seconds instead of cutting in the middle of a word.
        hop = RATE // 20
        window = samples[8 * RATE:13 * RATE].reshape(-1, hop)
        energy = np.mean(window ** 2, axis=1)
        silence = energy < max(1e-6, np.percentile(energy, 85) * .002)
        gaps = np.flatnonzero(silence[1:-1] & silence[:-2] & silence[2:]) + 1
        cut = gaps[np.argmin(abs(gaps - 40))] if len(gaps) else np.argmin(energy)
        samples = samples[:8 * RATE + (cut + 1) * hop]
    if len(samples) < 3 * RATE or np.max(np.abs(samples)) < .006:
        raise ValueError("声音太短或太轻了，请录至少 3 秒能听清的说话声。")
    text = transcribe(samples)
    if not text:
        raise ValueError("没听清说话声，请选一段只有自己说话的录音。")
    return wav_bytes(samples), text, round(len(samples) / RATE, 2)


@functools.lru_cache(maxsize=1)
def synthesizer():
    model = sherpa.OfflineTtsZipvoiceModelConfig(
        tokens=str(TTS / "tokens.txt"), encoder=str(TTS / "encoder.int8.onnx"),
        decoder=str(TTS / "decoder.int8.onnx"), vocoder=str(LOCAL / "vocos_24khz.onnx"),
        lexicon=",".join(map(str, (TTS / "lexicon.txt", LOCAL / "lexicon-en-us.txt"))),
    )
    config = sherpa.OfflineTtsConfig(model=sherpa.OfflineTtsModelConfig(zipvoice=model, num_threads=4))
    if not config.validate():
        raise RuntimeError("配音文件不完整。")
    return sherpa.OfflineTts(config)


def sentences(text):
    groups = []
    for sentence in re.findall(r"[^。！？!?\n]+[。！？!?]*", text):
        sentence = sentence.strip()
        while len(sentence) > 80:
            cuts = list(re.finditer(r"[，,、；;：:\s]", sentence[:80]))
            cut = cuts[-1].end() if cuts and cuts[-1].end() >= 20 else 80
            groups.append(sentence[:cut])
            sentence = sentence[cut:].strip()
        if sentence:
            groups.append(sentence)
    return [part for part in groups if any(c.isalnum() for c in part)]


def spoken_text(text):
    if not re.search(r"\d", text):
        return text
    # Read phone numbers and codes with leading zeroes digit by digit.
    text = re.sub(r"(?<!\d)(?:1[3-9]\d{9}|0\d+|\d{17,})(?!\d)",
                  lambda match: cn2an.an2cn(match.group(), "direct"), text)
    return cn2an.transform(text, "an2cn")


def narrate(text, speed, voice, update):
    parts = sentences(spoken_text(text))
    if not parts:
        raise ValueError("请先写一句想念的台词。")
    config = sherpa.GenerationConfig()
    config.reference_audio = wav_samples(voice["audio"])
    config.reference_sample_rate = RATE
    config.reference_text = spoken_text(voice["words"])
    config.num_steps = 4
    engine = synthesizer()
    blocks = []
    for index, sentence in enumerate(parts, 1):
        update(f"正在配第 {index} 句，共 {len(parts)} 句")
        audio = engine.generate(sentence, config)
        samples = np.asarray(audio.samples, dtype="float32")
        if audio.sample_rate != RATE or not len(samples) or not np.all(np.isfinite(samples)):
            raise ValueError(f"第 {index} 句没有念出来，可以改写这句话再试。")
        samples = trim(samples, RATE)
        peak = np.max(np.abs(samples))
        if peak < .0005:
            raise ValueError(f"第 {index} 句没有声音，请检查台词。")
        if blocks:
            blocks.append(np.zeros(round(RATE * .32), dtype="float32"))
        blocks.append(samples / peak)
    combined = np.concatenate(blocks)
    if speed != 1:
        combined = convert(wav_bytes(combined * .85), ["-af", f"atempo={speed}"])
    combined *= 10 ** (-9 / 20) / max(np.max(np.abs(combined)), 1e-6)
    return wav_bytes(combined), round(len(combined) / RATE, 2)
