import os
from flask import Flask, render_template, request, jsonify, session, redirect, url_for
from werkzeug.security import check_password_hash
import secrets
from pymongo import MongoClient
from neo4j import GraphDatabase
from pymysql import connect
from pymysql.cursors import DictCursor
from dotenv import load_dotenv
from functools import wraps

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY") or secrets.token_hex(32)
app.config.update(SESSION_COOKIE_SAMESITE="Strict", SESSION_COOKIE_HTTPONLY=True)


# Database Connections
def get_mysql_connection():
    return connect(
        host=os.getenv('MYSQL_HOST'),
        port=int(os.getenv('MYSQL_PORT', 3306)),
        user=os.getenv('MYSQL_USER'),
        password=os.getenv('MYSQL_PASSWORD'),
        database=os.getenv('MYSQL_DB'),
        cursorclass=DictCursor,
        autocommit=True
    )


mongo_client = MongoClient(os.getenv('MONGO_URI'))
mongo_db = mongo_client[os.getenv('MONGO_DB')]
inspections_collection = mongo_db['inspections']

neo4j_driver = GraphDatabase.driver(
    os.getenv('NEO4J_URI'),
    auth=(os.environ["NEO4J_USER"], os.environ["NEO4J_PASSWORD"])
)


# Login decorator
def technician_login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not session.get('technician_logged_in'):
            if request.path.startswith('/api/'):
                return jsonify(error='Sign in required'), 401
            return redirect(url_for('technician_login_page'))
        return f(*args, **kwargs)

    return decorated_function


# Page Routes
@app.route('/')
def home():
    return render_template('index.html')


@app.route('/complaints')
def complaints_page():
    return render_template('complaints.html')


@app.route('/admin')
@technician_login_required
def admin_page():
    return render_template('admin.html')


@app.route('/issues')
def issues_page():
    return render_template('issues.html')


@app.route('/mongodb')
@technician_login_required
def mongodb_page():
    return render_template('mongodb.html')


@app.route('/neo4j')
@technician_login_required
def neo4j_page():
    return render_template('neo4j.html')


# Technician Authentication
@app.route('/technician/login', methods=['GET', 'POST'])
def technician_login_page():
    if request.method == 'POST':
        tech_name = request.form.get('tech_name')
        password = request.form.get('password')


        try:
            conn = get_mysql_connection()
            cur = conn.cursor()
            cur.execute("SELECT tech_id, tech_name, password_hash FROM technicians WHERE tech_name = %s AND active = 1", (tech_name,))
            tech = cur.fetchone()
            cur.close()
            conn.close()


            if tech and password and check_password_hash(tech['password_hash'], password):
                session['technician_logged_in'] = True
                session['tech_id'] = tech['tech_id']
                session['tech_name'] = tech['tech_name']
                return redirect(url_for('technician_dashboard'))
            else:
                return render_template('technician_login.html', error='Invalid credentials or technician not found')
        except Exception as e:
            app.logger.warning('Database operation failed')
            return render_template('technician_login.html', error='Database error')

    return render_template('technician_login.html')


@app.route('/technician/logout')
def technician_logout():
    session.clear()
    return redirect(url_for('home'))


# Technician Dashboard
@app.route('/tech-dashboard')
@technician_login_required
def technician_dashboard():
    return render_template('tech_dashboard.html', tech_name=session.get('tech_name'))


# API: Get all complaints for technician
@app.route('/api/technician/complaints')
@technician_login_required
def get_technician_complaints():
    try:
        conn = get_mysql_connection()
        cur = conn.cursor()
        cur.execute("""
            SELECT
                mr.request_id,
                i.issue_type,
                r.region_name,
                mr.priority,
                mr.status,
                mr.date_reported,
                c.citizen_name,
                mr.description,
                i.latitude,
                i.longitude
            FROM maintenance_requests mr
            JOIN issues i ON mr.issue_id = i.issue_id
            JOIN regions r ON i.region_id = r.region_id
            LEFT JOIN citizen c ON mr.citizen_id = c.citizen_id
            ORDER BY mr.date_reported DESC
        """)
        rows = cur.fetchall()
        cur.close()
        conn.close()

        for row in rows:
            if row.get('date_reported'):
                row['date_reported'] = str(row['date_reported'])

        return jsonify(rows)
    except Exception as e:
        return jsonify({'success': False, 'error': 'Database operation failed'}), 500


