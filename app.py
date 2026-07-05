import sys
from flask import Flask, render_template, request, redirect, url_for, session, flash
import sqlite3
from werkzeug.security import generate_password_hash, check_password_hash
from flask_wtf.csrf import CSRFProtect
import os

app = Flask(__name__)
app.secret_key = 'some_very_secret_key_123'
csrf = CSRFProtect(app)

# Налаштування сесії
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
app.config['SESSION_COOKIE_SECURE'] = False

# --- ПІДКЛЮЧЕННЯ ДО БАЗИ ДАННИХ ---

def get_db_connection():
    """База даних завжди береться строго з папки, де лежить цей app.py"""
    base_dir = os.path.dirname(os.path.abspath(__file__))
    db_path = os.path.join(base_dir, 'restaurant.db')
    
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn

# --- ІНІЦІАЛІЗАЦІЯ БАЗИ ---

def init_db():
    base_dir = os.path.dirname(os.path.abspath(__file__))
    db_path = os.path.join(base_dir, 'restaurant.db')
    
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    
    # Создаем таблицы, ТОЛЬКО если их нет
    cursor.execute('''CREATE TABLE IF NOT EXISTS menu (
                        id INTEGER PRIMARY KEY AUTOINCREMENT, 
                        name TEXT NOT NULL, 
                        description TEXT, 
                        price REAL NOT NULL, 
                        category TEXT, 
                        image TEXT,
                        cooking_time TEXT,
                        weight TEXT,
                        calories TEXT)''')
                        
    cursor.execute('''CREATE TABLE IF NOT EXISTS users (
                        id INTEGER PRIMARY KEY AUTOINCREMENT, 
                        username TEXT NOT NULL UNIQUE, 
                        password TEXT NOT NULL)''')
                        
    cursor.execute('''CREATE TABLE IF NOT EXISTS bookings (
                        id INTEGER PRIMARY KEY AUTOINCREMENT, 
                        username TEXT NOT NULL, 
                        table_number INTEGER NOT NULL, 
                        booking_date TEXT NOT NULL, 
                        booking_time TEXT NOT NULL, 
                        guests INTEGER NOT NULL)''')
    
    cursor.execute('''CREATE TABLE IF NOT EXISTS admins (
                        username TEXT PRIMARY KEY)''')
    
    cursor.execute("SELECT COUNT(*) FROM menu")
    if cursor.fetchone()[0] == 0:
        dishes = [
            ('Піца Маргарита', 'Томати, моцарела, італійські трави', 180.0, 'Піца', 'pizza.jpg', '15', '400', '750'),
            ('Бургер Класик', 'Яловича котлета, чедер, маринована цибуля', 195.0, 'Бургери', 'burger.jpg', '20', '350', '850')
        ]
        cursor.executemany("INSERT INTO menu (name, description, price, category, image, cooking_time, weight, calories) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", dishes)
    
    conn.commit()
    conn.close()

# --- МАРШРУТИ АВТОРИЗАЦІЇ ---

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        
        conn = get_db_connection()
        existing_user = conn.execute('SELECT * FROM users WHERE username = ?', (username,)).fetchone()
        
        if existing_user:
            conn.close()
            flash("Це ім'я вже зайняте! Спробуй інше.")
            return redirect(url_for('register'))
            
        hashed_pw = generate_password_hash(password)
        try:
            conn.execute('INSERT INTO users (username, password) VALUES (?, ?)', (username, hashed_pw))
            conn.commit()
            conn.close()
            flash('Реєстрація успішна! Тепер увійдіть.')
            return redirect(url_for('login'))
        except sqlite3.IntegrityError:
            conn.close()
            flash("Помилка бази даних!")
            return redirect(url_for('register'))
            
    return render_template('register.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        
        conn = get_db_connection()
        user = conn.execute('SELECT * FROM users WHERE username = ?', (username,)).fetchone()
        
        if user and check_password_hash(user['password'], password):
            session['username'] = username
            
            # Перевірка адміна з ігноруванням регістру букв (LOWER)
            is_admin = conn.execute('SELECT * FROM admins WHERE LOWER(username) = LOWER(?)', (username,)).fetchone()
            conn.close()
            
            if is_admin:
                session['is_admin'] = True  
            else:
                session['is_admin'] = False
            
            flash('Ви успішно увійшли!')
            return redirect(url_for('index'))
        else:
            if conn: conn.close()
            flash('Невірне ім\'я користувача або пароль')
            
    return render_template('login.html')

from werkzeug.utils import secure_filename

# Укажем серверу, куда сохранять картинки (в папку static проекта)
UPLOAD_FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'static')
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER

