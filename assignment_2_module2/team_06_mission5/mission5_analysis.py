
import os
import sys
import numpy as np

# Locate the existing Module 3 files.
MODULE3 = os.path.abspath("../team_06_module3")
sys.path.insert(0, MODULE3)

from team_audio import CLASSES, clip_list, get_clip
from m3_features import features

TEAM = 6
FS = 16000
WIN = 480
HOP = 320
NFFT = 512
MELS = 40

RESULTS = "results"
os.makedirs(RESULTS, exist_ok=True)


def generate_laptop_reference():
    """Generate filtered float32 audio and laptop log-mel features."""

    all_features = []
    all_labels = []
    all_clip_ids = []

    print("Generating filtered laptop reference...")

    for clip_id, label in clip_list(TEAM):
        # Original float32 audio with anti-alias filtering enabled.
        audio = get_clip(
            TEAM,
            clip_id,
            fs=FS,
            antialias=True
        )

        # Extract 40-band log-mel features.
        feat = features(
            audio,
            fs=FS,
            win=WIN,
            hop=HOP,
            nfft=NFFT,
            mels=MELS
        )

        all_features.append(feat)
        all_labels.extend([label] * len(feat))
        all_clip_ids.extend([clip_id] * len(feat))

    X = np.concatenate(all_features, axis=0)
    labels = np.array(all_labels)
    clip_ids = np.array(all_clip_ids)

    output_path = os.path.join(
        RESULTS,
        "laptop_reference_16k.npz"
    )

    np.savez_compressed(
        output_path,
        features=X,
        labels=labels,
        clip_id=clip_ids
    )

    print("\nLaptop reference generated successfully.")
    print("Number of clips:", len(clip_list(TEAM)))
    print("Feature matrix shape:", X.shape)
    print("Labels shape:", labels.shape)
    print("Clip IDs shape:", clip_ids.shape)
    print("Classes:", CLASSES)
    print("Saved to:", output_path)


from quant import quantise, dequantise


def run_quantisation_experiments():
    """Measure how integer quantisation changes laptop features."""

    configurations = [
        ("int16_s1", "i16", 1.0),
        ("int8_s1", "i8", 1.0),
        ("int8_s05", "i8", 0.5),
    ]

    print("\nRunning quantisation experiments...")

    for name, fmt, scale in configurations:
        quantised_clips = []
        dequantised_features = []
        clipping_count = 0
        total_samples = 0

        for clip_id, label in clip_list(TEAM):
            audio = get_clip(
                TEAM, clip_id,
                fs=FS,
                antialias=True
            )

            # Quantise the original audio.
            q = quantise(audio, fmt, S=scale)

            # Reconstruct the signal that the board receives.
            reconstructed = dequantise(q, fmt, S=scale)

            # Count samples that reach the integer limits.
            qmax = 32767 if fmt == "i16" else 127
            qmin = -32768 if fmt == "i16" else -128

            clipping_count += np.count_nonzero(
                (q == qmax) | (q == qmin)
            )
            total_samples += len(q)

            # Extract features from the reconstructed samples.
            feat = features(
                reconstructed,
                fs=FS,
                win=WIN,
                hop=HOP,
                nfft=NFFT,
                mels=MELS
            )

            quantised_clips.append(q)
            dequantised_features.append(feat)

        samples = np.stack(quantised_clips)
        board_input_features = np.stack(dequantised_features)

        clip_percentage = 100 * clipping_count / total_samples

        output_path = os.path.join(
            RESULTS,
            f"{name}.npz"
        )

        np.savez_compressed(
            output_path,
            samples=samples,
            features=board_input_features,
            clip_ids=np.array([cid for cid, _ in clip_list(TEAM)]),
            labels=np.array([label for _, label in clip_list(TEAM)]),
            scale=scale,
            fmt=fmt
        )

        print(f"\n{name}")
        print("  Quantised sample shape:", samples.shape)
        print("  Feature shape:", board_input_features.shape)
        print(f"  Samples at integer limits: {clip_percentage:.4f}%")
        print("  Saved:", output_path)

