
from pathlib import Path
import csv
import numpy as np


ROOT = Path(__file__).resolve().parents[2]
RESULTS = Path(__file__).resolve().parent / "results"

CLASSES = ["on", "off", "stop", "go", "_unknown", "_silence"]

SETTINGS = {
    "int16_s1": {
        "board": "board_int16_s1_all.npz",
        "laptop": "int16_s1.npz",
        "classifier": "classifier_int16_s1.npz",
    },
    "int8_s1": {
        "board": "board_int8_s1_all.npz",
        "laptop": "int8_s1.npz",
        "classifier": "classifier_int8_s1.npz",
    },
    "int8_s05": {
        "board": "board_int8_s05_all.npz",
        "laptop": "int8_s05.npz",
        "classifier": "classifier_int8_s05.npz",
    },
    "int16_8k_nofilter": {
        "board": "board_int16_8k_nofilter_all.npz",
        "laptop": "laptop_reference_8k_filtered.npz",
        "classifier": None,
    },
}


def make_clip_vectors(features):
    """
    Convert each clip's frame features into 80 values:
    40 per-band means + 40 per-band standard deviations.
    """
    means = np.mean(features, axis=1)
    stds = np.std(features, axis=1)

    return np.concatenate([means, stds], axis=1)


def load_npz(filename):
    path = RESULTS / filename

    if not path.exists():
        raise FileNotFoundError(f"Missing file: {path}")

    return np.load(path, allow_pickle=True)


def get_rows_for_ids(all_ids, wanted_ids):
    """Find the array row corresponding to each clip ID."""
    id_to_row = {
        int(clip_id): row
        for row, clip_id in enumerate(all_ids)
    }

    missing = [
        int(clip_id)
        for clip_id in wanted_ids
        if int(clip_id) not in id_to_row
    ]

    if missing:
        raise ValueError(f"Missing clip IDs: {missing}")

    return np.array(
        [id_to_row[int(clip_id)] for clip_id in wanted_ids],
        dtype=int,
    )


def train_centroid_classifier(vectors, labels, train_ids, all_ids):
    """Train standardisation and class centroids using laptop training clips."""

    train_rows = get_rows_for_ids(all_ids, train_ids)

    train_vectors = vectors[train_rows]
    train_labels = labels[train_rows]

    mean = np.mean(train_vectors, axis=0)
    spread = np.std(train_vectors, axis=0)

    spread[spread < 1e-12] = 1.0

    standardised = (train_vectors - mean) / spread

    centroids = []

    for class_name in CLASSES:
        class_vectors = standardised[train_labels == class_name]

        if len(class_vectors) == 0:
            raise ValueError(
                f"No training examples for class {class_name}"
            )

        centroids.append(np.mean(class_vectors, axis=0))

    return mean, spread, np.array(centroids)


def predict(vectors, mean, spread, centroids):
    standardised = (vectors - mean) / spread

    # Euclidean distance from each clip to each class centroid.
    distances = np.sqrt(
        np.sum(
            (standardised[:, None, :] - centroids[None, :, :]) ** 2,
            axis=2,
        )
    )

    predicted_indices = np.argmin(distances, axis=1)

    return np.array(CLASSES)[predicted_indices]


def accuracy_and_confusion(true_labels, predicted_labels):
    correct = int(np.sum(true_labels == predicted_labels))
    total = len(true_labels)
    accuracy = 100.0 * correct / total

    confusion = np.zeros(
        (len(CLASSES), len(CLASSES)),
        dtype=int,
    )

    for true_label, predicted_label in zip(
        true_labels, predicted_labels
    ):
        true_index = CLASSES.index(str(true_label))
        predicted_index = CLASSES.index(str(predicted_label))

        confusion[true_index, predicted_index] += 1

    return accuracy, correct, total, confusion


def save_confusion_matrix(setting, source, confusion, rows):
    for i, true_class in enumerate(CLASSES):
        for j, predicted_class in enumerate(CLASSES):
            rows.append({
                "setting": setting,
                "source": source,
                "true_class": true_class,
                "predicted_class": predicted_class,
                "count": int(confusion[i, j]),
            })