@app.route('/add_dish', methods=['POST'])
def add_dish():
    current_user = session.get('username')
    db = get_db_connection()
    is_admin = db.execute('SELECT * FROM admins WHERE LOWER(username) = LOWER(?)', (current_user,)).fetchone()
    
    if not is_admin:
        db.close()
        return "Доступ заборонено!", 403

    name = request.form['name']
    price = float(request.form['price'])
    description = request.form['description']
    category = request.form.get('category', 'Загальне')
    
    # Новые поля из формы
    cooking_time = request.form.get('cooking_time', '20')
    weight = request.form.get('weight', '300')
    calories = request.form.get('calories', '450')

    image_filename = None
    if 'image' in request.files:
        file = request.files['image']
        if file and file.filename != '':
            filename = secure_filename(file.filename)
            file.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
            image_filename = filename

    db.execute(
        'INSERT INTO menu (name, price, description, category, image, cooking_time, weight, calories) VALUES (?, ?, ?, ?, ?, ?, ?, ?)', 
        (name, price, description, category, image_filename, cooking_time, weight, calories)
    )
    db.commit()
    db.close()

    flash('Блюдо додано!')
    return redirect(url_for('admin_panel'))

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('index'))

# --- КОШИК, МЕНЮ ТА БРОНЮВАННЯ ---

@app.route('/')
def index():
    if 'username' not in session:
        return redirect(url_for('register'))
    
    conn = get_db_connection()
    items = conn.execute('SELECT * FROM menu').fetchall()
    conn.close()
    return render_template('index.html', items=items)

@app.route('/book', methods=['GET', 'POST'])
def book():
    if 'username' not in session:
        return redirect(url_for('login'))

    if request.method == 'POST':
        table = request.form['table_number']
        date = request.form['booking_date']
        time = request.form['booking_time']
        guests = request.form['guests']
        user = session.get('username', 'Гість')

        db = get_db_connection()
        db.execute('INSERT INTO bookings (username, table_number, booking_date, booking_time, guests) VALUES (?, ?, ?, ?, ?)',
                   (user, table, date, time, guests))
        db.commit()
        db.close()
        
        flash('Столик заброньовано!')
        return redirect(url_for('index'))
    return render_template('book.html')

@app.route('/dish/<int:dish_id>')
def dish_detail(dish_id):
    if 'username' not in session:
        return redirect(url_for('login'))
        
    conn = get_db_connection()
    # Ищем конкретное блюдо по его ID
    item = conn.execute('SELECT * FROM menu WHERE id = ?', (dish_id,)).fetchone()
    conn.close()
    
    if item is None:
        return "Страва не знайдена", 404
        
    return render_template('dish_detail.html', item=item)

@app.route('/cart')
def cart():
    if 'username' not in session:
        return redirect(url_for('login'))

    if 'cart' not in session or not session['cart']:
        return render_template('cart.html', items=[], total=0)
    
    conn = get_db_connection()
    cart_ids = session['cart']
    placeholders = ', '.join(['?'] * len(cart_ids))
    cart_items = conn.execute(f'SELECT * FROM menu WHERE id IN ({placeholders})', cart_ids).fetchall()
    conn.close()
    
    total = sum(item['price'] for item in cart_items)
    return render_template('cart.html', items=cart_items, total=total)

