from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify
from flask_socketio import SocketIO, emit, join_room, leave_room
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
import sqlite3
import os
from datetime import datetime
import json

app = Flask(__name__)
app.config['SECRET_KEY'] = 'your-secret-key-here'
app.config['UPLOAD_FOLDER'] = 'static/uploads'
socketio = SocketIO(app, cors_allowed_origins="*", async_mode='threading')

# Ensure upload directory exists
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

def init_db():
    conn = sqlite3.connect('db.sqlite3')
    c = conn.cursor()
    
    # Users table
    c.execute('''CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE NOT NULL,
        password_hash TEXT NOT NULL,
        bio TEXT DEFAULT '',
        skills TEXT DEFAULT '',
        social_links TEXT DEFAULT '',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )''')
    
    # Projects table
    c.execute('''CREATE TABLE IF NOT EXISTS projects (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL,
        purpose TEXT NOT NULL,
        problem_statement TEXT NOT NULL,
        domain TEXT NOT NULL,
        skills_required TEXT NOT NULL,
        skills_have TEXT NOT NULL,
        creator_id INTEGER NOT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (creator_id) REFERENCES users (id)
    )''')
    
    # Join requests table
    c.execute('''CREATE TABLE IF NOT EXISTS join_requests (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        project_id INTEGER NOT NULL,
        user_id INTEGER NOT NULL,
        status TEXT DEFAULT 'pending',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (project_id) REFERENCES projects (id),
        FOREIGN KEY (user_id) REFERENCES users (id)
    )''')
    
    # Collaboration rooms table
    c.execute('''CREATE TABLE IF NOT EXISTS collab_rooms (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        project_id INTEGER NOT NULL,
        user1_id INTEGER NOT NULL,
        user2_id INTEGER NOT NULL,
        notes TEXT DEFAULT '',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (project_id) REFERENCES projects (id),
        FOREIGN KEY (user1_id) REFERENCES users (id),
        FOREIGN KEY (user2_id) REFERENCES users (id)
    )''')
    
    conn.commit()
    conn.close()

@app.route('/')
def index():
    if 'user_id' in session:
        return redirect(url_for('dashboard'))
    return redirect(url_for('login'))

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        
        conn = sqlite3.connect('db.sqlite3')
        c = conn.cursor()
        c.execute('SELECT id, password_hash FROM users WHERE username = ?', (username,))
        user = c.fetchone()
        conn.close()
        
        if user and check_password_hash(user[1], password):
            session['user_id'] = user[0]
            session['username'] = username
            return redirect(url_for('dashboard'))
        else:
            flash('Invalid username or password')
    
    return render_template('login.html')

@app.route('/signup', methods=['GET', 'POST'])
def signup():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        bio = request.form.get('bio', '')
        skills = request.form.get('skills', '')
        social_links = request.form.get('social_links', '')
        
        conn = sqlite3.connect('db.sqlite3')
        c = conn.cursor()
        
        # Check if username exists
        c.execute('SELECT id FROM users WHERE username = ?', (username,))
        if c.fetchone():
            flash('Username already exists')
            conn.close()
            return render_template('signup.html')
        
        # Create new user
        password_hash = generate_password_hash(password)
        c.execute('INSERT INTO users (username, password_hash, bio, skills, social_links) VALUES (?, ?, ?, ?, ?)',
                 (username, password_hash, bio, skills, social_links))
        conn.commit()
        
        user_id = c.lastrowid
        conn.close()
        
        session['user_id'] = user_id
        session['username'] = username
        return redirect(url_for('dashboard'))
    
    return render_template('signup.html')

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))

@app.route('/dashboard')
def dashboard():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    conn = sqlite3.connect('db.sqlite3')
    c = conn.cursor()
    
    # Get user's projects
    c.execute('SELECT * FROM projects WHERE creator_id = ? ORDER BY created_at DESC', (session['user_id'],))
    my_projects = c.fetchall()
    
    # Get joined projects (accepted join requests)
    c.execute('''SELECT p.* FROM projects p 
                 JOIN collab_rooms cr ON p.id = cr.project_id 
                 WHERE (cr.user1_id = ? OR cr.user2_id = ?) AND cr.user1_id != cr.user2_id''', 
              (session['user_id'], session['user_id']))
    joined_projects = c.fetchall()
    
    # Get collaboration rooms
    c.execute('''SELECT cr.*, p.title FROM collab_rooms cr 
                 JOIN projects p ON cr.project_id = p.id 
                 WHERE cr.user1_id = ? OR cr.user2_id = ?''', 
              (session['user_id'], session['user_id']))
    collab_rooms = c.fetchall()
    
    conn.close()
    
    return render_template('dashboard.html', my_projects=my_projects, 
                         joined_projects=joined_projects, collab_rooms=collab_rooms)

