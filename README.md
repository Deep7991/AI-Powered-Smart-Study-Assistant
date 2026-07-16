# Smart Study Assistant

AI-powered web app that helps students interact with PDF notes using Google Gemini.

## Features
- PDF upload & text extraction
- Full notes summarization
- Topic-based summary
- Question generation
- Marks-based answers (2/5/10 marks)
- Quiz generation
- Voice-to-text input
- Chat history
- User authentication

## Tech Stack
- Flask, SQLite, PyPDF2
- Google Gemini API
- HTML, CSS, JavaScript
- Web Speech API

## Quick Start
```bash
git clone https://github.com/Deep7991/AI-Powered-Smart-Study-Assistant.git
cd smart-study-assistant
pip install -r requirements.txt
echo "GEMINI_API_KEY=your_api_key" > .env
python app.py
