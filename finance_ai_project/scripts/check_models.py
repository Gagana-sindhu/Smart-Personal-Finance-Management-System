"""Utility script to verify that bundled scikit-learn models load properly."""

from pathlib import Path
import joblib

ROOT = Path(__file__).resolve().parent.parent


def main():
    expense_path = ROOT / "models" / "expense_model_v2.pkl"
    if expense_path.exists():
        expense = joblib.load(expense_path)
        print("Expense model loaded successfully:", type(expense).__name__)
    else:
        print("Expense model not found at", expense_path)

    classifier_path = ROOT / "models" / "classifier_model.pkl"
    if classifier_path.exists():
        classifier = joblib.load(classifier_path)
        print("Classifier model loaded successfully:", type(classifier).__name__)
    else:
        print("Classifier model not found at", classifier_path)


if __name__ == "__main__":
    main()
