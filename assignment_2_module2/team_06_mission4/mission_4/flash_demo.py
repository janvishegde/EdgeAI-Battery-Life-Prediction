import argparse
import json
import sys
import time
import zlib
from pathlib import Path

import numpy as np

MODULE3 = Path(__file__).resolve().parents[2] / "team_06_module3"
sys.path.insert(0, str(MODULE3))

from board_link import Board
from team_audio import clip_list, get_clip

TEAM = 6
FS = 16000
WIN = 480
HOP = 320
NFFT = 512
MELS = 40
PACKET_SIZE = 320

OUT = Path(__file__).resolve().parents[1] / "results"
OUT.mkdir(parents=True, exist_ok=True)

MANIFEST = OUT / "flash_demo_manifest.json"
DUMP_FILE = OUT / "flash_demo_dump.bin"


def load_audio():
    clips = clip_list(TEAM)
    print(f"Loading {len(clips)} audio clips...")

    parts = []
    for i, (clip_id, label) in enumerate(clips, 1):
        audio = np.asarray(get_clip(TEAM, clip_id, fs=FS), dtype=np.float32)
        parts.append(audio)
        print(f"\rLoaded {i}/{len(clips)}: {label}", end="", flush=True)

    print()
    audio = np.concatenate(parts)
    audio = np.clip(audio, -1.0, 1.0)
    payload = (audio * 32767).astype("<i2").tobytes()
    return clips, payload


def record(port, speed):
    clips, payload = load_audio()

    expected_samples = len(payload) // 2
    expected_packets = (expected_samples + PACKET_SIZE - 1) // PACKET_SIZE
    expected_bytes = expected_samples * 2
    expected_crc = zlib.crc32(payload) & 0xFFFFFFFF

    print("\n========== RECORDING PREFLIGHT ==========")
    print("Clips:", len(clips))
    print("Sampling rate:", FS)
    print("Samples:", expected_samples)
    print("Packets:", expected_packets)
    print("Bytes:", expected_bytes)
    print("Audio duration:", expected_samples / FS, "seconds")
    print("Speed:", speed)
    print(f"Expected CRC: {expected_crc:08x}")

    board = Board(port)

    try:
        if not board.ping():
            raise RuntimeError("ESP32 did not respond to PING")

        info = board.info()
        print("\nBoard info:", info)

        free_fs = info["fs_total"] - info["fs_used"]
        print("Filesystem free before recording:", free_fs)
        print("PSRAM free:", info["psram_free"])

        if free_fs < expected_bytes:
            raise RuntimeError("Insufficient filesystem space. SAVE cancelled.")

        if info["psram_free"] < expected_bytes:
            raise RuntimeError("Insufficient PSRAM. Streaming cancelled.")

        print("\nStarting continuous stream...")
        print("Do not unplug the board or close this terminal.")

        result = board.stream(
            payload=payload,
            fs=FS,
            fmt="i16",
            win=WIN,
            hop=HOP,
            nfft=NFFT,
            mels=MELS,
            mfcc=0,
            feat=True,
            store="psram",
            max_bytes=expected_bytes,
            speed=speed,
            samples_per_packet=PACKET_SIZE,
        )

        summary = result["board"] or {}

        print("\n========== STREAM SUMMARY ==========")
        print(json.dumps(summary, indent=2))
        print("Python packets sent:", result["packets_sent"])
        print("Python feature frames received:", len(result["features"]))
        print("Python output CRC errors:", result["bad_crc_back"])
        print("Python send time:", result["send_seconds"])
        print("Audio duration:", result["audio_seconds"])

        checks = {
            "packets": result["packets_sent"] == expected_packets,
            "samples": int(summary.get("samples", -1)) == expected_samples,
            "timeline_samples": int(summary.get("timeline_samples", -1)) == expected_samples,
            "sequence_gaps": int(summary.get("seq_gaps", -1)) == 0,
            "input_crc": int(summary.get("bad_crc", -1)) == 0,
            "output_crc": result["bad_crc_back"] == 0,
            "stored_bytes": int(summary.get("stored", -1)) == expected_bytes,
            "storage_location": summary.get("where") == "psram",
            "store_full": int(summary.get("store_full", -1)) == 0,
        }

        print("\n========== PRE-SAVE CHECKS ==========")
        for name, passed in checks.items():
            print(f"{name}: {'PASS' if passed else 'FAIL'}")

        if not all(checks.values()):
            raise RuntimeError(
                "Stream validation failed. SAVE was NOT executed."
            )

        print("\nAll checks passed. Saving to flash now...")
        save_result = board.save()
        print("SAVE result:", save_result)

        flash_crc = board.crc("flash")
        print("Flash CRC:", flash_crc)

        board_n = int(flash_crc.get("n", -1))
        board_crc = int(flash_crc.get("crc", -1))

        if board_n != expected_bytes or board_crc != expected_crc:
            raise RuntimeError("Flash CRC/size does not match the source payload.")

        manifest = {
            "team": TEAM,
            "clips": len(clips),
            "sampling_rate": FS,
            "format": "i16",
            "window": WIN,
            "hop": HOP,
            "nfft": NFFT,
            "mels": MELS,
            "samples": expected_samples,
            "bytes": expected_bytes,
            "packets_expected": expected_packets,
            "speed": speed,
            "audio_seconds": expected_samples / FS,
            "send_seconds": result["send_seconds"],
            "feature_frames_received": len(result["features"]),
            "board_summary": summary,
            "expected_crc32": f"{expected_crc:08x}",
            "flash_crc32": f"{board_crc:08x}",
            "save_result": save_result,
        }

        MANIFEST.write_text(json.dumps(manifest, indent=2))
        print("\nRECORDING AND SAVE VERIFIED.")
        print("Manifest:", MANIFEST)
        print("Next: physically unplug and reconnect the ESP32.")
    finally:
        board.close()


