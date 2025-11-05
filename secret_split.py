#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import argparse
import base64
import math
import os
import random
import struct
import sys
import wave
from typing import Tuple

try:
    from PIL import Image, ImageDraw
except ImportError:
    Image = None
    ImageDraw = None

# =========================================================
# Pomocnicze: bity i prefix długości
# =========================================================

def bytes_to_bits(data: bytes) -> list[int]:
    bits = []
    for b in data:
        for i in range(8):
            bits.append((b >> (7 - i)) & 1)
    return bits

def bits_to_bytes(bits: list[int]) -> bytes:
    if len(bits) % 8 != 0:
        bits = bits[: len(bits) // 8 * 8]
    out = bytearray()
    for i in range(0, len(bits), 8):
        val = 0
        for j in range(8):
            val = (val << 1) | (bits[i + j] & 1)
        out.append(val)
    return bytes(out)

def add_len_prefix(payload: bytes) -> bytes:
    return struct.pack(">I", len(payload)) + payload

def strip_len_prefix(payload: bytes) -> bytes:
    if len(payload) < 4:
        raise ValueError("Za mało danych (brak nagłówka długości).")
    L = struct.unpack(">I", payload[:4])[0]
    body = payload[4:]
    if len(body) < L:
        raise ValueError("Dane są krótsze niż deklarowana długość.")
    return body[:L]

# =========================================================
# Sekret 3-z-3 XOR
# =========================================================

def split_secret_xor(secret: bytes) -> Tuple[bytes, bytes, bytes]:
    rng = random.SystemRandom()
    r1 = bytes(rng.randrange(0, 256) for _ in range(len(secret)))
    r2 = bytes(rng.randrange(0, 256) for _ in range(len(secret)))
    s3 = bytes(a ^ b ^ c for a, b, c in zip(secret, r1, r2))
    return r1, r2, s3  # text, audio, image

def join_secret_xor(s1: bytes, s2: bytes, s3: bytes) -> bytes:
    if not (len(s1) == len(s2) == len(s3)):
        raise ValueError("Udziały mają różne długości — nie można zrekonstruować.")
    return bytes(a ^ b ^ c for a, b, c in zip(s1, s2, s3))

# =========================================================
# Tekst: Base64
# =========================================================

def save_text_share(path_txt: str, share: bytes) -> None:
    with open(path_txt, "w", encoding="utf-8") as f:
        f.write(base64.b64encode(share).decode("ascii"))

def load_text_share(path_txt: str) -> bytes:
    with open(path_txt, "r", encoding="utf-8") as f:
        return base64.b64decode(f.read().strip())

# =========================================================
# AUDIO (WAV, 16-bit PCM, MONO) — słyszalny BFSK
# bit 0 -> 1200 Hz, bit 1 -> 2200 Hz, 30 ms/bit
# =========================================================

SR = 44100
FREQ0 = 1200.0
FREQ1 = 2200.0
BIT_DUR = 0.03
AMP = 0.6
PREAMBLE_BITS = 32

def _sine_wave(freq: float, n_samples: int, sr: int) -> list[int]:
    out = []
    for i in range(n_samples):
        t = i / sr
        # lekkie okienkowanie Hann, żeby zminimalizować kliknięcia
        w = 0.5 * (1 - math.cos(2 * math.pi * i / max(1, n_samples - 1)))
        sample = int(AMP * 32767 * math.sin(2 * math.pi * freq * t) * w)
        out.append(sample)
    return out

def _preamble_pattern() -> list[int]:
    return [1 if i % 2 == 0 else 0 for i in range(PREAMBLE_BITS)]

def save_audio_share_wav(path_wav: str, share: bytes, sample_rate: int = SR) -> None:
    payload = add_len_prefix(share)
    payload_bits = bytes_to_bits(payload)
    bits = _preamble_pattern() + payload_bits
    n_per_bit = int(round(BIT_DUR * sample_rate))
    frames = bytearray()
    for b in bits:
        freq = FREQ1 if b else FREQ0
        for s in _sine_wave(freq, n_per_bit, sample_rate):
            frames += struct.pack("<h", s)
    # 50 ms ciszy na koniec
    frames += b"\x00\x00" * int(0.05 * sample_rate)
    with wave.open(path_wav, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(frames)

def _goertzel_power(block, freq, sr):
    if isinstance(block, (bytes, bytearray)):
        N = len(block) // 2
        samples = struct.unpack("<" + "h"*N, block)
    else:
        samples = block
        N = len(samples)
    k = int(0.5 + (N * freq) / sr)
    w = (2.0 * math.pi / N) * k
    coeff = 2.0 * math.cos(w)
    s_prev = s_prev2 = 0.0
    for x in samples:
        s = x + coeff * s_prev - s_prev2
        s_prev2, s_prev = s_prev, s
    return s_prev2**2 + s_prev**2 - coeff * s_prev * s_prev2

def load_audio_share_wav(path_wav: str) -> bytes:
    with wave.open(path_wav, "rb") as wf:
        if wf.getsampwidth() != 2 or wf.getnchannels() != 1:
            raise ValueError("Oczekiwano WAV 16-bit mono.")
        sr = wf.getframerate()
        raw = wf.readframes(wf.getnframes())
    n_per_bit = int(round(BIT_DUR * sr))
    total_samples = len(raw) // 2
    n_windows = total_samples // n_per_bit
    bits = []
    for w_idx in range(n_windows):
        start = w_idx * n_per_bit * 2
        block = raw[start:start + n_per_bit * 2]
        if len(block) < n_per_bit * 2:
            break
        p0 = _goertzel_power(block, FREQ0, sr)
        p1 = _goertzel_power(block, FREQ1, sr)
        if max(p0, p1) < 1e6:
            continue
        bits.append(1 if p1 > p0 else 0)
    if len(bits) <= PREAMBLE_BITS:
        raise ValueError("Za krótki sygnał — brak danych po preambule.")
    bits = bits[PREAMBLE_BITS:]
    return strip_len_prefix(bits_to_bytes(bits))

# =========================================================
# OBRAZ PNG — WIDOCZNY (mozaika kafelków czarno-białych)
# =========================================================

# stałe „wizualne”
VISIBLE_COLS = 64     # ile kafelków w wierszu
VISIBLE_TILE = 12     # rozmiar kafelka (px)
VISIBLE_MARGIN = 20   # margines (px)
VISIBLE_BG = 230      # tło (jasny szary)
VISIBLE_WHITE = 255   # 0-bit -> biały
VISIBLE_BLACK = 0     # 1-bit -> czarny
VISIBLE_GRID = 200    # delikatna siatka (opcjonalnie)

def save_image_share_png(path_png: str, share: bytes) -> None:
    if Image is None or ImageDraw is None:
        raise RuntimeError("Brak Pillow. Zainstaluj: pip install pillow")

    payload = add_len_prefix(share)
    bits = bytes_to_bits(payload)

    cols = VISIBLE_COLS
    rows = math.ceil(len(bits) / cols) if bits else 1

    tile = VISIBLE_TILE
    margin = VISIBLE_MARGIN

    W = margin*2 + cols*tile
    H = margin*2 + rows*tile

    img = Image.new("L", (W, H), color=VISIBLE_BG)
    draw = ImageDraw.Draw(img)

    # opcjonalna siatka (subtelna)
    for c in range(cols + 1):
        x = margin + c*tile
        draw.line([(x, margin), (x, H - margin)], fill=VISIBLE_GRID)
    for r in range(rows + 1):
        y = margin + r*tile
        draw.line([(margin, y), (W - margin, y)], fill=VISIBLE_GRID)

    # rysowanie kafelków
    for i, bit in enumerate(bits):
        r = i // cols
        c = i % cols
        x0 = margin + c*tile + 1
        y0 = margin + r*tile + 1
        x1 = x0 + tile - 2
        y1 = y0 + tile - 2
        color = VISIBLE_BLACK if bit else VISIBLE_WHITE
        draw.rectangle([x0, y0, x1, y1], fill=color)

    img.save(path_png, format="PNG")

def load_image_share_png(path_png: str) -> bytes:
    if Image is None:
        raise RuntimeError("Brak Pillow. Zainstaluj: pip install pillow")

    img = Image.open(path_png).convert("L")
    cols = VISIBLE_COLS
    tile = VISIBLE_TILE
    margin = VISIBLE_MARGIN
    W, H = img.size

    # ile pełnych wierszy mieści obraz
    usable_w = W - 2*margin
    usable_h = H - 2*margin
    rows = usable_h // tile
    cols_detected = usable_w // tile
    if cols_detected < cols:
        cols = cols_detected  # dopasuj, gdyby obraz był mniejszy

    pixels = img.load()
    bits = []

    for r in range(rows):
        for c in range(cols):
            cx = margin + c*tile + tile//2
            cy = margin + r*tile + tile//2
            if 0 <= cx < W and 0 <= cy < H:
                val = pixels[cx, cy]
                bits.append(1 if val < 128 else 0)

    data = bits_to_bytes(bits)
    return strip_len_prefix(data)

# =========================================================
# CLI
# =========================================================

def read_message_bytes(args: argparse.Namespace) -> bytes:
    if args.message is not None:
        return args.message.encode("utf-8")
    elif args.infile is not None:
        with open(args.infile, "rb") as f:
            return f.read()
    else:
        raise ValueError("Podaj --message lub --infile.")

def do_encode(args: argparse.Namespace) -> None:
    msg = read_message_bytes(args)
    if len(msg) == 0:
        raise ValueError("Wiadomość jest pusta.")

    s_text, s_audio, s_img = split_secret_xor(msg)

    prefix = args.outprefix
    os.makedirs(os.path.dirname(prefix) or ".", exist_ok=True)
    p_txt = prefix + "_text.txt"
    p_wav = prefix + "_audio.wav"
    p_png = prefix + "_image.png"

    save_text_share(p_txt, s_text)
    save_audio_share_wav(p_wav, s_audio)     # słyszalny BFSK
    save_image_share_png(p_png, s_img)       # WIDOCZNY obraz

    print("Zapisano udziały:")
    print("  TXT :", p_txt)
    print("  WAV :", p_wav)
    print("  PNG :", p_png)
    print("\nUwaga: do rekonstrukcji potrzebne są WSZYSTKIE trzy pliki.")

def do_decode(args: argparse.Namespace) -> None:
    if not (args.text and args.audio and args.image):
        raise ValueError("Podaj ścieżki do wszystkich trzech plików: --text --audio --image")

    s1 = load_text_share(args.text)
    s2 = load_audio_share_wav(args.audio)
    s3 = load_image_share_png(args.image)

    min_len = min(len(s1), len(s2), len(s3))
    s1, s2, s3 = s1[:min_len], s2[:min_len], s3[:min_len]

    secret = join_secret_xor(s1, s2, s3)

    try:
        decoded = secret.decode("utf-8")
        print("Odzyskana wiadomość (UTF-8):")
        print(decoded)
    except UnicodeDecodeError:
        print("Odzyskane dane (nie-UTF8), długość:", len(secret), "bajtów")
    if args.outfile:
        with open(args.outfile, "wb") as f:
            f.write(secret)
        print("Zapisano do:", args.outfile)

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Podział i rekonstrukcja wiadomości 3-z-3 (TXT, słyszalny WAV BFSK, widoczny PNG-mozaika)."
    )
    sub = p.add_subparsers(dest="cmd", required=True)

    pe = sub.add_parser("encode", help="Podziel wiadomość i zapisz trzy pliki.")
    pe.add_argument("--message", type=str, help="Wiadomość wprost (UTF-8).")
    pe.add_argument("--infile", type=str, help="Plik z wiadomością (binarne lub tekst).")
    pe.add_argument("--outprefix", type=str, required=True,
                    help="Prefiks ścieżek wynikowych, np. 'shares/sekret'")
    pe.set_defaults(func=do_encode)

    pd = sub.add_parser("decode", help="Odczytaj trzy pliki i odtwórz wiadomość.")
    pd.add_argument("--text", type=str, required=True, help="Plik TXT z udziałem.")
    pd.add_argument("--audio", type=str, required=True, help="Plik WAV z udziałem (BFSK).")
    pd.add_argument("--image", type=str, required=True, help="Plik PNG z udziałem (widoczna mozaika).")
    pd.add_argument("--outfile", type=str, help="Opcjonalnie: zapisz odzyskane bajty do pliku.")
    pd.set_defaults(func=do_decode)

    return p

def main():
    parser = build_parser()
    args = parser.parse_args()
    try:
        args.func(args)
    except Exception as e:
        print("Błąd:", e, file=sys.stderr)
        sys.exit(1)

if __name__ == "__main__":
    main()
