import os
from google import genai
from google.genai import errors

def get_project_recommendations(project_title, project_description, stages):
    """
    Формує запит до Gemini API для аналізу життєвого циклу ІТ-проєкту
    та повертає експертні рекомендації.
    """
    # Отримуємо ключ з середовища (або використовуємо змінну за замовчуванням)
    api_key = os.environ.get("GEMINI_API_KEY")
    
    if not api_key:
        return "⚠️ Помилка: Не знайдено API-ключ Gemini (`GEMINI_API_KEY`). Будь ласка, налаштуйте його у змінних середовища."

    try:
        # Ініціалізація клієнта за допомогою офіційного SDK google-genai
        client = genai.Client(api_key=api_key)

        # Формуємо список етапів для контексту
        stages_info = ""
        if stages:
            for i, stage in enumerate(stages, 1):
                status = getattr(stage, 'status', 'Не вказано')
                deadline = getattr(stage, 'deadline', 'Не вказано')
                stages_info += f"{i}. {stage.title} (Дедлайн: {deadline}, Статус: {status})\n"
        else:
            stages_info = "Етапи поки не створені."

        # Створюємо структурований промпт українською мовою
        prompt = f"""
Ти — досвідчений експерт з управління ІТ-проєктами (IT Project Manager / Scrum Master). 
Проаналізуй поточний стан проєкту та надай професійні рекомендації.

Назва проєкту: {project_title}
Опис проєкту: {project_description or 'Опис відсутній'}

Етапи та завдання проєкту:
{stages_info}

Будь ласка, надай короткий та конструктивний аналіз:
1. Оцінка потенційних ризиків або вузьких місць у життєвому циклі цього проєкту.
2. Рекомендації щодо оптимізації термінів або розподілу завдань.
3. Поради для команди щодо успішного завершення наступних етапів.

Відповідь сформуй чітко, професійно, у форматі маркованих списків.
"""

        # Виклик моделі Gemini (використовуємо швидку та ефективну модель gemini-2.5-flash)
        response = client.models.generate_content(
            model='gemini-2.5-flash',
            contents=prompt,
        )

        return response.text

    except errors.APIError as e:
        return f"❌ Помилка API Gemini: {e.message}"
    except Exception as e:
        return f"❌ Сталася непередбачена помилка при зверненні до Gemini: {str(e)}"