@app.route('/explore')
def explore():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    domain_filter = request.args.get('domain', '')
    skills_filter = request.args.get('skills', '')
    search_query = request.args.get('search', '')
    
    conn = sqlite3.connect('db.sqlite3')
    c = conn.cursor()
    
    query = '''SELECT p.*, u.username FROM projects p 
               JOIN users u ON p.creator_id = u.id 
               WHERE p.creator_id != ?'''
    params = [session['user_id']]
    
    if domain_filter:
        query += ' AND p.domain LIKE ?'
        params.append(f'%{domain_filter}%')
    
    if skills_filter:
        query += ' AND (p.skills_required LIKE ? OR p.skills_have LIKE ?)'
        params.extend([f'%{skills_filter}%', f'%{skills_filter}%'])
    
    if search_query:
        query += ' AND (p.title LIKE ? OR p.purpose LIKE ? OR p.problem_statement LIKE ?)'
        params.extend([f'%{search_query}%', f'%{search_query}%', f'%{search_query}%'])
    
    query += ' ORDER BY p.created_at DESC'
    
    c.execute(query, params)
    projects = c.fetchall()
    conn.close()
    
    return render_template('explore.html', projects=projects)

@app.route('/create_project', methods=['GET', 'POST'])
def create_project():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    if request.method == 'POST':
        title = request.form['title']
        purpose = request.form['purpose']
        problem_statement = request.form['problem_statement']
        domain = request.form['domain']
        skills_required = request.form['skills_required']
        skills_have = request.form['skills_have']
        
        conn = sqlite3.connect('db.sqlite3')
        c = conn.cursor()
        c.execute('''INSERT INTO projects (title, purpose, problem_statement, domain, 
                     skills_required, skills_have, creator_id) 
                     VALUES (?, ?, ?, ?, ?, ?, ?)''',
                 (title, purpose, problem_statement, domain, skills_required, skills_have, session['user_id']))
        conn.commit()
        conn.close()
        
        flash('Project created successfully!')
        return redirect(url_for('dashboard'))
    
    return render_template('create_project.html')