def main():
    print("\n============================================")
    print("MISSION 5: LAPTOP-TRAINED BOARD CLASSIFIER")
    print("============================================")

    split = load_npz("classifier_split.npz")

    train_ids = split["train_ids"]
    test_ids = split["test_ids"]

    print(f"\nTraining clips: {len(train_ids)}")
    print(f"Testing clips:  {len(test_ids)}")

    accuracy_rows = []
    confusion_rows = []

    for setting, config in SETTINGS.items():

        print(f"\n========== {setting} ==========")

        laptop = load_npz(config["laptop"])
        board = load_npz(config["board"])

        laptop_features = laptop["features"]
        laptop_ids = (
            laptop["clip_ids"]
            if "clip_ids" in laptop.files
            else laptop["clip_id"]
        )
        laptop_labels = (
            laptop["labels"]
        )

        board_features = board["features"]
        board_ids = board["clip_ids"]
        board_labels = board["labels"]

        # Confirm that laptop and board data contain the same clips.
        if not np.array_equal(laptop_ids, board_ids):
            raise ValueError(
                f"{setting}: laptop and board clip IDs do not match"
            )

        if not np.array_equal(laptop_labels, board_labels):
            raise ValueError(
                f"{setting}: laptop and board labels do not match"
            )

        if len(laptop_ids) != 144:
            raise ValueError(
                f"{setting}: expected 144 clips, found {len(laptop_ids)}"
            )

        laptop_vectors = make_clip_vectors(laptop_features)
        board_vectors = make_clip_vectors(board_features)

        # For the three 16 kHz settings, use the existing
        # laptop-trained classifier.
        if config["classifier"] is not None:

            saved = load_npz(config["classifier"])

            mean = saved["mean"]
            spread = saved["spread"]
            centroids = saved["centroids"]

            saved_train_ids = saved["train_ids"]
            saved_test_ids = saved["test_ids"]

            if not np.array_equal(saved_train_ids, train_ids):
                raise ValueError(
                    f"{setting}: training split does not match"
                )

            if not np.array_equal(saved_test_ids, test_ids):
                raise ValueError(
                    f"{setting}: test split does not match"
                )

            if list(saved["classes"]) != CLASSES:
                raise ValueError(
                    f"{setting}: classifier class order does not match"
                )

        else:
            # For 8 kHz, train on filtered laptop features.
            # Test on the board's unfiltered 8 kHz features.
            print(
                "Training a new centroid classifier "
                "using filtered 8 kHz laptop features."
            )

            mean, spread, centroids = train_centroid_classifier(
                laptop_vectors,
                laptop_labels,
                train_ids,
                laptop_ids,
            )

        # Select the same 48 test clips from both datasets.
        laptop_test_rows = get_rows_for_ids(laptop_ids, test_ids)
        board_test_rows = get_rows_for_ids(board_ids, test_ids)

        true_labels = board_labels[board_test_rows]

        laptop_predictions = predict(
            laptop_vectors[laptop_test_rows],
            mean,
            spread,
            centroids,
        )

        board_predictions = predict(
            board_vectors[board_test_rows],
            mean,
            spread,
            centroids,
        )

        laptop_acc, laptop_correct, total, laptop_cm = (
            accuracy_and_confusion(
                true_labels,
                laptop_predictions,
            )
        )

        board_acc, board_correct, _, board_cm = (
            accuracy_and_confusion(
                true_labels,
                board_predictions,
            )
        )

        print(
            f"Laptop test accuracy: "
            f"{laptop_correct}/{total} = {laptop_acc:.2f}%"
        )

        print(
            f"Board test accuracy:  "
            f"{board_correct}/{total} = {board_acc:.2f}%"
        )

        accuracy_rows.append({
            "setting": setting,
            "laptop_test_correct": laptop_correct,
            "board_test_correct": board_correct,
            "total_test_clips": total,
            "laptop_test_accuracy_percent": round(laptop_acc, 4),
            "board_test_accuracy_percent": round(board_acc, 4),
        })

        save_confusion_matrix(
            setting,
            "laptop",
            laptop_cm,
            confusion_rows,
        )

        save_confusion_matrix(
            setting,
            "board",
            board_cm,
            confusion_rows,
        )

        # Save the classifier parameters used for this setting.
        np.savez(
            RESULTS / f"board_classifier_{setting}.npz",
            mean=mean,
            spread=spread,
            centroids=centroids,
            train_ids=train_ids,
            test_ids=test_ids,
            classes=np.array(CLASSES),
        )

    # Save accuracy summary.
    accuracy_path = RESULTS / "board_classifier_accuracy.csv"

    with open(accuracy_path, "w", newline="") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=list(accuracy_rows[0].keys()),
        )
        writer.writeheader()
        writer.writerows(accuracy_rows)

    # Save confusion matrices in long-form CSV.
    confusion_path = RESULTS / "board_classifier_confusion_matrices.csv"

    with open(confusion_path, "w", newline="") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "setting",
                "source",
                "true_class",
                "predicted_class",
                "count",
            ],
        )
        writer.writeheader()
        writer.writerows(confusion_rows)

    print("\n============================================")
    print("CLASSIFIER EVALUATION FINISHED")
    print("============================================")

    print("\nFinal accuracy summary:")

    for row in accuracy_rows:
        print(
            f"{row['setting']:22s} | "
            f"Laptop: {row['laptop_test_accuracy_percent']:6.2f}% | "
            f"Board: {row['board_test_accuracy_percent']:6.2f}%"
        )

    print(f"\nSaved: {accuracy_path}")
    print(f"Saved: {confusion_path}")


if __name__ == "__main__":
    main()
