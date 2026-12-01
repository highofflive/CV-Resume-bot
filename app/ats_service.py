import os
import json
import requests
from openai import OpenAI
from texts import ATS_SYSTEM_PROMPT

client = OpenAI(
    base_url="https://api.groq.com/openai/v1",
    api_key=os.getenv("GROQ_API_KEY")
)

def fetch_job_text_from_url(url: str) -> str:
    """Отримує очищений текст вакансії за посиланням через Jina Reader."""
    jina_url = f"https://r.jina.ai/{url}"
    response = requests.get(jina_url, timeout=15)

    if response.status_code != 200 or not response.text.strip():
        raise ValueError("Не вдалося завантажити сторінку.")
    
    # Обрізаємо до 12 000 символів, щоб вкластися в ліміти токенів
    text = response.text.strip()[:12000]
    
    # Перевірка, чи не заблокував сайт доступ (капча / сторінка входу)
    if len(text) < 200:
        raise ValueError("Сторінка закрита від перегляду.")
        
    return text

def analyze_resume_ats(resume_data: str, job_description: str) -> dict:
    """Порівнює резюме та вакансію через модель Llama на Groq."""
    user_prompt = f"Дані резюме:\n{resume_data}\n\nОпис вакансії:\n{job_description}"
    
    response = client.chat.completions.create(
        model="llama-3.3-70b-versatile",
        messages=[
            {"role": "system", "content": ATS_SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt}
        ],
        response_format={"type": "json_object"},
        temperature=0.2
    )
    return json.loads(response.choices[0].message.content)