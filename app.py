import os
import PyPDF2
import google.generativeai as genai
from flask import Flask, render_template, request, jsonify, session, redirect, url_for, flash
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from dotenv import load_dotenv
import uuid
from datetime import datetime
import time

load_dotenv()

# ---------- Gemini Setup ----------
GEMINI_API_KEY = os.getenv('GEMINI_API_KEY')
if not GEMINI_API_KEY:
    print("⚠️  WARNING: GEMINI_API_KEY not found in .env file")
    GEMINI_API_KEY = "YOUR_API_KEY_HERE"

genai.configure(api_key=GEMINI_API_KEY)

# Dynamically find a working model
def find_working_model():
    print("\n🔍 Scanning for available models...")
    try:
        models = genai.list_models()
        working_models = []
        for m in models:
            if 'generateContent' in m.supported_generation_methods:
                working_models.append(m.name)
                print(f"✅ Found: {m.name}")
        if not working_models:
            print("❌ No models with generateContent support found.")
            return None
        # Prefer flash models
        preferred = [name for name in working_models if 'flash' in name.lower()]
        chosen = preferred[0] if preferred else working_models[0]
        print(f"\n✨ Selected model: {chosen}")
        return chosen
    except Exception as e:
        print(f"❌ Error listing models: {e}")
        return None

model_name = find_working_model()
if model_name is None:
    print("❌ CRITICAL: Could not find any working Gemini model.")
    exit(1)

model = genai.GenerativeModel(model_name)
# -----------------------------------

# ---------- Flask App Setup ----------
app = Flask(__name__)
app.config['SECRET_KEY'] = os.urandom(24)
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///study_assistant.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['UPLOAD_FOLDER'] = 'uploads'
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024

os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = 'login'

# ---------- Database Models ----------
class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(200), nullable=False)
    chat_history = db.relationship('ChatHistory', backref='user', lazy=True)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

class ChatHistory(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)
    type = db.Column(db.String(50))          # 'summary', 'qa', 'topic', 'system'
    content = db.Column(db.Text)              # store full content or preview
    question = db.Column(db.Text, nullable=True)   # for Q&A entries
    answer = db.Column(db.Text, nullable=True)

with app.app_context():
    db.create_all()

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))
# --------------------------------------

# ---------- Helper Functions ----------
def extract_text_from_pdf(pdf_path):
    text = ""
    try:
        with open(pdf_path, 'rb') as file:
            pdf_reader = PyPDF2.PdfReader(file)
            if len(pdf_reader.pages) == 0:
                return ""
            for page in pdf_reader.pages:
                try:
                    page_text = page.extract_text()
                    if page_text:
                        text += page_text + "\n"
                except Exception as e:
                    print(f"Page error: {e}")
                    continue
        return text.strip()
    except Exception as e:
        print(f"PDF error: {e}")
        return ""

def get_gemini_response(prompt, context=""):
    max_retries = 3
    retry_delay = 1
    for attempt in range(max_retries):
        try:
            full_prompt = f"""Context from study notes:
{context}

User Request:
{prompt}

Provide a helpful, accurate, educational response based on the context. If information is missing, say so politely and suggest related topics."""
            response = model.generate_content(full_prompt)
            return response.text
        except Exception as e:
            print(f"Attempt {attempt+1} failed: {e}")
            if attempt < max_retries-1:
                time.sleep(retry_delay)
                retry_delay *= 2
            else:
                return f"Error: {str(e)}"
# --------------------------------------

# ---------- Authentication Routes ----------
@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form.get('email')
        password = request.form.get('password')
        user = User.query.filter_by(email=email).first()
        if user and user.check_password(password):
            login_user(user)
            flash('Logged in successfully!', 'success')
            return redirect(url_for('index'))
        else:
            flash('Invalid email or password', 'error')
    return render_template('login.html')