import csv
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt


def analyse_quantisation_differences():
    """Compare quantised-input laptop features with original float32 features."""

    reference = np.load(
        os.path.join(RESULTS, "laptop_reference_16k.npz")
    )

    # Original features: 144 clips x 49 frames x 40 bands.
    original = reference["features"].reshape(144, 49, MELS)

    configurations = [
        "int16_s1",
        "int8_s1",
        "int8_s05"
    ]

    band_rows = []
    class_rows = []

    print("\nAnalysing feature differences...")

    for name in configurations:
        data = np.load(
            os.path.join(RESULTS, f"{name}.npz")
        )

        quant_features = data["features"]

        # Absolute difference in dB, frame by frame.
        difference = np.abs(original - quant_features)

        # One heatmap: six classes x forty mel bands.
        heatmap = np.zeros((len(CLASSES), MELS))

        for class_index, label in enumerate(CLASSES):
            clip_indices = np.array([
                cid // 24 == class_index
                for cid in range(144)
            ])

            class_diff = difference[clip_indices]

            # Per-class overall statistics.
            class_rows.append({
                "configuration": name,
                "class": label,
                "mean_abs_difference_db": float(np.mean(class_diff)),
                "worst_abs_difference_db": float(np.max(class_diff))
            })

            # Per-class, per-band statistics.
            for band in range(MELS):
                values = class_diff[:, :, band]

                mean_diff = float(np.mean(values))
                worst_diff = float(np.max(values))

                heatmap[class_index, band] = mean_diff

                band_rows.append({
                    "configuration": name,
                    "class": label,
                    "mel_band": band,
                    "mean_abs_difference_db": mean_diff,
                    "worst_abs_difference_db": worst_diff
                })

        # Save heatmap.
        plt.figure(figsize=(14, 5))
        plt.imshow(
            heatmap,
            aspect="auto",
            interpolation="nearest"
        )
        plt.colorbar(label="Mean absolute difference (dB)")
        plt.yticks(range(len(CLASSES)), CLASSES)
        plt.xlabel("Mel band")
        plt.ylabel("Audio class")
        plt.title(f"Feature difference: {name}")
        plt.tight_layout()

        plot_path = os.path.join(
            "../team_06_mission5/plots",
            f"{name}_heatmap.png"
        )

        plt.savefig(plot_path, dpi=150)
        plt.close()

        print(f"\n{name}")
        print(
            "  Overall mean absolute difference:",
            f"{np.mean(difference):.6f} dB"
        )
        print(
            "  Overall worst absolute difference:",
            f"{np.max(difference):.6f} dB"
        )
        print("  Heatmap saved:", plot_path)

    # Save detailed per-band results.
    with open(
        os.path.join(RESULTS, "per_band_differences.csv"),
        "w",
        newline=""
    ) as f:
        writer = csv.DictWriter(f, fieldnames=band_rows[0].keys())
        writer.writeheader()
        writer.writerows(band_rows)

    # Save per-class summary.
    with open(
        os.path.join(RESULTS, "per_class_differences.csv"),
        "w",
        newline=""
    ) as f:
        writer = csv.DictWriter(f, fieldnames=class_rows[0].keys())
        writer.writeheader()
        writer.writerows(class_rows)

    print("\nSaved:")
    print("  results/per_band_differences.csv")
    print("  results/per_class_differences.csv")

def make_clip_vectors(feature_array):
    """Convert (clips, frames, bands) into (clips, 80) vectors."""
    means = np.mean(feature_array, axis=1)
    stds = np.std(feature_array, axis=1)
    return np.concatenate([means, stds], axis=1)


def create_train_test_split():
    """Create one reproducible, balanced split for all experiments."""
    rng = np.random.default_rng(2026)

    train_ids = []
    test_ids = []

    for label in CLASSES:
        ids = np.array([
            cid for cid, clip_label in clip_list(TEAM)
            if clip_label == label
        ])

        rng.shuffle(ids)
        train_ids.extend(ids[:16])
        test_ids.extend(ids[16:])

    return np.array(train_ids), np.array(test_ids)


