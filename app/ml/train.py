"""
Обучение модели классификатора типа обращения.

Запуск:
    python -m app.ml.train

Что делает:
  1. Загружает синтетический датасет из app/ml/synthetic_data.py.
  2. Обучает Pipeline (word TF-IDF + char TF-IDF → LogisticRegression).
  3. Печатает classification_report по hold-out выборке (20 %).
  4. Сохраняет финальную модель (обученную на всём датасете) в ml_data/model.joblib.
"""
from __future__ import annotations

from pathlib import Path

import joblib
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import train_test_split, cross_val_score
from sklearn.pipeline import Pipeline, FeatureUnion
from sklearn.metrics import classification_report

from app.config import settings
from app.ml.synthetic_data import TRAINING_SAMPLES


MODEL_PATH = Path(settings.ML_MODEL_PATH)


def build_pipeline() -> Pipeline:
    """
    FeatureUnion: word-уровень (унgrammy + биgrammy) + char-уровень (3-5 символов).
    Word-признаки хорошо работают на осмысленных фразах, char-признаки —
    на словах с опечатками и разговорном сленге («кондей», «кондёр», «розетка накрылась»).
    """
    features = FeatureUnion([
        ("word", TfidfVectorizer(
            analyzer="word",
            ngram_range=(1, 2),
            min_df=1,
            lowercase=True,
            sublinear_tf=True,
        )),
        ("char", TfidfVectorizer(
            analyzer="char_wb",
            ngram_range=(3, 5),
            min_df=1,
            lowercase=True,
            sublinear_tf=True,
        )),
    ])
    return Pipeline([
        ("features", features),
        ("clf", LogisticRegression(
            max_iter=2000,
            class_weight="balanced",
            C=3.0,
            solver="lbfgs",
        )),
    ])


def train():
    texts = [t for (t, _) in TRAINING_SAMPLES]
    labels = [l for (_, l) in TRAINING_SAMPLES]

    classes = sorted(set(labels))
    print(f"Размер выборки: {len(texts)}")
    print(f"Классы ({len(classes)}): {classes}")
    print("Распределение:")
    for c in classes:
        print(f"  {c:12s}: {labels.count(c)} примеров")

    # Hold-out для честной оценки
    X_train, X_test, y_train, y_test = train_test_split(
        texts, labels, test_size=0.2, random_state=42, stratify=labels,
    )
    print(f"\nОбучение: {len(X_train)}, тест: {len(X_test)}")

    pipe = build_pipeline()
    pipe.fit(X_train, y_train)

    y_pred = pipe.predict(X_test)
    print("\n=== Качество на hold-out (20 %) ===")
    print(classification_report(y_test, y_pred, zero_division=0))

    # Кросс-валидация на всём датасете (5 фолдов)
    pipe_cv = build_pipeline()
    cv_scores = cross_val_score(pipe_cv, texts, labels, cv=5, scoring="f1_weighted")
    print(f"=== Кросс-валидация (5-fold weighted F1) ===")
    print(f"  {cv_scores.round(3)} → среднее: {cv_scores.mean():.3f} ± {cv_scores.std():.3f}")

    # Финальная модель — обучаем на всём датасете
    print("\nОбучение финальной модели на всём датасете...")
    pipe_final = build_pipeline()
    pipe_final.fit(texts, labels)

    MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(pipe_final, MODEL_PATH)
    print(f"✓ Модель сохранена: {MODEL_PATH}")

    # Быстрый smoke-test
    print("\n=== Smoke-тест ===")
    smoke = [
        ("Не работает кондиционер", "work_ac"),
        ("Сломалась розетка", "work_el"),
        ("Течёт труба", "work_pl"),
        ("Лифт застрял", "elevator"),
        ("Нужен пропуск сотруднику", "pass_req"),
        ("Нужно завезти товар завтра", "impex"),
        ("Хочу поговорить с администратором", "contact"),
        ("Кондей не дует холодом", "work_ac"),
        ("Выбило автомат в щитке", "work_el"),
    ]
    ok = 0
    for text, expected in smoke:
        proba = pipe_final.predict_proba([text])[0]
        pred = pipe_final.classes_[proba.argmax()]
        conf = proba.max()
        status = "✓" if pred == expected else "✗"
        print(f"  {status} [{conf:.2f}] '{text}' → {pred} (ожидали: {expected})")
        if pred == expected:
            ok += 1
    print(f"\nSmoke-тест: {ok}/{len(smoke)} верно")
    return pipe_final


if __name__ == "__main__":
    train()
