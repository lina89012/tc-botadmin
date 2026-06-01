"""
CLI для проверки модели. Запуск:

    python -m app.ml.predict "не работает кондей"
    python -m app.ml.predict "хочу вывезти товар завтра"

Или интерактивно:
    python -m app.ml.predict
"""
import sys

from app.ml.classifier import predict_request_type


CLASS_NAMES_RU = {
    "impex":    "Ввоз/вывоз товара",
    "work_ac":  "Работы: кондиционер",
    "work_el":  "Работы: электрика",
    "work_pl":  "Работы: сантехника",
    "pass_req": "Заявка на пропуск",
    "contact":  "Общий вопрос / связь с админом",
}


def explain(text: str) -> None:
    label, conf, eta = predict_request_type(text)
    if label is None:
        print(f"  [не классифицировано, max confidence={conf:.2f}]")
        return
    name = CLASS_NAMES_RU.get(label, label)
    print(f"  Класс:           {name} ({label})")
    print(f"  Уверенность:     {conf:.0%}")
    if eta is not None:
        print(f"  Прогноз срока:   ~{eta} рабочих часов")


def main():
    if len(sys.argv) > 1:
        text = " ".join(sys.argv[1:])
        print(f"Текст: {text!r}")
        explain(text)
        return

    print("Введите текст обращения. Пустая строка — выход.\n")
    while True:
        try:
            text = input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not text:
            break
        explain(text)


if __name__ == "__main__":
    main()
