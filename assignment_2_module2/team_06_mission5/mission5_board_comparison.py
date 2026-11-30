
from pathlib import Path
import csv
import numpy as np
import matplotlib.pyplot as plt


# ============================================================
# PATHS AND CONFIGURATION
# ============================================================

ROOT = Path(__file__).resolve().parents[2]

MISSION5 = ROOT / "assignment_2_module2" / "team_06_mission5"
RESULTS = MISSION5 / "results"
PLOTS = MISSION5 / "plots"

RESULTS.mkdir(parents=True, exist_ok=True)
PLOTS.mkdir(parents=True, exist_ok=True)

CLASSES = ["on", "off", "stop", "go", "_unknown", "_silence"]

N_CLIPS = 144
N_CLASSES = 6
BANDS = 40
HOP = 320

CONFIGS = [
    (
        "int16_s1",
        "board_int16_s1_all.npz",
        "laptop_reference_16k.npz",
        "int16_s1.npz",
        49,
    ),
    (
        "int8_s1",
        "board_int8_s1_all.npz",
        "laptop_reference_16k.npz",
        "int8_s1.npz",
        49,
    ),
    (
        "int8_s05",
        "board_int8_s05_all.npz",
        "laptop_reference_16k.npz",
        "int8_s05.npz",
        49,
    ),
    (
        "int16_8k_nofilter",
        "board_int16_8k_nofilter_all.npz",
        "laptop_reference_8k_filtered.npz",
        "int16_8k_nofilter_numpy.npz",
        24,
    ),
]


# ============================================================
# DATA LOADING
# ============================================================

def load_data(filename):
    path = RESULTS / filename

    if not path.exists():
        raise FileNotFoundError(f"Missing file: {path}")

    return np.load(path, allow_pickle=True)


# ============================================================
# NORMALISE REFERENCE DATA FORMAT
# ============================================================

def prepare_reference(reference, frames):

    features = reference["features"]

    # 16 kHz reference:
    # features are (7056, 40)
    # clip_id and labels are also stored per frame.
    #
    # 8 kHz reference:
    # features are already (144, 24, 40)
    # clip_ids and labels are stored per clip.

    if features.ndim == 2:

        reference_features = features.reshape(
            N_CLIPS, frames, BANDS
        )

        ids_grid = reference["clip_id"].reshape(
            N_CLIPS, frames
        )

        labels_grid = reference["labels"].reshape(
            N_CLIPS, frames
        )

        if not np.all(ids_grid == ids_grid[:, :1]):
            raise ValueError(
                "Reference contains inconsistent clip IDs across frames."
            )

        if not np.all(labels_grid == labels_grid[:, :1]):
            raise ValueError(
                "Reference contains inconsistent labels across frames."
            )

        reference_ids = ids_grid[:, 0]
        reference_labels = labels_grid[:, 0]

    else:

        reference_features = features

        reference_ids = reference["clip_ids"]
        reference_labels = reference["labels"]

    return (
        reference_features.astype(np.float64),
        reference_ids,
        reference_labels,
    )


# ============================================================
# ALIGNMENT VALIDATION
# ============================================================

def check_alignment(
    board,
    reference_ids,
    reference_labels,
    numpy_data,
    frames,
    setting,
):

    board_ids = board["clip_ids"]
    board_labels = board["labels"]

    if not np.array_equal(board_ids, reference_ids):
        raise ValueError(
            f"{setting}: board and reference clip IDs differ."
        )

    if not np.array_equal(board_ids, numpy_data["clip_ids"]):
        raise ValueError(
            f"{setting}: board and NumPy clip IDs differ."
        )

    if not np.array_equal(board_labels, reference_labels):
        raise ValueError(
            f"{setting}: board and reference labels differ."
        )

    if not np.array_equal(board_labels, numpy_data["labels"]):
        raise ValueError(
            f"{setting}: board and NumPy labels differ."
        )

    expected_shape = (N_CLIPS, frames, BANDS)

    if board["features"].shape != expected_shape:
        raise ValueError(
            f"{setting}: incorrect board feature shape "
            f"{board['features'].shape}; expected {expected_shape}"
        )

    if numpy_data["features"].shape != expected_shape:
        raise ValueError(
            f"{setting}: incorrect NumPy feature shape "
            f"{numpy_data['features'].shape}; expected {expected_shape}"
        )

    # Check that board frame positions are aligned.
    expected_starts = np.arange(frames) * HOP

    actual_starts = np.stack([
        np.asarray(row, dtype=np.int64)
        for row in board["first_samples"]
    ])

    expected_all = np.tile(
        expected_starts,
        (N_CLIPS, 1)
    )

    if not np.array_equal(actual_starts, expected_all):
        raise ValueError(
            f"{setting}: board frame starting positions are not aligned."
        )

    return board_labels


# ============================================================
# STATISTICS
# ============================================================


def calculate_class_band_means(abs_diff, labels):

    matrix = np.zeros((N_CLASSES, BANDS))

    for class_index, class_name in enumerate(CLASSES):

        mask = labels == class_name

        if np.any(mask):
            matrix[class_index] = abs_diff[mask].mean(axis=(0, 1))

    return matrix