@app.route('/signup', methods=['GET', 'POST'])
def signup():
    if request.method == 'POST':
        username = request.form.get('username')
        email = request.form.get('email')
        password = request.form.get('password')
        # Check if user already exists
        if User.query.filter_by(email=email).first():
            flash('Email already registered', 'error')
            return redirect(url_for('signup'))
        if User.query.filter_by(username=username).first():
            flash('Username already taken', 'error')
            return redirect(url_for('signup'))
        # Create new user
        user = User(username=username, email=email)
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        flash('Account created! Please log in.', 'success')
        return redirect(url_for('login'))
    return render_template('signup.html')

@app.route('/logout')
@login_required
def logout():
    logout_user()
    flash('You have been logged out.', 'info')
    return redirect(url_for('login'))
# -------------------------------------------

# ---------- Protected Main App ----------
@app.route('/')
@login_required
def index():
    # Load user's chat history from database
    history = ChatHistory.query.filter_by(user_id=current_user.id).order_by(ChatHistory.timestamp.desc()).all()
    return render_template('index.html', history=history)
# -----------------------------------------

# ---------- API Endpoints (modified to store per user) ----------
@app.route('/upload-pdf', methods=['POST'])
@login_required
def upload_pdf():
    try:
        if 'pdf_file' not in request.files:
            return jsonify({'error': 'No file part'}), 400
        file = request.files['pdf_file']
        if file.filename == '':
            return jsonify({'error': 'No file selected'}), 400
        if not file.filename.lower().endswith('.pdf'):
            return jsonify({'error': 'Not a PDF'}), 400

        filename = str(uuid.uuid4()) + '_' + secure_filename(file.filename)
        filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        file.save(filepath)

        extracted_text = extract_text_from_pdf(filepath)
        try:
            os.remove(filepath)
        except:
            pass

        if extracted_text and len(extracted_text.strip()) > 100:
            # Store in session (temporary per user) – but we'll also store in DB?
            # We'll keep notes_content in session for quick access, but it's per user session anyway.
            session['notes_content'] = extracted_text[:15000]

            # Save to chat history (system entry)
            entry = ChatHistory(
                user_id=current_user.id,
                type='system',
                content=f'📄 Uploaded: {file.filename}'
            )
            db.session.add(entry)
            db.session.commit()

            return jsonify({
                'success': True,
                'message': 'PDF processed',
                'text_preview': extracted_text[:500] + '...'
            })
        else:
            return jsonify({'error': 'Could not extract text (scanned PDF?)'}), 400
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/summarize-notes', methods=['POST'])
@login_required
def summarize_notes():
    notes = session.get('notes_content', '')
    if not notes:
        return jsonify({'error': 'No notes uploaded'}), 400
    prompt = "Summarize the notes in clear bullet points using •, focusing on key concepts."
    summary = get_gemini_response(prompt, notes)
    # Save to history
    entry = ChatHistory(
        user_id=current_user.id,
        type='summary',
        content=summary[:200] + '...'
    )
    db.session.add(entry)
    db.session.commit()
    return jsonify({'summary': summary})

@app.route('/topic-summary', methods=['POST'])
@login_required
def topic_summary():
    data = request.json
    topic = data.get('topic', '').strip()
    notes = session.get('notes_content', '')
    if not notes:
        return jsonify({'error': 'No notes uploaded'}), 400
    if not topic:
        return jsonify({'error': 'Enter topic'}), 400
    prompt = f"Extract and summarize only information related to '{topic}' from the notes. Use bullet points."
    summary = get_gemini_response(prompt, notes)
    entry = ChatHistory(
        user_id=current_user.id,
        type='topic',
        content=f"Topic: {topic}\n{summary[:200]}..."
    )
    db.session.add(entry)
    db.session.commit()
    return jsonify({'summary': summary})

