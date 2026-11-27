from flask import render_template, request, redirect, url_for, flash, session
from flask import current_app as app
from datetime import datetime
from app import db
from app.models import User, Project, ProjectMember, ProjectStage, ChatMessage, GeminiLog
from app.gemini_service import get_project_recommendations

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
            session['user_id'] = user.id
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
    
    # Обробка створення нового проєкту
    if request.method == 'POST':
        title = request.form.get('title')
        description = request.form.get('description')
        start_date_str = request.form.get('start_date')
        end_date_str = request.form.get('end_date')

        if not title:
            flash('Назва проєкту є обов’язковою!', 'warning')
        else:
            try:
                start_date = datetime.strptime(start_date_str, '%Y-%m-%d').date() if start_date_str else None
                end_date = datetime.strptime(end_date_str, '%Y-%m-%d').date() if end_date_str else None
            except ValueError:
                start_date, end_date = None, None

            new_project = Project(
                title=title,
                description=description,
                start_date=start_date,
                end_date=end_date,
                created_by=session['user_id']
            )
            db.session.add(new_project)
            db.session.commit()
            
            # Автоматично додаємо творця проєкту як учасника з роллю Project Manager
            member = ProjectMember(
                project_id=new_project.id,
                user_id=session['user_id'],
                role_in_project='Project Manager'
            )
            db.session.add(member)
            db.session.commit()

            flash(f'Проєкт "{title}" успішно створено!', 'success')
            return redirect(url_for('dashboard'))

    projects = Project.query.all()
    return render_template('main.html', projects=projects)


@app.route('/project/<int:project_id>', methods=['GET'])
def project_detail(project_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    project = Project.query.get_or_404(project_id)
    users = User.query.all()
    latest_gemini_log = GeminiLog.query.filter_by(project_id=project.id).order_by(GeminiLog.timestamp.desc()).first()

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
        try:
            deadline = datetime.strptime(deadline_str, '%Y-%m-%d').date()
            new_stage = ProjectStage(
                project_id=project.id,
                title=stage_title,
                description=stage_desc,
                deadline=deadline,
                responsible_id=int(responsible_id) if responsible_id else None,
                status='Не розпочато'
            )
            db.session.add(new_stage)
            db.session.commit()
            flash('Етап успішно додано до проєкту!', 'success')
        except ValueError:
            flash('Некоректний формат дати дедлайну!', 'danger')
    else:
        flash('Назва етапу та дедлайн є обов’язковими!', 'warning')

    return redirect(url_for('project_detail', project_id=project.id))


@app.route('/project/<int:project_id>/send_message', methods=['POST'])
def send_message(project_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    project = Project.query.get_or_404(project_id)
    msg_text = request.form.get('message_text')
    
    if msg_text:
        new_msg = ChatMessage(
            project_id=project.id,
            user_id=session['user_id'],
            message=msg_text
        )
        db.session.add(new_msg)
        db.session.commit()

    return redirect(url_for('project_detail', project_id=project.id))


@app.route('/project/<int:project_id>/ask_gemini', methods=['POST'])
def ask_gemini(project_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    project = Project.query.get_or_404(project_id)
    
    # Отримуємо рекомендації від сервісу Gemini
    recommendation = get_project_recommendations(project.title, project.description, project.stages)
    
    # Зберігаємо результат у базу даних
    new_log = GeminiLog(
        project_id=project.id,
        prompt_text="Запит аналізу ризиків та етапів життєвого циклу проєкту",
        response_text=recommendation
    )
    db.session.add(new_log)
    db.session.commit()
    
    flash('Аналіз від Gemini успішно оновлено!', 'success')
    return redirect(url_for('project_detail', project_id=project.id))


@app.route('/add_user', methods=['GET', 'POST'])
def add_user():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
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
            flash(f'Користувача {username} успішно додано до системи!', 'success')
            return redirect(url_for('dashboard'))

    return render_template('add_user.html')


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