@app.route('/edit_project/<int:project_id>', methods=['GET', 'POST'])
def edit_project(project_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    conn = sqlite3.connect('db.sqlite3')
    c = conn.cursor()
    
    if request.method == 'POST':
        title = request.form['title']
        purpose = request.form['purpose']
        problem_statement = request.form['problem_statement']
        domain = request.form['domain']
        skills_required = request.form['skills_required']
        skills_have = request.form['skills_have']
        
        c.execute('''UPDATE projects SET title=?, purpose=?, problem_statement=?, 
                     domain=?, skills_required=?, skills_have=? 
                     WHERE id=? AND creator_id=?''',
                 (title, purpose, problem_statement, domain, skills_required, skills_have, 
                  project_id, session['user_id']))
        conn.commit()
        conn.close()
        
        flash('Project updated successfully!')
        return redirect(url_for('dashboard'))
    
    c.execute('SELECT * FROM projects WHERE id=? AND creator_id=?', (project_id, session['user_id']))
    project = c.fetchone()
    conn.close()
    
    if not project:
        flash('Project not found')
        return redirect(url_for('dashboard'))
    
    return render_template('edit_project.html', project=project)

@app.route('/delete_project/<int:project_id>')
def delete_project(project_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    conn = sqlite3.connect('db.sqlite3')
    c = conn.cursor()
    c.execute('DELETE FROM projects WHERE id=? AND creator_id=?', (project_id, session['user_id']))
    conn.commit()
    conn.close()
    
    flash('Project deleted successfully!')
    return redirect(url_for('dashboard'))

@app.route('/send_join_request/<int:project_id>')
def send_join_request(project_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    conn = sqlite3.connect('db.sqlite3')
    c = conn.cursor()
    
    # Check if request already exists
    c.execute('SELECT id FROM join_requests WHERE project_id=? AND user_id=?', 
              (project_id, session['user_id']))
    if c.fetchone():
        flash('Join request already sent!')
        conn.close()
        return redirect(url_for('explore'))
    
    c.execute('INSERT INTO join_requests (project_id, user_id) VALUES (?, ?)',
              (project_id, session['user_id']))
    conn.commit()
    conn.close()
    
    flash('Join request sent!')
    return redirect(url_for('explore'))

@app.route('/join_requests')
def join_requests():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    conn = sqlite3.connect('db.sqlite3')
    c = conn.cursor()
    c.execute('''SELECT jr.*, p.title, u.username FROM join_requests jr
                 JOIN projects p ON jr.project_id = p.id
                 JOIN users u ON jr.user_id = u.id
                 WHERE p.creator_id = ? AND jr.status = 'pending'
                 ORDER BY jr.created_at DESC''', (session['user_id'],))
    requests = c.fetchall()
    conn.close()
    
    return render_template('join_requests.html', requests=requests)

@app.route('/handle_join_request/<int:request_id>/<action>')
def handle_join_request(request_id, action):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    conn = sqlite3.connect('db.sqlite3')
    c = conn.cursor()
    
    if action == 'accept':
        # Update request status
        c.execute('UPDATE join_requests SET status=? WHERE id=?', ('accepted', request_id))
        
        # Get request details
        c.execute('''SELECT jr.project_id, jr.user_id FROM join_requests jr
                     JOIN projects p ON jr.project_id = p.id
                     WHERE jr.id = ? AND p.creator_id = ?''', (request_id, session['user_id']))
        request_data = c.fetchone()
        
        if request_data:
            # Create collaboration room
            c.execute('INSERT INTO collab_rooms (project_id, user1_id, user2_id) VALUES (?, ?, ?)',
                     (request_data[0], session['user_id'], request_data[1]))
        
        flash('Join request accepted! Collaboration room created.')
    elif action == 'reject':
        c.execute('UPDATE join_requests SET status=? WHERE id=?', ('rejected', request_id))
        flash('Join request rejected.')
    
    conn.commit()
    conn.close()
    
    return redirect(url_for('join_requests'))

@app.route('/collab_room/<int:room_id>')
def collab_room(room_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    conn = sqlite3.connect('db.sqlite3')
    c = conn.cursor()
    c.execute('''SELECT cr.*, p.title FROM collab_rooms cr
                 JOIN projects p ON cr.project_id = p.id
                 WHERE cr.id = ? AND (cr.user1_id = ? OR cr.user2_id = ?)''',
              (room_id, session['user_id'], session['user_id']))
    room = c.fetchone()
    conn.close()
    
    if not room:
        flash('Collaboration room not found')
        return redirect(url_for('dashboard'))
    
    return render_template('collab_room.html', room=room, room_id=room_id)

@app.route('/upload_image', methods=['POST'])
def upload_image():
    if 'user_id' not in session:
        return jsonify({'error': 'Not authenticated'}), 401
    
    if 'image' not in request.files:
        return jsonify({'error': 'No image file'}), 400
    
    file = request.files['image']
    if file.filename == '':
        return jsonify({'error': 'No file selected'}), 400
    
    if file:
        filename = secure_filename(file.filename)
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S_')
        filename = timestamp + filename
        file.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
        return jsonify({'url': url_for('static', filename=f'uploads/{filename}')})

# SocketIO events
@socketio.on('join')
def on_join(data):
    room = data['room']
    join_room(room)
    emit('status', {'msg': session['username'] + ' has entered the room.'}, room=room)

@socketio.on('leave')
def on_leave(data):
    room = data['room']
    leave_room(room)
    emit('status', {'msg': session['username'] + ' has left the room.'}, room=room)

@socketio.on('message')
def handle_message(data):
    room = data['room']
    
    # Save to database
    conn = sqlite3.connect('db.sqlite3')
    c = conn.cursor()
    c.execute('UPDATE collab_rooms SET notes = ? WHERE id = ?', (data['notes'], room))
    conn.commit()
    conn.close()
    
    emit('message', {
        'notes': data['notes'],
        'username': session['username']
    }, room=room)

if __name__ == '__main__':
    init_db()
    socketio.run(app, debug=True, host='0.0.0.0', port=5000, allow_unsafe_werkzeug=True)