@app.route('/generate-questions', methods=['POST'])
@login_required
def generate_questions():
    notes = session.get('notes_content', '')
    if not notes:
        return jsonify({'error': 'No notes uploaded'}), 400
    prompt = "Generate 5 exam-style questions from the notes, mixing conceptual, application, analytical, and compare/contrast. Indicate marks (2,5,10)."
    questions = get_gemini_response(prompt, notes)
    return jsonify({'questions': questions})

@app.route('/generate-answer', methods=['POST'])
@login_required
def generate_answer():
    data = request.json
    question = data.get('question', '').strip()
    marks = int(data.get('marks', 5))
    notes = session.get('notes_content', '')
    if not notes:
        return jsonify({'error': 'No notes uploaded'}), 400
    if not question:
        return jsonify({'error': 'Enter question'}), 400

    guidelines = {
        2: "Concise answer in 2-3 sentences.",
        5: "Detailed answer with 4-6 key points, examples.",
        10: "Comprehensive answer with 8-12 points, explanations, examples."
    }
    instruction = guidelines.get(marks, guidelines[5])
    prompt = f"Question: {question}\nMarks: {marks}\n{instruction}\nBase answer strictly on notes."
    answer = get_gemini_response(prompt, notes)

    # Save Q&A to history
    entry = ChatHistory(
        user_id=current_user.id,
        type='qa',
        question=question,
        answer=answer[:200] + '...'  # store preview
    )
    db.session.add(entry)
    db.session.commit()
    return jsonify({'answer': answer})

@app.route('/generate-quiz', methods=['POST'])
@login_required
def generate_quiz():
    notes = session.get('notes_content', '')
    if not notes:
        return jsonify({'error': 'No notes uploaded'}), 400
    prompt = "Generate 5 multiple-choice quiz questions from the notes. For each: question, four options (A,B,C,D), correct answer, brief explanation."
    quiz = get_gemini_response(prompt, notes)
    return jsonify({'quiz': quiz})

@app.route('/ask-question', methods=['POST'])
@login_required
def ask_question():
    data = request.json
    question = data.get('question', '').strip()
    notes = session.get('notes_content', '')
    if not notes:
        return jsonify({'error': 'No notes uploaded'}), 400
    if not question:
        return jsonify({'error': 'Enter question'}), 400
    prompt = f"Question: {question}\nAnswer based only on the notes. If not found, say so and suggest related topics."
    answer = get_gemini_response(prompt, notes)

    # Save Q&A
    entry = ChatHistory(
        user_id=current_user.id,
        type='qa',
        question=question,
        answer=answer[:200] + '...'
    )
    db.session.add(entry)
    db.session.commit()
    return jsonify({'answer': answer})

@app.route('/get-chat-history', methods=['GET'])
@login_required
def get_chat_history():
    history = ChatHistory.query.filter_by(user_id=current_user.id).order_by(ChatHistory.timestamp.desc()).all()
    history_list = []
    for h in history:
        if h.type == 'qa':
            content = f"Q: {h.question} ... A: {h.answer}"
        else:
            content = h.content
        history_list.append({
            'timestamp': h.timestamp.strftime('%Y-%m-%d %H:%M:%S'),
            'type': h.type,
            'content': content
        })
    return jsonify({'history': history_list})

@app.route('/clear-history', methods=['POST'])
@login_required
def clear_history():
    ChatHistory.query.filter_by(user_id=current_user.id).delete()
    db.session.commit()
    return jsonify({'success': True})

@app.route('/check-notes', methods=['GET'])
@login_required
def check_notes():
    has_notes = bool(session.get('notes_content', ''))
    return jsonify({'has_notes': has_notes})

# ------------------------------------------------------------

if __name__ == '__main__':
    print("\n" + "="*50)
    print("🚀 Smart Study Assistant Started Successfully!")
    print("="*50)
    print("📚 Access at: http://127.0.0.1:5000")
    print("="*50 + "\n")
    app.run(debug=True, host='0.0.0.0', port=5000)