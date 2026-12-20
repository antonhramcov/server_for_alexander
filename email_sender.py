from email.message import EmailMessage
import smtplib
import ssl
import models
from pathlib import Path
from tempfile import NamedTemporaryFile
from html import escape
from config import EMAIL_SENDER_NAME, SMTP_EMAIL, SMTP_HOST, SMTP_PASSWORD, SMTP_PORT, SMTP_TIMEOUT

sender_email = SMTP_EMAIL


def _sender_value() -> str:
    """Получить значение отправителя."""
    return sender_email if not EMAIL_SENDER_NAME else f"{EMAIL_SENDER_NAME} <{sender_email}>"


def _extract_text_body(msg) -> str:
    """Извлечь текстовое тело из существующего сообщения (для совместимости с моделями)."""
    try:
        payload = msg.get_payload(decode=True)
        charset = msg.get_content_charset() or 'utf-8'
        if payload is None:
            return str(msg.get_payload())
        return payload.decode(charset, errors='replace')
    except Exception:
        return ""


def _build_html_body(text_content: str) -> str:
    """Сформировать HTML версию текста."""
    return f'<pre style="font-family:inherit;white-space:pre-wrap">{escape(text_content)}</pre>'


def _deliver_message(address: str, msg) -> str:
    """Отправить сообщение через SMTP с корректной настройкой SSL."""
    if not sender_email:
        return 'Обнаружена ошибка: не задан SMTP_EMAIL для отправителя'
    if not SMTP_PASSWORD:
        return 'Обнаружена ошибка: не задан SMTP_PASSWORD'

    text_content = _extract_text_body(msg)

    outgoing = EmailMessage()
    outgoing['From'] = _sender_value()
    outgoing['To'] = address
    outgoing['Subject'] = msg.get('Subject', '') if hasattr(msg, 'get') else ''

    outgoing.set_content(text_content, subtype='plain', charset='utf-8')
    html_body = _build_html_body(text_content)
    outgoing.add_alternative(html_body, subtype='html', charset='utf-8')

    try:
        # Определяем порт и протокол в зависимости от настроек
        if SMTP_PORT == 465:
            with smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, timeout=SMTP_TIMEOUT) as server:
                server.login(sender_email, SMTP_PASSWORD)
                server.send_message(outgoing)
        else:
            # Для портов 25 или 587 используем STARTTLS
            with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=SMTP_TIMEOUT) as server:
                server.starttls(context=ssl.create_default_context())
                server.login(sender_email, SMTP_PASSWORD)
                server.send_message(outgoing)
    except (OSError, smtplib.SMTPException, ValueError) as e:
        return f'Обнаружена ошибка отправки письма: {e}'

    return f'Письмо было отправлено на {address}'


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


def send_answer(address, country="russia"):
    """Отправить уведомление об успешной отправке."""

    print(f"\n{'=' * 60}")
    print(f"[FUNCTION] Начало функции send_answer")
    print(f"{'=' * 60}")

    # Загружаем шаблон
    try:
        sample = models.load_template('success', country)
        print(f"[DEBUG] Шаблон загружен успешно")
    except Exception as e:
        print(f"[ERROR] Ошибка загрузки шаблона: {e}")
        return 'Ошибка загрузки шаблона'

    # Фоллбэк-темы для разных стран
    fallback_subjects = {
        "russia": 'Audit Advisor: Подтверждение успешной отправки запроса на сертификацию',
        "usa": 'Audit Advisor: Your Certification Request Has Been Successfully Submitted',
        "uk": 'Audit Advisor: Your Certification Request Has Been Successfully Submitted',
    }

    # Нормализуем страну и получаем тему/тело
    normalized_country = models.normalize_country(country)
    subject, body = models.split_subject_and_body(sample, fallback_subjects[normalized_country])

    print(f"[DEBUG] Тема письма: {subject}")
    print(f"[DEBUG] Тело письма (первые 200 символов): {body[:200]}...")

    # Создаем сообщение
    msg = EmailMessage()
    msg["From"] = sender_email
    msg["To"] = address
    msg["Subject"] = subject

    print(f"[DEBUG] Отправитель: {msg['From']}")
    print(f"[DEBUG] Получатель: {msg['To']}")

    # Добавляем текст и HTML-версию
    msg.set_content(body, subtype='plain', charset='utf-8')

    html_body = _build_html_body(body)
    msg.add_alternative(html_body, subtype='html', charset='utf-8')

    print(f"[DEBUG] Письмо подготовлено для отправки")

    # Отправляем через _deliver_message
    result = _deliver_message(address, msg)

    return result