# API: Delete complaint (full sync across MySQL, MongoDB, Neo4j)
@app.route('/api/technician/delete_complaint', methods=['POST'])
@technician_login_required
def delete_complaint():
    try:
        data = request.get_json(silent=True)
        if not isinstance(data,dict):
            return jsonify(success=False, error="Expected a JSON object"), 400
        request_id = data.get('request_id')

        if not request_id:
            return jsonify({'success': False, 'error': 'Request ID required'}), 400

        conn = get_mysql_connection()
        cur = conn.cursor()

        # Get issue_id and issue_code before deletion
        cur.execute("""
            SELECT mr.issue_id, i.issue_type, i.region_id
            FROM maintenance_requests mr
            JOIN issues i ON mr.issue_id = i.issue_id
            WHERE mr.request_id = %s
        """, (request_id,))
        issue_data = cur.fetchone()

        if not issue_data:
            return jsonify({'success': False, 'error': 'Request not found'}), 404

        issue_id = issue_data['issue_id']
        issue_code = f"ISSUE-{issue_id}"

        # 1. Delete from MySQL maintenance_requests
        cur.execute("DELETE FROM maintenance_requests WHERE request_id = %s", (request_id,))

        # Optional: Delete the issue if no other requests reference it
        cur.execute("SELECT COUNT(*) as count FROM maintenance_requests WHERE issue_id = %s", (issue_id,))
        count_result = cur.fetchone()
        if count_result['count'] == 0:
            cur.execute("DELETE FROM issues WHERE issue_id = %s", (issue_id,))

        cur.close()
        conn.close()

        # 2. Delete from MongoDB
        inspections_collection.delete_one({'request_id': request_id})

        # 3. Delete from Neo4j (remove Issue node and relationships)
        if count_result['count'] == 0:
            with neo4j_driver.session() as session:
                # Delete the Issue node and all its relationships
                session.run("""
                MATCH (i:Issue {code: $issue_code})
                DETACH DELETE i
            """, issue_code=issue_code)

        return jsonify({'success': True, 'message': 'Complaint deleted successfully'})

    except Exception as e:
        app.logger.warning('Database operation failed')
        return jsonify({'success': False, 'error': 'Database operation failed'}), 500


# Existing API routes
@app.route('/api/requests')
@technician_login_required
def get_requests():
    try:
        conn = get_mysql_connection()
        cur = conn.cursor()
        cur.execute("""
            SELECT
                mr.request_id,
                i.issue_type,
                r.region_name,
                mr.priority,
                mr.status,
                mr.date_reported,
                i.issue_condition,
                i.latitude,
                i.longitude,
                c.citizen_name,
                mr.description
            FROM maintenance_requests mr
            JOIN issues i ON mr.issue_id = i.issue_id
            JOIN regions r ON i.region_id = r.region_id
            LEFT JOIN citizen c ON mr.citizen_id = c.citizen_id
            ORDER BY mr.request_id DESC
        """)
        rows = cur.fetchall()
        cur.close()
        conn.close()
        for row in rows:
            if row['date_reported']:
                row['date_reported'] = str(row['date_reported'])
        return jsonify(rows)
    except Exception as e:
        return jsonify({'success': False, 'error': 'Database operation failed'}), 500


@app.route('/api/issues')
def get_issues():
    try:
        conn = get_mysql_connection()
        cur = conn.cursor()
        cur.execute("""
            SELECT
                i.issue_id,
                i.issue_type,
                r.region_name,
                i.latitude,
                i.longitude,
                i.issue_condition,
                i.last_inspected
            FROM issues i
            JOIN regions r ON i.region_id = r.region_id
            ORDER BY i.issue_id DESC
        """)
        rows = cur.fetchall()
        cur.close()
        conn.close()
        for row in rows:
            if row['last_inspected']:
                row['last_inspected'] = str(row['last_inspected'])
        return jsonify(rows)
    except Exception as e:
        return jsonify({'success': False, 'error': 'Database operation failed'}), 500


@app.route('/api/stats')
def get_stats():
    try:
        conn = get_mysql_connection()
        cur = conn.cursor()
        cur.execute("""
            SELECT
                COUNT(*) AS total,
                SUM(priority='CRITICAL') AS critical_count,
                SUM(status='OPEN') AS open_count,
                SUM(status='RESOLVED') AS resolved_count
            FROM maintenance_requests
        """)
        row = cur.fetchone()
        cur.close()
        conn.close()
        return jsonify({
            'total': row['total'] or 0,
            'critical': row['critical_count'] or 0,
            'open': row['open_count'] or 0,
            'resolved': row['resolved_count'] or 0
        })
    except Exception as e:
        return jsonify({'success': False, 'error': 'Database operation failed'}), 500


