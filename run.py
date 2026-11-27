import os
import time
import requests
from datetime import datetime, date
from flask import Flask, render_template, request, redirect, url_for, flash, session
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash

# Завантаження змінних середовища з файлу .env (ключ Gemini API тощо)
try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(os.path.abspath(os.path.dirname(__file__)), '.env'))
except ImportError:
    pass

# -----------------------------------------------------------------------------
# Ініціалізація Flask додатка з явними шляхами до шаблонів та статики
# -----------------------------------------------------------------------------
basedir = os.path.abspath(os.path.dirname(__file__))

app = Flask(
    __name__,
    template_folder=os.path.join(basedir, 'app', 'templates'),
    static_folder=os.path.join(basedir, 'app', 'static')
)

app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'dev-secret-key-12345')

instance_dir = os.path.join(basedir, 'instance')
os.makedirs(instance_dir, exist_ok=True)
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///' + os.path.join(instance_dir, 'database.db')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)

# -----------------------------------------------------------------------------
# Моделі бази даних (Database Models з розширеними іменами первинних ключів)
# -----------------------------------------------------------------------------

class User(db.Model):
    __tablename__ = 'users'
    user_id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(200), nullable=False)
    role = db.Column(db.String(20), default='user')

    created_projects = db.relationship('Project', backref='creator', lazy=True)
    assigned_stages = db.relationship('ProjectStage', backref='responsible', lazy=True)
    messages = db.relationship('ChatMessage', backref='author', lazy=True)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password, method="pbkdf2:sha256")

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


class Project(db.Model):
    __tablename__ = 'projects'
    project_id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(150), nullable=False)
    description = db.Column(db.Text)
    start_date = db.Column(db.Date)
    end_date = db.Column(db.Date)
    created_by = db.Column(db.Integer, db.ForeignKey('users.user_id'))

    stages = db.relationship('ProjectStage', backref='project', cascade='all, delete-orphan', lazy=True)
    messages = db.relationship('ChatMessage', backref='project', cascade='all, delete-orphan', lazy=True)
    gemini_logs = db.relationship('GeminiLog', backref='project', cascade='all, delete-orphan', lazy=True)


class ProjectStage(db.Model):
    __tablename__ = 'project_stages'
    stage_id = db.Column(db.Integer, primary_key=True)
    project_id = db.Column(db.Integer, db.ForeignKey('projects.project_id'), nullable=False)
    title = db.Column(db.String(150), nullable=False)
    description = db.Column(db.Text)
    deadline = db.Column(db.Date, nullable=False)
    responsible_id = db.Column(db.Integer, db.ForeignKey('users.user_id'), nullable=True)
    status = db.Column(db.String(30), default='Не розпочато')


class ChatMessage(db.Model):
    __tablename__ = 'chat_messages'
    message_id = db.Column(db.Integer, primary_key=True)
    project_id = db.Column(db.Integer, db.ForeignKey('projects.project_id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.user_id'), nullable=False)
    message = db.Column(db.Text, nullable=False)
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)


class GeminiLog(db.Model):
    __tablename__ = 'gemini_logs'
    log_id = db.Column(db.Integer, primary_key=True)
    project_id = db.Column(db.Integer, db.ForeignKey('projects.project_id'), nullable=False)
    prompt_text = db.Column(db.Text, nullable=False)
    response_text = db.Column(db.Text, nullable=False)
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)


# -----------------------------------------------------------------------------
# Створення початкових даних (Авто-створення admin:1234)
# -----------------------------------------------------------------------------

def init_db():
    with app.app_context():
        db.create_all()
        admin_user = User.query.filter_by(username='admin').first()
        if not admin_user:
            admin_user = User(username='admin', role='admin')
            admin_user.set_password('1234')
            db.session.add(admin_user)
            db.session.commit()
            print("[INFO] Створено користувача за замовчуванням: admin / 1234")


# -----------------------------------------------------------------------------
# Інтеграція Gemini API з урахуванням поточної дати
# -----------------------------------------------------------------------------

