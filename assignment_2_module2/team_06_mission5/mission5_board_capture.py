
import argparse
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
MODULE3 = ROOT / "assignment_2_module2" / "team_06_module3"
sys.path.insert(0, str(MODULE3))

from board_link import Board
from team_audio import clip_list, get_clip
from quant import quantise

FS = 16000
WIN = 480
HOP = 320
NFFT = 512
MELS = 40
PACKET = 320

SETTINGS = {
    "int16_s1": ("i16", 1.0, 16000, True),
    "int8_s1": ("i8", 1.0, 16000, True),
    "int8_s05": ("i8", 0.5, 16000, True),
    "int16_8k_nofilter": ("i16", 1.0, 8000, False),
}

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", required=True)
    parser.add_argument(
        "--setting",
        choices=SETTINGS.keys(),
        default="int16_s1"
    )
    parser.add_argument("--limit", type=int, default=1)
    parser.add_argument("--speed", type=float, default=1.0)
    args = parser.parse_args()

    fmt, scale, fs, antialias = SETTINGS[args.setting]
    clips = clip_list(6)[:args.limit]

    all_features = []
    all_ids = []
    all_labels = []
    all_first_samples = []
    passed = 0

    board = Board(args.port)

    try:
        print("Board ping:", board.ping())
        print("Board info:", board.info())
        print(f"\nSetting: {args.setting}")
        print(f"Format: {fmt}, scale: {scale}")
        print(f"Clips to collect: {len(clips)}\n")

        for index, (clip_id, label) in enumerate(clips, start=1):
            # Mission 5 laptop reference uses the filtered 16 kHz clips.
            audio = get_clip(
            team=6,
            clip_id=clip_id,
            fs=fs,
            antialias=antialias
            )

            # Quantise exactly once; these are the samples sent to the board.
            q = quantise(audio, fmt, S=scale)
            payload = q.tobytes()

            result = board.stream(
                payload=payload,
                fs=fs,
                fmt=fmt,
                scale=scale,
                win=WIN,
                hop=HOP,
                nfft=NFFT,
                mels=MELS,
                mfcc=0,
                feat=True,
                store="none",
                speed=args.speed,
                samples_per_packet=PACKET,
            )

            features = result["features"]
            first = result["first_sample"]
            summary = result["board"] or {}

            expected_frames = 1 + (len(audio) - WIN) // HOP
            ok = (
                len(features) == expected_frames
                and result["lost_features"] == 0
                and result["bad_crc_back"] == 0
                and int(summary.get("seq_gaps", -1)) == 0
                and int(summary.get("bad_crc", -1)) == 0
                and int(summary.get("samples", -1)) == len(audio)
            )

            print(
                f"[{index}/{len(clips)}] "
                f"clip={clip_id} label={label} "
                f"frames={len(features)}/{expected_frames} "
                f"lost={result['lost_features']} "
                f"gaps={summary.get('seq_gaps')} "
                f"CRC={summary.get('bad_crc')} "
                f"=> {'PASS' if ok else 'CHECK'}"
            )

            if ok:
                passed += 1

            all_features.append(features)
            all_ids.append(clip_id)
            all_labels.append(label)
            all_first_samples.append(first)

    finally:
        board.close()

    output_dir = ROOT / "assignment_2_module2" / "team_06_mission5" / "results"
    output_dir.mkdir(parents=True, exist_ok=True)

    suffix = "test" if args.limit < 144 else "all"
    output_file = output_dir / f"board_{args.setting}_{suffix}.npz"

    np.savez_compressed(
        output_file,
        features=np.asarray(all_features, dtype=np.float32),
        clip_ids=np.asarray(all_ids, dtype=np.int32),
        labels=np.asarray(all_labels),
        first_samples=np.asarray(all_first_samples, dtype=object),
        setting=args.setting,
        fmt=fmt,
        scale=scale,
        fs=fs,
    )

    print("\n========== COLLECTION SUMMARY ==========")
    print(f"Clips attempted: {len(clips)}")
    print(f"Clips passed: {passed}")
    print(f"Saved: {output_file}")
    print("Feature array shape:", np.asarray(all_features).shape)


if __name__ == "__main__":
    main()