def train_centroid_classifier(vectors, labels, train_ids):
    """Standardise using training data and calculate class centroids."""

    train_x = vectors[train_ids]
    train_y = labels[train_ids]

    mean = np.mean(train_x, axis=0)
    spread = np.std(train_x, axis=0)

    # Prevent division by zero for constant dimensions.
    spread[spread < 1e-10] = 1.0

    train_scaled = (train_x - mean) / spread

    centroids = []

    for label in CLASSES:
        class_vectors = train_scaled[train_y == label]
        centroids.append(np.mean(class_vectors, axis=0))

    return mean, spread, np.stack(centroids)


def predict_centroids(vectors, mean, spread, centroids):
    """Predict the nearest class centroid using Euclidean distance."""

    scaled = (vectors - mean) / spread

    distances = np.linalg.norm(
        scaled[:, None, :] - centroids[None, :, :],
        axis=2
    )

    predictions = np.array(CLASSES)[np.argmin(distances, axis=1)]
    return predictions


def run_laptop_classifiers():
    """Train and test nearest-centroid classifiers for each setting."""

    train_ids, test_ids = create_train_test_split()

    # Save the split so that board evaluation uses exactly the same clips.
    np.savez(
        os.path.join(RESULTS, "classifier_split.npz"),
        train_ids=train_ids,
        test_ids=test_ids
    )

    labels = np.array([
        label for _, label in clip_list(TEAM)
    ])

    configurations = {
        "float32_reference": np.load(
            os.path.join(RESULTS, "laptop_reference_16k.npz")
        )["features"].reshape(144, 49, 40),

        "int16_s1": np.load(
            os.path.join(RESULTS, "int16_s1.npz")
        )["features"],

        "int8_s1": np.load(
            os.path.join(RESULTS, "int8_s1.npz")
        )["features"],

        "int8_s05": np.load(
            os.path.join(RESULTS, "int8_s05.npz")
        )["features"]
    }

    rows = []

    print("\nNearest-centroid laptop classification")
    print("Training clips:", len(train_ids))
    print("Testing clips:", len(test_ids))

    for name, feature_array in configurations.items():

        vectors = make_clip_vectors(feature_array)

        mean, spread, centroids = train_centroid_classifier(
            vectors, labels, train_ids
        )

        predictions = predict_centroids(
            vectors[test_ids], mean, spread, centroids
        )

        actual = labels[test_ids]
        accuracy = np.mean(predictions == actual) * 100

        # Save everything needed to test ESP32 features later.
        np.savez_compressed(
            os.path.join(RESULTS, f"classifier_{name}.npz"),
            mean=mean,
            spread=spread,
            centroids=centroids,
            train_ids=train_ids,
            test_ids=test_ids,
            classes=np.array(CLASSES)
        )

        # Confusion matrix.
        confusion = np.zeros(
            (len(CLASSES), len(CLASSES)),
            dtype=int
        )

        for true_label, predicted_label in zip(actual, predictions):
            i = CLASSES.index(true_label)
            j = CLASSES.index(predicted_label)
            confusion[i, j] += 1

        np.savetxt(
            os.path.join(RESULTS, f"confusion_{name}.csv"),
            confusion,
            delimiter=",",
            fmt="%d"
        )

        rows.append({
            "configuration": name,
            "correct": int(np.sum(predictions == actual)),
            "total": len(actual),
            "accuracy_percent": accuracy
        })

        print(f"\n{name}")
        print(f"  Correct: {np.sum(predictions == actual)}/{len(actual)}")
        print(f"  Accuracy: {accuracy:.2f}%")

    with open(
        os.path.join(RESULTS, "classifier_accuracy.csv"),
        "w",
        newline=""
    ) as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)

    print("\nSaved classifier results and confusion matrices.")


if __name__ == "__main__":
    generate_laptop_reference()
    run_quantisation_experiments()
    analyse_quantisation_differences()
    run_laptop_classifiers()