def get_gemini_recommendation(project):
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        return ("❌ Помилка: не задано ключ Gemini API. Створіть у каталозі проєкту файл .env "
                "з рядком GEMINI_API_KEY=ваш_ключ (див. інструкцію з розгортання).")
    
    today_str = datetime.now().strftime('%Y-%m-%d')
    
    stages_info = ""
    if project.stages:
        for i, stage in enumerate(project.stages, 1):
            resp_name = stage.responsible.username if stage.responsible else 'Не призначено'
            stages_info += f"{i}. {stage.title} (Дедлайн: {stage.deadline}, Відповідальний: {resp_name}, Поточний статус: {stage.status})\n"
    else:
        stages_info = "Етапи поки не додано."

    prompt = f"""
Ти — експерт з управління ІТ-проєктами.
Сьогоднішня дата: {today_str}

Проаналізуй поточний стан проєкту "{project.title}":
Опис: {project.description or 'Не вказано'}
Планові дати проєкту: з {project.start_date or 'Н/Д'} по {project.end_date or 'Н/Д'}

Етапи та їх поточні статуси:
{stages_info}

КРИТИЧНО ВАЖЛИВІ ПРАВИЛА АНАЛІЗУ:
1. Якщо дедлайн етапу пізніший за сьогоднішню дату ({today_str}) і статус "В процесі" або "Не розпочато" — це НОРМАЛЬНИЙ перебіг робіт, а НЕ зрив термінів.
2. Зривом термінів або реальним ризиком вважати ТІЛЬКИ ті етапи, де:
   - Статус явно вказано як "Зрив термінів";
   - Дедлайн етапу ВЖЕ МИНУВ відносно сьогоднішньої дати ({today_str}), але статус все ще "Не розпочато" або "В процесі".

Надай короткий, об'єктивний аналіз стану проєкту та 3 конкретні рекомендації щодо управління ризиками.
"""

    # Моделі у порядку спроб (основна та резервні)
    models = ["gemini-3.1-flash-lite", "gemini-3.8-flash", "gemini-3.6-flash"]

    headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": api_key
    }

    def build_payload(short_thinking):
        payload = {"contents": [{"parts": [{"text": prompt}]}]}
        if short_thinking:
            # Короткий режим міркувань: відповідь за кілька секунд замість хвилини
            payload["generationConfig"] = {"thinkingConfig": {"thinkingLevel": "low"}}
        return payload

    errors = []
    for model_name in models:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent"
        short_thinking = True
        for attempt in range(3):
            try:
                # 10 с на з'єднання, до 60 с на формування відповіді моделлю
                response = requests.post(url, headers=headers, json=build_payload(short_thinking), timeout=(10, 60))
            except requests.exceptions.Timeout:
                errors.append(f"{model_name}: тайм-аут")
                break
            except requests.exceptions.RequestException as e:
                return f"❌ Помилка підключення до ШІ: {str(e)}"

            try:
                res_data = response.json()
            except ValueError:
                errors.append(f"{model_name}: некоректна відповідь ({response.status_code})")
                break

            if response.status_code == 200:
                try:
                    return res_data['candidates'][0]['content']['parts'][0]['text']
                except (KeyError, IndexError):
                    errors.append(f"{model_name}: порожня відповідь")
                    break

            err_msg = res_data.get('error', {}).get('message', str(res_data))

            # Модель не підтримує налаштування міркувань - повторюємо без нього
            if response.status_code == 400 and 'thinking' in err_msg.lower() and short_thinking:
                short_thinking = False
                continue
            # Модель тимчасово перевантажена - коротка пауза та ще одна спроба
            if response.status_code in (429, 500, 503) and attempt < 2:
                time.sleep(2)
                continue
            # Недійсний ключ або немає доступу - інші моделі не допоможуть
            if response.status_code in (401, 403):
                return f"❌ Помилка Google API ({response.status_code}): {err_msg}"

            errors.append(f"{model_name}: {response.status_code} {err_msg}")
            break

    return "❌ Не вдалося отримати аналіз від Gemini. " + " | ".join(errors)


# -----------------------------------------------------------------------------
# Маршрути (Routes)
# -----------------------------------------------------------------------------

@app.route('/')
def index():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    return redirect(url_for('dashboard'))


