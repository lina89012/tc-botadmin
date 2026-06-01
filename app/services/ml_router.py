"""
Обёртка над ML-классификатором для маршрутизации технических заявок.

Функция classify_for_worker(text) принимает текст описания неисправности
и возвращает кортеж (WorkerType | None, confidence: float).

Логика:
  1. Вызываем predict_request_type из app.ml.classifier.
  2. Преобразуем строковую метку класса в WorkerType.
  3. Метки impex / pass_req / contact не относятся к техзаявкам → None.
  4. Если модель не уверена (< ML_CONFIDENCE_THRESHOLD) → None.

Соответствие меток:
  work_el  → WorkerType.electric
  work_pl  → WorkerType.plumbing
  work_ac  → WorkerType.ventilation  (кондиционирование/вентиляция)
  elevator → WorkerType.elevator     (нужно добавить в synthetic_data)
"""
from __future__ import annotations

from typing import Optional, Tuple

from loguru import logger

from app.config import settings
from app.db.models import WorkerType


# Маппинг меток ML-классификатора → WorkerType
_LABEL_TO_WORKER: dict[str, WorkerType] = {
    "work_el":  WorkerType.electric,
    "work_pl":  WorkerType.plumbing,
    "work_ac":  WorkerType.ventilation,
    "elevator": WorkerType.elevator,
}

# Метки, которые не относятся к техзаявкам — маршрутизация не нужна
_NON_TECH_LABELS = {"impex", "pass_req", "contact"}

def classify_for_worker(
    text: str,
    threshold: Optional[float] = None,
) -> Tuple[Optional[WorkerType], float]:
    """
    Классифицирует текст технической заявки по типу специалиста.

    Возвращает:
      (WorkerType, confidence) — если модель уверена выше порога
      (None, confidence)       — если ниже порога или неизвестная метка
    """
    if threshold is None:
        threshold = settings.ML_CONFIDENCE_THRESHOLD  # 0.65 из .env

    text = (text or "").strip()
    if not text:
        return None, 0.0

    try:
        from app.ml.classifier import predict_request_type
        label, confidence, _ = predict_request_type(text, confidence_threshold=0.0)
    except FileNotFoundError as exc:
        logger.warning(f"ML модель не найдена — маршрутизация отключена: {exc}")
        return None, 0.0
    except Exception as exc:
        logger.error(f"ML classify failed: {exc}", exc_info=True)
        return None, 0.0

    if label is None or label in _NON_TECH_LABELS:
        return None, confidence or 0.0

    worker = _LABEL_TO_WORKER.get(label)
    if worker is None:
        logger.warning(f"ML label '{label}' не имеет соответствия в WorkerType")
        return None, confidence

    if confidence < threshold:
        logger.debug(
            f"ML low confidence: label={label!r}, conf={confidence:.2f} < {threshold}"
        )
        return None, confidence

    logger.info(
        f"ML classify OK: '{text[:60]}...' → {worker.value} (conf={confidence:.2f})"
    )
    return worker, confidence


def merge_predictions(
    text_pred: Optional[WorkerType],
    text_conf: float,
    cv_pred: Optional[Tuple[WorkerType, float]],
) -> Tuple[Optional[WorkerType], float]:
    """
    Объединяет предсказания текстовой ML и CV-модели
    методом взвешенного голосования (0.7 текст + 0.3 фото).

    cv_pred — кортеж (WorkerType, confidence) из app.services.cv_vision,
    или None если фото не приложено.
    """
    if cv_pred is None:
        return text_pred, text_conf

    cv_type, cv_conf = cv_pred

    if text_pred == cv_type:
        # Обе модели согласны — суммируем уверенность
        merged_conf = min(1.0, 0.7 * text_conf + 0.3 * cv_conf)
        return text_pred, merged_conf

    # Расхождение — приоритет у текстовой модели, но снижаем уверенность
    return text_pred, text_conf * 0.85