@app.route('/add_to_cart/<int:dish_id>', methods=['POST'])
def add_to_cart(dish_id):
    cart_list = session.get('cart', [])
    cart_list.append(dish_id)
    session['cart'] = cart_list
    flash('Додано в кошик!')
    return redirect(url_for('index'))

@app.route('/clear_cart', methods=['POST'])
def clear_cart():
    session.pop('cart', None)
    return redirect(url_for('cart'))

@app.route('/confirm_order', methods=['POST'])
def confirm_order():
    session.pop('cart', None)
    flash('Замовлення підтверджено!')
    return redirect(url_for('index'))

# --- ПАНЕЛЬ АДМІНІСТРАТОРА ---

@app.route('/admin')
def admin_panel():
    current_user = session.get('username')
    if not current_user:
        return "Доступ заборонено!", 403

    db = get_db_connection()
    is_admin = db.execute('SELECT * FROM admins WHERE LOWER(username) = LOWER(?)', (current_user,)).fetchone()
    
    if not is_admin:
        db.close()
        return "Доступ заборонено! Ви не є адміністратором.", 403

    menu = db.execute('SELECT * FROM menu').fetchall()
    bookings = db.execute('SELECT * FROM bookings').fetchall()
    db.close()
    return render_template('admin.html', menu=menu, bookings=bookings)

# --- БЕЗПЕЧНА ВИДАЧА АДМІНКИ ЧЕРЕЗ БРАУЗЕР ---

@app.route('/make_me_admin')
def make_me_admin():
    current_user = session.get('username')
    
    if not current_user:
        return "Помилка: Спочатку увійдіть на сайт!", 400
        
    try:
        conn = get_db_connection()
        conn.execute("INSERT OR IGNORE INTO admins (username) VALUES (?)", (current_user,))
        conn.commit()
        conn.close()
        
        # Явно даємо права в сесію та оновлюємо куки
        session['is_admin'] = True
        session.modified = True 
        
        flash("Ви успішно стали адміном!")
        return redirect(url_for('index'))
        
    except Exception as e:
        return f"Помилка бази даних: {e}", 500


@app.route('/delete_dish', methods=['POST'])
def delete_dish():
    current_user = session.get('username')
    db = get_db_connection()
    is_admin = db.execute('SELECT * FROM admins WHERE LOWER(username) = LOWER(?)', (current_user,)).fetchone()
    
    if not is_admin:
        db.close()
        return "Доступ заборонено!", 403

    dish_id = int(request.form['dish_id'])

    db.execute('DELETE FROM menu WHERE id = ?', (dish_id,))
    db.commit()
    db.close()

    flash('Блюдо видалено!')
    return redirect(url_for('admin_panel'))

@app.route('/debug_session')
def debug_session():
    return {
        "current_session_user": session.get('username'),
        "is_admin_in_session": session.get('is_admin'),
        "all_session_data": dict(session)
    }

@app.errorhandler(400)
def handle_csrf_error(e):
    return f"Помилка CSRF! Перевір токен.", 400

# --- СИСТЕМА КЕРУВАННЯ КОМАНДАМИ ---

if __name__ == '__main__':
    init_db()  # База завжди перевіряється при старті
    
    # Якщо ти ввів спеціальну команду в терміналі для видачі адмінки
    if len(sys.argv) > 1 and sys.argv[1] == '--add-admin':
        if len(sys.argv) > 2:
            admin_name = sys.argv[2]
            try:
                conn = get_db_connection()
                conn.execute("INSERT OR IGNORE INTO admins (username) VALUES (?)", (admin_name,))
                conn.commit()
                conn.close()
                print(f"\n✅ [УСПІХ] Користувач '{admin_name}' тепер офіційний адмін у базі restaurant.db!")
            except Exception as e:
                print(f"\n❌ [ПОМИЛКА БД] {e}")
        else:
            print("\n❌ Помилка: Вкажи нікнейм! Приклад: python app.py --add-admin admins")
        sys.exit(0)
        
    app.run(debug=True)