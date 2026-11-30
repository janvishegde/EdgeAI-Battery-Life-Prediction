
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
MODULE3 = ROOT / "assignment_2_module2" / "team_06_module3"
sys.path.insert(0, str(MODULE3))

from team_audio import clip_list, get_clip
from m3_features import features
from quant import quantise, dequantise

TEAM = 6
FS = 8000
WIN = 480
HOP = 320
NFFT = 512
MELS = 40

RESULTS = ROOT / "assignment_2_module2" / "team_06_mission5" / "results"
RESULTS.mkdir(parents=True, exist_ok=True)


def main():
    clips = clip_list(TEAM)

    filtered_features = []
    nofilter_numpy_features = []
    quantised_samples = []
    clip_ids = []
    labels = []

    for index, (clip_id, label) in enumerate(clips, start=1):

        # Reference: 8 kHz audio with anti-aliasing filter ON
        filtered_audio = get_clip(
            team=TEAM,
            clip_id=clip_id,
            fs=FS,
            antialias=True
        )

        ref = features(
            filtered_audio,
            fs=FS,
            win=WIN,
            hop=HOP,
            nfft=NFFT,
            mels=MELS
        )

        # Comparison: 8 kHz audio with filter OFF,
        # then int16 quantisation, exactly as sent to the board
        raw_audio = get_clip(
            team=TEAM,
            clip_id=clip_id,
            fs=FS,
            antialias=False
        )

        q = quantise(raw_audio, "i16", S=1.0)
        reconstructed = dequantise(q, "i16", S=1.0)

        numpy_features = features(
            reconstructed,
            fs=FS,
            win=WIN,
            hop=HOP,
            nfft=NFFT,
            mels=MELS
        )

        filtered_features.append(ref)
        nofilter_numpy_features.append(numpy_features)
        quantised_samples.append(q)
        clip_ids.append(clip_id)
        labels.append(label)

        if index % 24 == 0:
            print(f"Processed {index}/{len(clips)} clips")

    np.savez_compressed(
        RESULTS / "laptop_reference_8k_filtered.npz",
        features=np.asarray(filtered_features, dtype=np.float32),
        clip_ids=np.asarray(clip_ids, dtype=np.int32),
        labels=np.asarray(labels)
    )

    np.savez_compressed(
        RESULTS / "int16_8k_nofilter_numpy.npz",
        features=np.asarray(nofilter_numpy_features, dtype=np.float32),
        samples=np.asarray(quantised_samples),
        clip_ids=np.asarray(clip_ids, dtype=np.int32),
        labels=np.asarray(labels),
        fs=FS,
        fmt="i16",
        scale=1.0
    )

    print("\n========== 8 kHz LAPTOP PREPARATION ==========")
    print("Clips:", len(clips))
    print("Filtered reference:", np.asarray(filtered_features).shape)
    print("Unfiltered NumPy:", np.asarray(nofilter_numpy_features).shape)
    print("Quantised samples:", np.asarray(quantised_samples).shape)
    print("Saved laptop_reference_8k_filtered.npz")
    print("Saved int16_8k_nofilter_numpy.npz")


if __name__ == "__main__":
    main()
