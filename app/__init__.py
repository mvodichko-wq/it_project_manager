import os
from flask import Flask
from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()

def create_app():
    # Отримуємо абсолютний шлях до поточної папки (app/)
    basedir = os.path.abspath(os.path.dirname(__file__))
    
    # Явно вказуємо шляхи до templates та static відносно папки app/
    app = Flask(
        __name__,
        template_folder=os.path.join(basedir, 'templates'),
        static_folder=os.path.join(basedir, 'static')
    )
    
    app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'dev-secret-key-12345')
    
    # Зберігаємо файл бази даних у папці instance/ в корені проєкту
    instance_dir = os.path.abspath(os.path.join(basedir, '../instance'))
    os.makedirs(instance_dir, exist_ok=True)
    app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///' + os.path.join(instance_dir, 'database.db')
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

    db.init_app(app)

    with app.app_context():
        # Імпортуємо моделі та маршрути всередині контексту
        from app import models, routes
        db.create_all()
        
        # Автоматичне створення адміністратора за замовчуванням (admin / 1234)
        admin_user = models.User.query.filter_by(username='admin').first()
        if not admin_user:
            admin_user = models.User(username='admin', role='admin')
            admin_user.set_password('1234')
            db.session.add(admin_user)
            db.session.commit()
            print("[INFO] Створено користувача за замовчуванням: admin / 1234")

    return app