@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        
        user = User.query.filter_by(username=username).first()
        if user and user.check_password(password):
            session['user_id'] = user.user_id
            session['username'] = user.username
            session['role'] = user.role
            return redirect(url_for('dashboard'))
        else:
            flash('Невірний логін або пароль!', 'danger')
            
    return render_template('login.html')


@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))


@app.route('/dashboard', methods=['GET', 'POST'])
def dashboard():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    if request.method == 'POST':
        title = request.form.get('title')
        description = request.form.get('description')
        start_date_str = request.form.get('start_date')
        end_date_str = request.form.get('end_date')

        if title:
            start_date = datetime.strptime(start_date_str, '%Y-%m-%d').date() if start_date_str else None
            end_date = datetime.strptime(end_date_str, '%Y-%m-%d').date() if end_date_str else None

            new_project = Project(
                title=title,
                description=description,
                start_date=start_date,
                end_date=end_date,
                created_by=session['user_id']
            )
            db.session.add(new_project)
            db.session.commit()
            flash(f'Проєкт "{title}" успішно створено!', 'success')
            return redirect(url_for('dashboard'))

    projects = Project.query.all()
    
    # Пошук прострочених етапів для сповіщень на головній сторінці
    today = date.today()
    overdue_stages = ProjectStage.query.filter(
        ProjectStage.deadline < today,
        ProjectStage.status != 'Виконано'
    ).all()

    return render_template('main.html', projects=projects, overdue_stages=overdue_stages)