@app.route('/api/submit', methods=['POST'])
def submit_complaint():
    conn = None
    cur = None
    try:
        data = request.get_json(silent=True)
        if not isinstance(data,dict):
            return jsonify(success=False, error="Expected a JSON object"), 400
        citizen_name = data.get('citizen_name')
        phone_number = data.get('phoneNumber')
        issue_type = data.get('issue_type')
        priority = data.get('priority')
        description = data.get('description')
        try:
            region_id = int(data.get('region_id', 1))
            latitude = float(data.get('latitude', 0))
            longitude = float(data.get('longitude', 0))

        except (ValueError, TypeError, OverflowError):
            return jsonify(success=False, error="Invalid location"), 400
        if (not isinstance(citizen_name, str) or not citizen_name.strip()
                or issue_type not in ('WATER_PIPE','STREETLIGHT','POTHOLE','STORMWATER')
                or priority not in ('LOW','MEDIUM','HIGH','CRITICAL')
                or not isinstance(description,str) or not description.strip()
                or not isinstance(phone_number,str) or not phone_number
                or not 1 <= region_id <= 4 or not -90 <= latitude <= 90
                or not -180 <= longitude <= 180
                or any(c in str(data) for c in '<>')):
            return jsonify({'success': False, 'error': 'Required fields missing'}), 400

        conn = get_mysql_connection()
        cur = conn.cursor()

        # Insert citizen
        cur.execute("""
            INSERT INTO citizen (citizen_name, phoneNumber, region_id, reported_date)
            VALUES (%s, %s, %s, NOW())
        """, (citizen_name, phone_number, region_id))
        citizen_id = cur.lastrowid

        # Insert issue
        cur.execute("""
            INSERT INTO issues (issue_type, region_id, latitude, longitude, issue_condition, last_inspected)
            VALUES (%s, %s, %s, %s, 'POOR', CURDATE())
        """, (issue_type, region_id, latitude, longitude))
        issue_id = cur.lastrowid

        # Insert request
        cur.execute("""
            INSERT INTO maintenance_requests (issue_id, priority, status, citizen_id, description, date_reported)
            VALUES (%s, %s, 'OPEN', %s, %s, NOW())
        """, (issue_id, priority, citizen_id, description))
        request_id = cur.lastrowid

        cur.close()
        conn.close()

        # MongoDB insert
        inspections_collection.update_one({'request_id': request_id}, {'$set': {
            'request_id': request_id,
            'citizen_name': citizen_name,
            'phone_number': phone_number,
            'issue_type': issue_type,
            'priority': priority,
            'description': description,
            'region_id': region_id,
            'latitude': latitude,
            'longitude': longitude,
            'status': 'OPEN'
        }}, upsert=True)

        # Neo4j insert
        with neo4j_driver.session() as session:
            # Get region name from MySQL
            conn2 = get_mysql_connection()
            cur2 = conn2.cursor()
            cur2.execute("SELECT region_name FROM regions WHERE region_id = %s", (region_id,))
            region_result = cur2.fetchone()
            region_name = region_result['region_name'] if region_result else f"Region-{region_id}"
            cur2.close()
            conn2.close()

            session.run("""
                MERGE (c:Citizen {citizen_id: $citizen_id})
                SET c.name = $citizen_name
                MERGE (i:Issue {code: $issue_code})
                SET i.type = $issue_type, i.condition = 'POOR'
                MERGE (r:Region {region_id: $region_id, name: $region_name})
                MERGE (c)-[:REPORTED]->(i)
                MERGE (i)-[:LOCATED_IN]->(r)
            """, citizen_id=citizen_id, citizen_name=citizen_name, issue_code=f"ISSUE-{issue_id}",
                        issue_type=issue_type, region_id=region_id, region_name=region_name)

        return jsonify({'success': True, 'message': 'Complaint submitted', 'request_id': request_id})

    except Exception as e:
        app.logger.warning('Database operation failed')
        return jsonify({'success': False, 'error': 'Database operation failed'}), 500
    finally:
        try:
            if cur: cur.close()
            if conn: conn.close()
        except:
            pass


@app.route('/api/update_status', methods=['POST'])
@technician_login_required
def update_status():
    try:
        data = request.get_json(silent=True)
        if not isinstance(data,dict):
            return jsonify(success=False, error="Expected a JSON object"), 400
        conn = get_mysql_connection()
        cur = conn.cursor()
        if data.get('status') not in ('OPEN','ASSIGNED','IN_PROGRESS','RESOLVED','ESCALATED'):
            conn.close()
            return jsonify(success=False,error="Unknown status"),400
        cur.execute("UPDATE maintenance_requests SET status = %s WHERE request_id = %s",
                    (data.get('status'), data.get('request_id')))
        cur.close()
        conn.close()
        return jsonify({'success': True})
    except Exception as e:
        return jsonify({'success': False, 'error': 'Database operation failed'}), 500


@app.route('/api/mongo/inspections')
@technician_login_required
def get_inspections():
    try:
        docs = list(inspections_collection.find({}, {'_id': 0}))
        return jsonify(docs)
    except Exception as e:
        return jsonify({'success': False, 'error': 'Database operation failed'}), 500


@app.route('/api/neo4j/graph')
@technician_login_required
def get_graph():
    try:
        with neo4j_driver.session() as session:
            result = session.run("""
                MATCH (i:Issue)-[:LOCATED_IN]->(r:Region)
                OPTIONAL MATCH (t:Technician)-[:ASSIGNED_TO]->(i)
                OPTIONAL MATCH (c:Citizen)-[:REPORTED]->(i)
                RETURN 
                    i.code AS code,
                    i.type AS type,
                    i.condition AS condition,
                    r.name AS region,
                    t.name AS technician,
                    c.name AS reported_by
            """)
            data = [dict(record) for record in result]
        return jsonify(data)
    except Exception as e:
        return jsonify({'success': False, 'error': 'Database operation failed'}), 500


if __name__ == '__main__':
    app.run(host='127.0.0.1', port=5000, debug=False, use_reloader=False)
