"""
Классификатор типа обращения по тексту свободного сообщения.
Подход: TF-IDF (char n-grams + word n-grams) → LogisticRegression
с балансировкой классов.

Использование:
    from app.ml.classifier import predict_request_type
    label, confidence, eta_hours = predict_request_type("кондей не дует")
    # label='work_ac', confidence=0.87, eta_hours=24
"""
from __future__ import annotations

from pathlib import Path
from typing import Tuple, Optional
import joblib
from loguru import logger

from app.config import settings
from app.ml.synthetic_data import AVG_DURATION_HOURS


# Корень проекта (rental_chatbot/) — два уровня вверх от app/ml/classifier.py
_PROJECT_ROOT = Path(__file__).resolve().parents[2]

# Если путь в настройках абсолютный — используем как есть,
# иначе интерпретируем относительно корня проекта.
_raw_path = Path(settings.ML_MODEL_PATH)
MODEL_PATH = _raw_path if _raw_path.is_absolute() else (_PROJECT_ROOT / _raw_path)


class _ModelHolder:
    """Ленивая загрузка обученной модели, чтобы import был дешёвым."""
    _pipeline = None

    @classmethod
    def get(cls):
        if cls._pipeline is None:
            if not MODEL_PATH.exists():
                raise FileNotFoundError(
                    f"Модель не найдена по пути {MODEL_PATH}. "
                    f"Запустите: python -m app.ml.train"
                )
            cls._pipeline = joblib.load(MODEL_PATH)
            logger.info(f"ML-модель загружена: {MODEL_PATH}")
        return cls._pipeline


def predict_request_type(text: str, confidence_threshold: float = 0.35
                         ) -> Tuple[Optional[str], float, Optional[int]]:
    """
    Вернёт (label, confidence, eta_hours).
    Если уверенность ниже порога — label=None (значит, не классифицировали).
    eta_hours — прогноз срока выполнения в рабочих часах (или None).
    """
    text = (text or "").strip()
    if not text:
        return None, 0.0, None

    try:
        pipe = _ModelHolder.get()
    except FileNotFoundError:
        # Если модели нет — graceful degradation: возвращаем неклассифицированный.
        return None, 0.0, None

    proba = pipe.predict_proba([text])[0]
    classes = pipe.classes_
    best_idx = proba.argmax()
    best_label = classes[best_idx]
    best_conf = float(proba[best_idx])

    if best_conf < confidence_threshold:
        return None, best_conf, None

    eta = AVG_DURATION_HOURS.get(best_label)
    return best_label, best_conf, eta