def verify(port):
    if not MANIFEST.exists():
        raise RuntimeError("Recording manifest not found. Run record first.")

    manifest = json.loads(MANIFEST.read_text())
    expected_bytes = manifest["bytes"]
    expected_crc = int(manifest["expected_crc32"], 16)

    board = Board(port)

    try:
        if not board.ping():
            raise RuntimeError("ESP32 did not respond after reconnection.")

        print("Board reconnected successfully.")
        print("Board info:", board.info())

        flash_crc = board.crc("flash")
        print("Flash CRC:", flash_crc)

        board_n = int(flash_crc.get("n", -1))
        board_crc = int(flash_crc.get("crc", -1))

        if board_n != expected_bytes:
            raise RuntimeError("Flash recording size mismatch.")

        if board_crc != expected_crc:
            raise RuntimeError("Flash CRC mismatch.")

        print("\nFlash CRC matches the original streamed data.")

        print("Dumping flash recording to Mac...")
        data = board.dump("flash")

        if len(data) != expected_bytes:
            raise RuntimeError("Dumped byte count mismatch.")

        local_crc = zlib.crc32(data) & 0xFFFFFFFF

        if local_crc != expected_crc:
            raise RuntimeError("Downloaded recording CRC mismatch.")

        DUMP_FILE.write_bytes(data)

        print("\n========== FINAL VERIFICATION ==========")
        print("Expected bytes:", expected_bytes)
        print("Dumped bytes:", len(data))
        print(f"Expected CRC: {expected_crc:08x}")
        print(f"Board CRC:    {board_crc:08x}")
        print(f"Mac CRC:      {local_crc:08x}")
        print("CRC MATCH: PASS")
        print("Saved dump:", DUMP_FILE)
    finally:
        board.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["record", "verify"])
    parser.add_argument("--port", required=True)
    parser.add_argument("--speed", type=float, default=1.0)
    args = parser.parse_args()

    if args.mode == "record":
        record(args.port, args.speed)
    else:
        verify(args.port)