@app.route('/project/<int:project_id>')
def project_detail(project_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    project = Project.query.get_or_404(project_id)
    users = User.query.all()
    latest_gemini_log = GeminiLog.query.filter_by(project_id=project.project_id).order_by(GeminiLog.timestamp.desc()).first()
    
    return render_template('project.html', project=project, users=users, latest_gemini_log=latest_gemini_log)


@app.route('/project/<int:project_id>/add_stage', methods=['POST'])
def add_stage(project_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    project = Project.query.get_or_404(project_id)
    stage_title = request.form.get('stage_title')
    stage_desc = request.form.get('stage_desc')
    deadline_str = request.form.get('deadline')
    responsible_id = request.form.get('responsible_id')

    if stage_title and deadline_str:
        deadline = datetime.strptime(deadline_str, '%Y-%m-%d').date()
        new_stage = ProjectStage(
            project_id=project.project_id,
            title=stage_title,
            description=stage_desc,
            deadline=deadline,
            responsible_id=int(responsible_id) if responsible_id else None
        )
        db.session.add(new_stage)
        db.session.commit()
        flash('Етап додано!', 'success')

    return redirect(url_for('project_detail', project_id=project.project_id))


@app.route('/stage/<int:stage_id>/update_status', methods=['POST'])
def update_stage_status(stage_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    stage = ProjectStage.query.get_or_404(stage_id)
    new_status = request.form.get('status')
    
    if new_status:
        stage.status = new_status
        db.session.commit()
        flash(f'Статус етапу "{stage.title}" оновлено: {new_status}', 'success')
        
    return redirect(url_for('project_detail', project_id=stage.project_id))


@app.route('/stage/<int:stage_id>/edit', methods=['POST'])
def edit_stage(stage_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    stage = ProjectStage.query.get_or_404(stage_id)
    
    new_deadline_str = request.form.get('deadline')
    new_resp_id = request.form.get('responsible_id')
    
    if new_deadline_str:
        stage.deadline = datetime.strptime(new_deadline_str, '%Y-%m-%d').date()
    if new_resp_id is not None:
        stage.responsible_id = int(new_resp_id) if new_resp_id != '0' else None
        
    db.session.commit()
    flash(f'Термін/відповідального етапу "{stage.title}" успішно змінено!', 'success')
    
    return redirect(url_for('project_detail', project_id=stage.project_id))


@app.route('/project/<int:project_id>/send_message', methods=['POST'])
def send_message(project_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    project = Project.query.get_or_404(project_id)
    msg_text = request.form.get('message_text')
    
    if msg_text:
        new_msg = ChatMessage(project_id=project.project_id, user_id=session['user_id'], message=msg_text)
        db.session.add(new_msg)
        db.session.commit()

    return redirect(url_for('project_detail', project_id=project.project_id))


# --- МАРШРУТИ ДЛЯ ДИНАМІЧНОГО ЧАТУ (AJAX) ---

@app.route('/project/<int:project_id>/get_messages')
def get_messages(project_id):
    if 'user_id' not in session:
        return {'error': 'Unauthorized'}, 401
    
    project = Project.query.get_or_404(project_id)
    messages_data = []
    for msg in project.messages:
        messages_data.append({
            'username': msg.author.username,
            'message': msg.message,
            'timestamp': msg.timestamp.strftime('%H:%M | %d.%m')
        })
    return {'messages': messages_data}


@app.route('/project/<int:project_id>/send_message_ajax', methods=['POST'])
def send_message_ajax(project_id):
    if 'user_id' not in session:
        return {'error': 'Unauthorized'}, 401
    
    data = request.get_json()
    msg_text = data.get('message')
    
    if msg_text:
        new_msg = ChatMessage(project_id=project_id, user_id=session['user_id'], message=msg_text)
        db.session.add(new_msg)
        db.session.commit()
        return {'success': True}
    return {'success': False, 'error': 'Empty message'}

# -----------------------------------------------------------------------------


@app.route('/project/<int:project_id>/ask_gemini', methods=['POST'])
def ask_gemini(project_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    project = Project.query.get_or_404(project_id)
    recommendation = get_gemini_recommendation(project)
    
    new_log = GeminiLog(
        project_id=project.project_id,
        prompt_text="Запит аналізу проєкту",
        response_text=recommendation
    )
    db.session.add(new_log)
    db.session.commit()
    
    if recommendation.startswith('❌'):
        flash('Не вдалося отримати аналіз Gemini. Деталі наведено в блоці ШІ-Аналітик.', 'danger')
    else:
        flash('Аналіз Gemini оновлено!', 'success')
    return redirect(url_for('project_detail', project_id=project.project_id))


@app.route('/add_user', methods=['GET', 'POST'])
def add_user():
    if 'user_id' not in session or session.get('role') != 'admin':
        flash('Доступ заборонено! Потрібні права адміністратора.', 'danger')
        return redirect(url_for('dashboard'))
    
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        role = request.form.get('role', 'user')

        if User.query.filter_by(username=username).first():
            flash('Користувач з таким логіном вже існує!', 'warning')
        else:
            new_user = User(username=username, role=role)
            new_user.set_password(password)
            db.session.add(new_user)
            db.session.commit()
            flash(f'Користувача {username} успішно додано!', 'success')
            return redirect(url_for('admin_users'))

    return render_template('add_user.html')


@app.route('/admin/users')
def admin_users():
    if 'user_id' not in session or session.get('role') != 'admin':
        flash('Доступ заборонено!', 'danger')
        return redirect(url_for('dashboard'))
    
    users = User.query.all()
    return render_template('admin_users.html', users=users)


@app.route('/user/<int:user_id>/delete', methods=['POST'])
def delete_user(user_id):
    if 'user_id' not in session or session.get('role') != 'admin':
        flash('Доступ заборонено!', 'danger')
        return redirect(url_for('dashboard'))
    
    user_to_delete = User.query.get_or_404(user_id)
    
    if user_to_delete.user_id == session.get('user_id'):
        flash('Неможливо видалити власний активний акаунт адміністратора!', 'danger')
        return redirect(url_for('admin_users'))
        
    db.session.delete(user_to_delete)
    db.session.commit()
    flash(f'Користувача "{user_to_delete.username}" успішно видалено!', 'success')
    return redirect(url_for('admin_users'))


@app.route('/help')
def help_page():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    return render_template('help.html')


@app.route('/about')
def about_page():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    return render_template('about.html')


# -----------------------------------------------------------------------------
# Точка запуску
# -----------------------------------------------------------------------------

if __name__ == '__main__':
    init_db()
    # Порт можна змінити змінною середовища PORT (наприклад, на macOS, де порт 5000 займає AirPlay)
    app.run(debug=True, port=int(os.environ.get("PORT", 5000)))