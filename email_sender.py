from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.message import EmailMessage
import smtplib
import ssl
import models, logging
from pathlib import Path
from tempfile import NamedTemporaryFile
from html import escape
from config import EMAIL_SENDER_NAME, SMTP_EMAIL, SMTP_HOST, SMTP_PASSWORD, SMTP_PORT, SMTP_TIMEOUT

sender_email = SMTP_EMAIL

# ==================== КОНФИГУРАЦИЯ ЛОГИРОВАНИЯ ====================
logging.basicConfig(
    level=logging.INFO,  # DEBUG для отладки, INFO для продакшена
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler()  # Вывод в stdout (захватывается контейнером)
    ]
)

logger = logging.getLogger(__name__)

def _sender_value() -> str:
    """Получить значение отправителя."""
    return sender_email if not EMAIL_SENDER_NAME else f"{EMAIL_SENDER_NAME} <{sender_email}>"


def _extract_text_body(msg) -> str:
    """Извлечь текстовое тело из существующего сообщения (для совместимости с моделями)."""
    try:
        if msg.is_multipart():
            part = next((part for part in msg.walk()
                         if part.get_content_type() == 'text/plain'
                         and part.get_content_disposition() != 'attachment'), None)
            return _extract_text_body(part) if part is not None else ''
        payload = msg.get_payload(decode=True)
        charset = msg.get_content_charset() or 'utf-8'
        if payload is None:
            payload = msg.get_payload()
            return payload if isinstance(payload, str) else ''
        return payload.decode(charset, errors='replace')
    except Exception:
        return ""


def _build_html_body(text_content: str) -> str:
    """Сформировать HTML версию текста."""
    return f'<pre style="font-family:inherit;white-space:pre-wrap">{escape(text_content)}</pre>'


def _deliver_message(address: str, msg: MIMEMultipart) -> str:
    """Отправка письма через SMTP с подробной диагностикой."""

    # Проверка конфигурации отправителя
    if not sender_email:
        logger.error(f'Обнаружена ошибка: не задан SMTP_EMAIL для отправителя')
        return 'Обнаружена ошибка: не задан SMTP_EMAIL для отправителя'

    if not SMTP_PASSWORD:
        logger.error('Обнаружена ошибка: не задан SMTP_PASSWORD')
        return 'Обнаружена ошибка: не задан SMTP_PASSWORD'

    # Извлечение текстового тела из входящего сообщения
    text_content = _extract_text_body(msg)

    # Подготовка исходящего сообщения
    outgoing = MIMEMultipart('alternative')
    outgoing['From'] = _sender_value()
    outgoing['To'] = address
    outgoing['Subject'] = msg.get('Subject', '')

    logger.info(f"Подготовка отправки: {outgoing['From']} -> {address}")
    logger.debug(f"Тема: {outgoing['Subject']}")

    # Добавление альтернативных частей (plain + html)
    outgoing.attach(MIMEText(text_content, 'plain', 'utf-8'))
    outgoing.attach(MIMEText(_build_html_body(text_content), 'html', 'utf-8'))

    try:
        logger.info(f"Подключение к SMTP серверу {SMTP_HOST}:{SMTP_PORT}")

        with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=SMTP_TIMEOUT) as server:
            # Установление безопасного соединения (TLS/SSL)
            server.starttls(context=ssl.create_default_context())

            logger.info(f"Авторизация: {sender_email} -> {SMTP_PASSWORD[:4]}...")
            server.login(sender_email, SMTP_PASSWORD)

            logger.info(f"Отправка сообщения на {address}")
            server.send_message(outgoing)

            logger.info(f'Письмо успешно отправлено на {address}')

        return f'Письмо было отправлено на {address}'

    except (OSError, smtplib.SMTPException, ValueError) as e:
        error_msg = str(e)
        logger.error(f'Обнаружена ошибка отправки письма: {error_msg}')

        # Более подробная диагностика для отладки в контейнере
        if '401' in error_msg or '535' in error_msg:
            logger.warning('Возможна проблема с авторизацией (неверный пароль или email)')
        elif '421' in error_msg or '408' in error_msg:
            logger.warning('Сервер SMTP временно недоступен, попробуйте позже')

        return f'Обнаружена ошибка отправки письма: {error_msg}'

    except Exception as e:
        # Ловим любые другие исключения для полной диагностики
        logger.exception(f'Неожиданная ошибка при отправке: {type(e).__name__}')
        return f'Обнаружена неизвестная ошибка: {e}'


