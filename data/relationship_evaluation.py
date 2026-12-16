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
    return [dict(row, error_kind="false_negative" if row.get(expected_field) else "false_positive")
            for row in rows or [] if row.get(expected_field, "") != row.get(predicted_field, "")]
