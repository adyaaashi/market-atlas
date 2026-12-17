"""Evaluation helpers for a manually labelled relationship benchmark.

Metrics are reported per relationship class. A score or graph prediction is not
considered a correct relationship unless the benchmark label says so.
"""
from collections import defaultdict


def classification_metrics(expected, predicted):
    if len(expected) != len(predicted):
        raise ValueError("Expected and predicted labels must have equal length.")
    labels = sorted(set(expected) | set(predicted))
    result = {}
    for label in labels:
        tp = sum(a == label and b == label for a, b in zip(expected, predicted))
        fp = sum(a != label and b == label for a, b in zip(expected, predicted))
        fn = sum(a == label and b != label for a, b in zip(expected, predicted))
        tn = sum(a != label and b != label for a, b in zip(expected, predicted))
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        result[label] = {"tp": tp, "fp": fp, "fn": fn, "tn": tn,
                         "precision": round(precision, 4), "recall": round(recall, 4),
                         "f1": round(f1, 4), "support": tp + fn}
    return result


def evaluate_benchmark(rows, predicted_field="predicted_type", expected_field="expected_type"):
    """Evaluate rows containing human-reviewed expected and system-predicted labels."""
    usable = [row for row in rows or [] if row.get(expected_field) is not None]
    return classification_metrics([row.get(expected_field, "") for row in usable],
                                  [row.get(predicted_field, "") for row in usable])


def benchmark_error_rows(rows, predicted_field="predicted_type", expected_field="expected_type"):
    errors = []
    for row in rows or []:
        expected, predicted = row.get(expected_field, ""), row.get(predicted_field, "")
        if expected == predicted:
            continue
        if expected and not predicted:
            kind = "false_negative"
        elif predicted and not expected:
            kind = "false_positive"
        else:
            kind = "misclassified_relationship_type"
        errors.append(dict(row, error_kind=kind))
    return errors


def threshold_sweep(rows, score_field="score", expected_field="expected_type",
                    positive_label="relationship", thresholds=None):
    """Evaluate score cutoffs against a manually labelled positive/negative benchmark."""
    thresholds = list(thresholds if thresholds is not None else (40, 50, 60, 70, 80, 90))
    usable = [row for row in rows or [] if row.get(expected_field) is not None]
    output = []
    for threshold in thresholds:
        truth, predicted = [], []
        for row in usable:
            try:
                score = float(row.get(score_field, ""))
            except (TypeError, ValueError):
                score = 0.0
            truth.append(row.get(expected_field) == positive_label)
            predicted.append(score >= float(threshold))
        tp = sum(a and b for a, b in zip(truth, predicted))
        fp = sum((not a) and b for a, b in zip(truth, predicted))
        fn = sum(a and (not b) for a, b in zip(truth, predicted))
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        output.append({"threshold": float(threshold), "true_positive": tp,
            "false_positive": fp, "false_negative": fn,
            "precision": round(precision, 4), "recall": round(recall, 4),
            "f1": round(f1, 4), "support": len(usable)})
    return output