def send_email(address, path_to_json):
    """Отправить письмо из JSON файла."""
    if not isinstance(path_to_json, (str, Path)):
        with NamedTemporaryFile(mode='wb', suffix='.json', delete=True) as temp_file:
            temp_file.write(path_to_json.data)
            temp_file.flush()
            msg = models.make_email_from_json(temp_file.name)
    else:
        msg = models.make_email_from_json(path_to_json)

    return _deliver_message(address, msg)


def send_request_notification(address: str, text: str, country: str = "russia") -> str:
    """Отправить копию запроса сайта модераторам Telegram."""
    normalized_country = models.normalize_country(country)
    subjects = {
        "russia": "Audit Advisor: Новая заявка с сайта",
        "usa": "Audit Advisor: New Website Request (USA)",
        "uk": "Audit Advisor: New Website Request (UK)",
    }

    msg = EmailMessage()
    msg['Subject'] = subjects[normalized_country]
    msg.set_content(text, subtype='plain', charset='utf-8')

    return _deliver_message(address, msg)


def send_bad_email(address, country="russia"):
    """Отправить уведомление об отклонении."""
    sample = models.load_template('bad', country)
    fallback_subjects = {
        "russia": 'Audit Advisor: Ваш запрос на сертификацию отклонён',
        "usa": 'Audit Advisor: Your Certification Request Was Not Approved',
        "uk": 'Audit Advisor: Your Certification Request Was Not Approved',
    }

    normalized_country = models.normalize_country(country)
    subject, body = models.split_subject_and_body(sample, fallback_subjects[normalized_country])

    msg = EmailMessage()
    msg['Subject'] = subject
    msg.set_content(body, subtype='plain', charset='utf-8')

    return _deliver_message(address, msg)


def send_answer(address, country="russia") -> str:
    """Отправка уведомления об успешной отправке запроса на сертификацию."""

    logger.info(f"Начало отправки ответа: {address}, страна: {country}")

    # Загрузка шаблона и подготовка данных
    sample = models.load_template('success', country)
    fallback_subjects = {
        "russia": 'Audit Advisor: Подтверждение успешной отправки запроса на сертификацию',
        "usa": 'Audit Advisor: Your Certification Request Has Been Successfully Submitted',
        "uk": 'Audit Advisor: Your Certification Request Has Been Successfully Submitted',
    }

    normalized_country = models.normalize_country(country)
    subject, body = models.split_subject_and_body(sample, fallback_subjects[normalized_country])

    logger.info(f"Тема письма: {subject}")
    logger.debug(f"Текст тела: {body[:100]}...")  # Лог только части текста для экономии места

    # Создание сообщения в стиле EmailMessage (как в примере)
    msg = EmailMessage()
    msg["From"] = _sender_value()
    msg["To"] = address
    msg["Subject"] = subject
    msg.set_content(body, subtype='plain')  # Указываем plain text

    logger.info(f"Подготовка отправки: {msg['From']} -> {address}")

    try:
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=SMTP_TIMEOUT) as server:
            server.starttls(context=ssl.create_default_context())
            server.login(sender_email, SMTP_PASSWORD)

            logger.info(f"Отправка сообщения на {address}")
            server.send_message(msg)

        return f'Письмо было успешно отправлено на {address}'

    except (OSError, smtplib.SMTPException, ValueError) as e:
        error_msg = str(e)
        logger.error(f'Обнаружена ошибка отправки письма: {error_msg}')

        # Детальная диагностика для отладки в контейнере
        if '401' in error_msg or '535' in error_msg:
            logger.warning('Возможна проблема с авторизацией (неверный пароль или email)')
        elif '421' in error_msg or '408' in error_msg:
            logger.warning('Сервер SMTP временно недоступен, попробуйте позже')

        return f'Обнаружена ошибка отправки письма: {error_msg}'

    except Exception as e:
        # Ловим любые другие исключения для полной диагностики
        logger.exception(f'Неожиданная ошибка при отправке: {type(e).__name__}')
        return f'Обнаружена неизвестная ошибка: {e}'