def add_statistics(
    abs_diff,
    labels,
    setting,
    comparison,
    band_rows,
    class_rows,
    detailed_rows,
):

    # Per-band statistics across all clips and frames.
    for band in range(BANDS):

        values = abs_diff[:, :, band].ravel()

        band_rows.append({
            "setting": setting,
            "comparison": comparison,
            "band": band,
            "mean_abs_difference_db": float(np.mean(values)),
            "worst_abs_difference_db": float(np.max(values)),
        })

    # Per-class and per-class-band statistics.
    for class_name in CLASSES:

        # Labels are strings: on, off, stop, go, etc.
        mask = labels == class_name

        if not np.any(mask):
            raise ValueError(
                f"No clips found for class: {class_name}"
            )

        class_diff = abs_diff[mask]

        class_rows.append({
            "setting": setting,
            "comparison": comparison,
            "class": class_name,
            "mean_abs_difference_db": float(np.mean(class_diff)),
            "worst_abs_difference_db": float(np.max(class_diff)),
        })

        # Statistics for each mel band within each class.
        for band in range(BANDS):

            values = class_diff[:, :, band].ravel()

            detailed_rows.append({
                "setting": setting,
                "comparison": comparison,
                "class": class_name,
                "band": band,
                "mean_abs_difference_db": float(np.mean(values)),
                "worst_abs_difference_db": float(np.max(values)),
            })


# ============================================================
# HEATMAP GENERATION
# ============================================================

def save_heatmap(matrix, setting, comparison):

    fig, ax = plt.subplots(figsize=(15, 5))

    image = ax.imshow(
        matrix,
        aspect="auto",
        interpolation="nearest",
    )

    ax.set_title(
        f"{setting}: Board vs {comparison}"
    )

    ax.set_xlabel("Mel frequency band")
    ax.set_ylabel("Class")

    ax.set_xticks(range(BANDS))
    ax.set_yticks(range(N_CLASSES))
    ax.set_yticklabels(CLASSES)

    colorbar = fig.colorbar(image, ax=ax)
    colorbar.set_label("Mean absolute difference (dB)")

    fig.tight_layout()

    filename = (
        f"{setting}_{comparison.lower().replace(' ', '_')}_heatmap.png"
    )

    output_path = PLOTS / filename

    fig.savefig(output_path, dpi=160)
    plt.close(fig)

    print(f"Saved heatmap: {filename}")


# ============================================================
# CSV SAVING
# ============================================================

def save_csv(filename, rows):

    if not rows:
        return

    path = RESULTS / filename

    with open(path, "w", newline="", encoding="utf-8") as file:

        writer = csv.DictWriter(
            file,
            fieldnames=list(rows[0].keys()),
        )

        writer.writeheader()
        writer.writerows(rows)

    print(f"Saved: {filename}")


# ============================================================
# MAIN COMPARISON
# ============================================================

def main():

    summary_rows = []
    band_rows = []
    class_rows = []
    detailed_rows = []

    print("\n============================================")
    print("MISSION 5: BOARD FEATURE COMPARISON")
    print("============================================")

    for (
        setting,
        board_file,
        reference_file,
        numpy_file,
        frames,
    ) in CONFIGS:

        print(f"\n========== {setting} ==========")

        board = load_data(board_file)
        reference = load_data(reference_file)
        numpy_data = load_data(numpy_file)

        # Convert reference into consistent format.
        (
            reference_features,
            reference_ids,
            reference_labels,
        ) = prepare_reference(reference, frames)

        # Verify clip IDs, labels, dimensions and frame positions.
        labels = check_alignment(
            board,
            reference_ids,
            reference_labels,
            numpy_data,
            frames,
            setting,
        )

        board_features = board["features"].astype(np.float64)

        numpy_features = numpy_data["features"].astype(np.float64)

        if reference_features.shape != board_features.shape:
            raise ValueError(
                f"{setting}: reference and board feature shapes differ."
            )

        # Two comparisons:
        # 1. Board against original laptop reference.
        # 2. Board against NumPy features from identical quantised samples.
        comparisons = [
            ("Laptop reference", reference_features),
            ("Quantised NumPy", numpy_features),
        ]

        for comparison, laptop_features in comparisons:

            abs_diff = np.abs(
                board_features - laptop_features
            )

            mean_error = float(np.mean(abs_diff))
            worst_error = float(np.max(abs_diff))

            summary_rows.append({
                "setting": setting,
                "comparison": comparison,
                "mean_abs_difference_db": mean_error,
                "worst_abs_difference_db": worst_error,
            })

            print(f"\nComparison: Board vs {comparison}")
            print(f"Mean absolute difference:  {mean_error:.6f} dB")
            print(f"Worst absolute difference: {worst_error:.6f} dB")

            # Per-band, per-class and detailed statistics.
            add_statistics(
                abs_diff,
                labels,
                setting,
                comparison,
                band_rows,
                class_rows,
                detailed_rows,
            )

            # Heatmap: six classes x forty mel bands.
            heatmap = calculate_class_band_means(
                abs_diff,
                labels,
            )

            save_heatmap(
                heatmap,
                setting,
                comparison,
            )

        print(f"\nAlignment checks passed for {setting}.")
        print(f"Clips: {N_CLIPS}; frames per clip: {frames}")

    # Save all reports.
    save_csv(
        "board_comparison_summary.csv",
        summary_rows,
    )

    save_csv(
        "board_per_band_differences.csv",
        band_rows,
    )

    save_csv(
        "board_per_class_differences.csv",
        class_rows,
    )

    save_csv(
        "board_per_class_band_differences.csv",
        detailed_rows,
    )

    print("\n============================================")
    print("MISSION 5 BOARD COMPARISON FINISHED")
    print("============================================")

    print("Settings compared:", len(CONFIGS))
    print("Comparisons per setting: 2")
    print("Heatmaps generated:", len(CONFIGS) * 2)

    print("\nSummary:")

    for row in summary_rows:

        print(
            f"{row['setting']:22s} | "
            f"{row['comparison']:18s} | "
            f"Mean: {row['mean_abs_difference_db']:.6f} dB | "
            f"Worst: {row['worst_abs_difference_db']:.6f} dB"
        )

    print("\nResults folder:")
    print(RESULTS)

    print("\nPlots folder:")
    print(PLOTS)


if __name__ == "__main__":
    main()


