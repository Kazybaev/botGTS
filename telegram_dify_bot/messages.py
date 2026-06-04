START_MESSAGE = (
    "Здравствуйте. Я информационный ассистент по таможенным вопросам в Кыргызской "
    "Республике. Помогу получить информацию о ввозе и вывозе товаров и транспортных "
    "средств, таможенных платежах, льготах, ограничениях и порядке оформления. "
    "Задайте ваш вопрос."
)
RESET_MESSAGE = "Диалог сброшен."

ANSWER_UNAVAILABLE = "Не удалось подготовить ответ. Попробуйте повторить запрос позже."
REQUEST_FAILED = "Не удалось обработать запрос. Попробуйте позже."
SERVICE_SLOW = "Сервис отвечает дольше обычного. Попробуйте позже."
SERVICE_UNAVAILABLE = "Сервис временно недоступен. Попробуйте позже."
SERVICE_UNAVAILABLE_ADMIN = "Сервис временно недоступен. Обратитесь к администратору."
TOO_MANY_REQUESTS = "Сейчас слишком много запросов. Попробуйте позже."
TECHNICAL_ERROR = "Произошла техническая ошибка. Попробуйте позже."


def dify_status_message(status_code: int) -> str:
    if status_code in {401, 403}:
        return SERVICE_UNAVAILABLE_ADMIN
    if status_code == 429:
        return TOO_MANY_REQUESTS
    if 500 <= status_code <= 599:
        return SERVICE_UNAVAILABLE

    return REQUEST_FAILED
