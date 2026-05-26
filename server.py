from flask import Flask, render_template_string, request, session, redirect, jsonify, send_file
import json
import os
import random
import string
import time
import threading
import requests as req_lib
from datetime import datetime, timezone, timedelta

app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', 'server_key_bi_mat_2026_vinhvien')
app.permanent_session_lifetime = timedelta(days=365)

@app.after_request
def add_cors_headers(response):
    response.headers['Access-Control-Allow-Origin'] = '*'
    response.headers['Access-Control-Allow-Methods'] = 'GET, POST, OPTIONS'
    response.headers['Access-Control-Allow-Headers'] = 'Content-Type, Authorization, X-Requested-With'
    return response

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# ============================================================
# PERSISTENT STORAGE — Ưu tiên /var/data (Render disk) nếu tồn tại
# ============================================================
RENDER_DATA_DIR = '/var/data'
if os.path.isdir(RENDER_DATA_DIR):
    DB_FILE = os.path.join(RENDER_DATA_DIR, 'database_keys.json')
    MUSIC_DIR = RENDER_DATA_DIR
else:
    DB_FILE = os.environ.get('DB_PATH', os.path.join(BASE_DIR, 'database_keys.json'))
    MUSIC_DIR = BASE_DIR

VN_TZ = timezone(timedelta(hours=7))

# ============================================================
# TELEGRAM BOT CONFIG
# ============================================================
TG_TOKEN = os.environ.get('TG_TOKEN', '8740891313:AAE4gfOOxP13ccm9a20_QEjSkROhEIozmzA')
TG_ADMIN_ID = int(os.environ.get('TG_ADMIN_ID', '8401914033'))
TG_API = f'https://api.telegram.org/bot{TG_TOKEN}'


def tg_send(chat_id, text, parse_mode='HTML', reply_markup=None):
    """Gửi tin nhắn Telegram"""
    try:
        payload = {'chat_id': chat_id, 'text': text, 'parse_mode': parse_mode}
        if reply_markup:
            payload['reply_markup'] = json.dumps(reply_markup)
        req_lib.post(f'{TG_API}/sendMessage', json=payload, timeout=10)
    except Exception:
        pass


def tg_notify_key_activated(key, hwid, expiry_ts, status_msg):
    """Thông báo Telegram khi key được kích hoạt"""
    try:
        now_str = datetime.now(VN_TZ).strftime('%d/%m/%Y %H:%M:%S')
        if expiry_ts == -1:
            exp_str = '♾️ Vĩnh viễn'
        else:
            exp_str = datetime.fromtimestamp(expiry_ts, VN_TZ).strftime('%d/%m/%Y %H:%M:%S')
        msg = (
            f'🔑 <b>KEY VỪA ĐƯỢC KÍCH HOẠT</b>\n'
            f'━━━━━━━━━━━━━━━━━━━\n'
            f'📌 <b>Mã Key:</b> <code>{key}</code>\n'
            f'📱 <b>Device ID:</b> <code>{hwid[:32]}...</code>\n'
            f'⏰ <b>Thời gian KH:</b> {now_str}\n'
            f'📅 <b>Hạn sử dụng:</b> {exp_str}\n'
            f'ℹ️ <b>Trạng thái:</b> {status_msg}\n'
            f'━━━━━━━━━━━━━━━━━━━'
        )
        tg_send(TG_ADMIN_ID, msg)
    except Exception:
        pass


# ============================================================
# DATABASE ENGINE
# ============================================================
_db_lock = threading.Lock()


def load_db():
    with _db_lock:
        if not os.path.exists(DB_FILE):
            default = {"___ADMIN_CONFIG___": {"user": "vkhanh", "pass": "1"}}
            _write_db_raw(default)
            return default
        try:
            with open(DB_FILE, 'r', encoding='utf-8') as f:
                data = json.load(f)
                if "___ADMIN_CONFIG___" not in data:
                    data["___ADMIN_CONFIG___"] = {"user": "vkhanh", "pass": "1"}
                return data
        except Exception:
            default = {"___ADMIN_CONFIG___": {"user": "vkhanh", "pass": "1"}}
            _write_db_raw(default)
            return default


def _write_db_raw(data):
    """Ghi file — ghi vào file tạm rồi rename để tránh mất dữ liệu nếu crash giữa chừng"""
    tmp = DB_FILE + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, DB_FILE)


def save_db(data):
    with _db_lock:
        _write_db_raw(data)


# ============================================================
# HELPERS
# ============================================================
def get_real_ip():
    if request.headers.get('CF-Connecting-IP'):
        return request.headers.get('CF-Connecting-IP')
    if request.headers.get('X-Forwarded-For'):
        return request.headers.get('X-Forwarded-For').split(',')[0].strip()
    return request.remote_addr


def get_time_left_str(expiry_timestamp):
    if expiry_timestamp == -1:
        return 'Vĩnh viễn'
    now = time.time()
    diff = expiry_timestamp - now
    if diff <= 0:
        return 'Hết hạn'
    days = int(diff // 86400)
    hours = int((diff % 86400) // 3600)
    minutes = int((diff % 3600) // 60)
    parts = []
    if days > 0:
        parts.append(f'{days} ngày')
    if hours > 0:
        parts.append(f'{hours} giờ')
    if minutes > 0:
        parts.append(f'{minutes} phút')
    return ' '.join(parts) if parts else 'Dưới 1 phút'


def format_ts(ts):
    if not ts:
        return 'Chưa cập nhật'
    return datetime.fromtimestamp(ts, VN_TZ).strftime('%d/%m/%Y %H:%M:%S')


def format_full_ts(ts):
    if not ts:
        return 'Chưa kích hoạt'
    dt = datetime.fromtimestamp(ts, VN_TZ)
    days = ['Chủ Nhật', 'Thứ 2', 'Thứ 3', 'Thứ 4', 'Thứ 5', 'Thứ 6', 'Thứ 7']
    day_str = days[int(dt.strftime('%w'))]
    return f"{day_str}, {dt.strftime('%d/%m/%Y %H:%M:%S')} (VN)"


def calc_seconds(val, unit):
    """Tính số giây từ thời lượng và đơn vị"""
    val = int(val)
    if unit == 'phút':
        return val * 60
    elif unit == 'tiếng':
        return val * 3600
    elif unit == 'ngày':
        return val * 86400
    elif unit == 'tháng':
        return val * 30 * 86400
    elif unit == 'năm':
        return val * 365 * 86400
    return -1


def normalize_devices(info):
    """Chuẩn hóa used_devices từ list (cũ) sang dict (mới)"""
    if isinstance(info.get('used_devices', {}), list):
        new_devs = {}
        for d in info.get('used_devices', []):
            new_devs[d] = info.get('expiry_time', 0)
        info['used_devices'] = new_devs
    return info


def check_and_expire(info, db, key, do_save=True):
    """Kiểm tra và cập nhật trạng thái hết hạn cho key"""
    now = time.time()
    if info.get('status') == 'Đã kích hoạt':
        devs = info.get('used_devices', {})
        is_full = len(devs) >= info.get('max_devices', 1)
        all_exp = len(devs) > 0 and all(now > exp for exp in devs.values() if exp != -1)
        if is_full and all_exp:
            info['status'] = 'Hết hạn'
            if do_save:
                save_db(db)
    return info


# ============================================================
# MUSIC ROUTES
# ============================================================
@app.route('/nhac.mp3')
def play_music():
    f = os.path.join(MUSIC_DIR, 'nhac.mp3')
    if not os.path.exists(f):
        f = os.path.join(BASE_DIR, 'nhac.mp3')
    if os.path.exists(f):
        return send_file(f, mimetype='audio/mp3')
    return jsonify({'status': 'missing'}), 404


@app.route('/nhac2.mp3')
def play_music2():
    f = os.path.join(MUSIC_DIR, 'nhac2.mp3')
    if not os.path.exists(f):
        f = os.path.join(BASE_DIR, 'nhac2.mp3')
    if os.path.exists(f):
        return send_file(f, mimetype='audio/mp3')
    return jsonify({'status': 'missing'}), 404


@app.route('/nhac3.mp3')
def play_music3():
    f = os.path.join(MUSIC_DIR, 'nhac3.mp3')
    if not os.path.exists(f):
        f = os.path.join(BASE_DIR, 'nhac3.mp3')
    if os.path.exists(f):
        return send_file(f, mimetype='audio/mp3')
    return jsonify({'status': 'missing'}), 404


# ============================================================
# MAIN PAGE
# ============================================================
@app.route('/', methods=['GET', 'POST'])
def home():
    if request.method == 'POST':
        k = request.form.get('key', '').strip()
        db = load_db()
        if k in db and not k.startswith('___'):
            info = normalize_devices(db[k])
            check_and_expire(info, db, k)
            now = time.time()
            return jsonify({
                'exists': True, 'key': k,
                'key_status': info['status'],
                'duration': f"{info['duration_val']} {info['duration_unit']}" if info['duration_unit'] != 'permanent' else 'Vĩnh viễn',
                'max_devices': info['max_devices'],
                'used_devices': len(info['used_devices']),
                'created_at': format_ts(info.get('created_at', 0)),
                'activated_time': format_ts(info.get('activated_time')) if info.get('activated_time') else 'Chưa kích hoạt',
                'dev_dict': info['used_devices']
            })
        return jsonify({'exists': False, 'msg': 'Mã Key không tồn tại trên hệ thống máy chủ!'})
    return render_template_string(UI_TEMPLATE)


# ============================================================
# AUTH ROUTES
# ============================================================
@app.route('/login', methods=['POST'])
def login():
    db = load_db()
    admin_cfg = db.get('___ADMIN_CONFIG___', {'user': 'vkhanh', 'pass': '1'})
    if request.form.get('user') == admin_cfg['user'] and request.form.get('pass') == admin_cfg['pass']:
        session.permanent = True
        session['is_admin'] = True
        session['admin_user'] = admin_cfg['user']
        session['admin_pass'] = admin_cfg['pass']
        return jsonify({'status': 'success'})
    return jsonify({'status': 'error', 'message': 'Sai thông tin tài khoản hoặc mật khẩu quản trị!'})


@app.route('/api/change_admin', methods=['POST'])
def change_admin():
    db = load_db()
    admin_cfg = db.get('___ADMIN_CONFIG___', {'user': 'vkhanh', 'pass': '1'})
    if not session.get('is_admin') or session.get('admin_pass') != admin_cfg['pass']:
        return jsonify({'status': 'error'}), 401
    new_u = request.form.get('u', '').strip()
    new_p = request.form.get('p', '').strip()
    if new_u and new_p:
        db['___ADMIN_CONFIG___'] = {'user': new_u, 'pass': new_p}
        save_db(db)
        session['admin_user'] = new_u
        session['admin_pass'] = new_p
        return jsonify({'status': 'success'})
    return jsonify({'status': 'error', 'message': 'Tài khoản và mật khẩu không được để trống!'})


@app.before_request
def check_admin_changed():
    if session.get('is_admin'):
        db = load_db()
        admin_cfg = db.get('___ADMIN_CONFIG___', {'user': 'vkhanh', 'pass': '1'})
        if session.get('admin_pass') != admin_cfg['pass'] or session.get('admin_user') != admin_cfg['user']:
            session.clear()


@app.route('/logout')
def logout():
    session.clear()
    return redirect('/')


# ============================================================
# KEY MANAGEMENT ROUTES
# ============================================================
@app.route('/admin', methods=['POST'])
def admin_add_key():
    if not session.get('is_admin'):
        return jsonify({'status': 'error'}), 401
    db = load_db()
    mode = request.form.get('mode', 'random')
    time_val = request.form.get('v', '1').strip()
    time_unit = request.form.get('u')
    max_dev = int(request.form.get('d', 1))
    if mode == 'custom' and request.form.get('c_key', '').strip():
        key_name = request.form.get('c_key').strip()
    else:
        p1 = ''.join(random.choices(string.ascii_uppercase + string.digits, k=3))
        p2 = ''.join(random.choices(string.ascii_uppercase + string.digits, k=3))
        pref_map = {
            'permanent': 'VIP',
            'ngày': f'{time_val}DAY',
            'phút': f'{time_val}P',
            'tiếng': f'{time_val}H',
            'tháng': f'{time_val}M',
            'năm': f'{time_val}Y'
        }
        key_name = f"{pref_map.get(time_unit, 'KEY')}-{p1}-{p2}"
    db[key_name] = {
        'duration_val': int(time_val) if time_unit != 'permanent' else 0,
        'duration_unit': time_unit,
        'max_devices': max_dev,
        'status': 'Chưa kích hoạt',
        'activated_time': None,
        'created_at': time.time(),
        'used_devices': {}
    }
    save_db(db)
    return jsonify({'status': 'success', 'key': key_name})


@app.route('/api/list_keys', methods=['GET'])
def list_keys():
    if not session.get('is_admin'):
        return jsonify([]), 401
    db = load_db()
    now = time.time()
    res = []
    changed = False
    for k, v in db.items():
        if k.startswith('___'):
            continue
        if isinstance(v.get('used_devices', {}), list):
            normalize_devices(v)
            changed = True
        if v.get('status') == 'Đã kích hoạt':
            devs = v.get('used_devices', {})
            is_full = len(devs) >= v.get('max_devices', 1)
            all_exp = len(devs) > 0 and all(now > exp for exp in devs.values() if exp != -1)
            if is_full and all_exp:
                v['status'] = 'Hết hạn'
                changed = True
        dev_list = [{'device_id': did, 'expiry': exp} for did, exp in v.get('used_devices', {}).items()]
        age_hours = (now - v.get('created_at', now)) / 3600
        res.append({
            'key': k, 'status': v.get('status', '—'),
            'han_dung': f"{v['duration_val']} {v['duration_unit']}" if v.get('duration_unit') != 'permanent' else 'Vĩnh viễn',
            'thiet_bi': f"{len(v.get('used_devices', {}))}/{v.get('max_devices', 1)}",
            'activated_time_str': format_full_ts(v.get('activated_time')),
            'created_at_str': format_ts(v.get('created_at')),
            'creator_info': v.get('creator_info', 'Admin Gốc'),
            'devices': dev_list,
            'is_free': k.startswith('FREE-'),
            'created_at_ts': v.get('created_at', 0),
            'age_hours': round(age_hours, 1),
            'client_ip': v.get('client_ip', '')
        })
    if changed:
        save_db(db)
    return jsonify(res)


@app.route('/delete/<key>')
def delete(key):
    if not session.get('is_admin'):
        return jsonify({'status': 'error'}), 401
    db = load_db()
    if key in db:
        del db[key]
        ip_map = db.get('___IP_KEY_MAP___', {})
        to_remove = [ip for ip, k in ip_map.items() if k == key]
        for ip in to_remove:
            del ip_map[ip]
        db['___IP_KEY_MAP___'] = ip_map
        save_db(db)
    return jsonify({'status': 'success'})


@app.route('/reset/<key>')
def reset_key(key):
    if not session.get('is_admin'):
        return jsonify({'status': 'error'}), 401
    db = load_db()
    if key in db:
        db[key]['status'] = 'Chưa kích hoạt'
        db[key]['activated_time'] = None
        db[key]['used_devices'] = {}
        save_db(db)
    return jsonify({'status': 'success'})


# ============================================================
# FREE KEY ROUTES
# ============================================================
@app.route('/admin/free_setup', methods=['POST'])
def admin_free_setup():
    if not session.get('is_admin'):
        return jsonify({'status': 'error'}), 401
    db = load_db()
    db['___FREE_CONFIG___'] = {
        'val': request.form.get('v'),
        'unit': request.form.get('u'),
        'dev': request.form.get('d')
    }
    save_db(db)
    return jsonify({'status': 'success'})


@app.route('/api/gen_free_task', methods=['POST'])
def gen_free_task():
    db = load_db()
    cfg = db.get('___FREE_CONFIG___', {'val': 12, 'unit': 'tiếng', 'dev': 9999})
    client_ip_info = request.form.get('ip_info', 'Không quét được Client')
    server_ip = get_real_ip()
    final_info = f'SV IP: {server_ip} | {client_ip_info}'

    ip_map = db.get('___IP_KEY_MAP___', {})
    existing_key = ip_map.get(server_ip)
    if existing_key and existing_key in db:
        existing_info = db[existing_key]
        created_at = existing_info.get('created_at', 0)
        age_hours = (time.time() - created_at) / 3600
        if age_hours < 12 or existing_info.get('status') == 'Đã kích hoạt':
            return jsonify({'status': 'success', 'key': existing_key, 'reused': True})

    k = f"FREE-{''.join(random.choices(string.ascii_uppercase + string.digits, k=5))}"
    db[k] = {
        'duration_val': int(cfg['val']),
        'duration_unit': cfg['unit'],
        'max_devices': int(cfg['dev']),
        'status': 'Chưa kích hoạt',
        'activated_time': None,
        'created_at': time.time(),
        'used_devices': {},
        'creator_info': final_info,
        'client_ip': server_ip
    }
    ip_map[server_ip] = k
    db['___IP_KEY_MAP___'] = ip_map
    save_db(db)
    return jsonify({'status': 'success', 'key': k, 'reused': False})


@app.route('/api/regen_free_key', methods=['POST'])
def regen_free_key():
    if not session.get('is_admin'):
        return jsonify({'status': 'error'}), 401
    target_ip = request.form.get('ip', '').strip()
    db = load_db()
    cfg = db.get('___FREE_CONFIG___', {'val': 12, 'unit': 'tiếng', 'dev': 9999})
    ip_map = db.get('___IP_KEY_MAP___', {})
    old_key = ip_map.get(target_ip)
    if old_key and old_key in db:
        del db[old_key]
    k = f"FREE-{''.join(random.choices(string.ascii_uppercase + string.digits, k=5))}"
    db[k] = {
        'duration_val': int(cfg['val']),
        'duration_unit': cfg['unit'],
        'max_devices': int(cfg['dev']),
        'status': 'Chưa kích hoạt',
        'activated_time': None,
        'created_at': time.time(),
        'used_devices': {},
        'creator_info': f'Tái tạo bởi Admin | IP: {target_ip}',
        'client_ip': target_ip
    }
    ip_map[target_ip] = k
    db['___IP_KEY_MAP___'] = ip_map
    save_db(db)
    return jsonify({'status': 'success', 'key': k})


@app.route('/api/check_free_key_status', methods=['POST'])
def check_free_key_status():
    k = request.form.get('key', '')
    db = load_db()
    if k in db:
        info = db[k]
        now = time.time()
        if info.get('status') == 'Đã kích hoạt':
            all_expired = len(info.get('used_devices', {})) > 0 and all(
                now > exp for exp in info['used_devices'].values() if exp != -1
            )
            if all_expired:
                return jsonify({'valid': False})
        return jsonify({'valid': True})
    return jsonify({'valid': False})


@app.route('/nhan-key-free')
def nhan_key_free_page():
    return render_template_string(FREE_KEY_HTML)


# ============================================================
# KEY VERIFY API — ĐÃ SỬA: Nhận device_id ổn định (UUID), không dùng browser fingerprint
# ============================================================
@app.route('/api/verify', methods=['POST', 'OPTIONS'])
def api_verify():
    if request.method == 'OPTIONS':
        return jsonify({'status': 'ok'}), 200
    data = request.get_json(silent=True) or {}
    key = (data.get('key', '') or request.form.get('key', '')).strip()
    hwid = (
        data.get('hwid', '') or data.get('device_id', '') or
        request.form.get('hwid', '') or request.form.get('device_id', '')
    ).strip()
    if not key or not hwid:
        return jsonify({'status': 'error', 'message': 'Thiếu key hoặc device_id'})
    db = load_db()
    if key not in db or key.startswith('___'):
        return jsonify({'status': 'invalid', 'message': 'Key không tồn tại'})
    info = normalize_devices(db[key])
    now = time.time()
    sec = calc_seconds(info['duration_val'], info['duration_unit']) if info['duration_unit'] != 'permanent' else -1

    first_activation = info.get('status') == 'Chưa kích hoạt'
    if first_activation:
        info['status'] = 'Đã kích hoạt'
        info['activated_time'] = now

    if hwid in info['used_devices']:
        dev_exp = info['used_devices'][hwid]
        if dev_exp != -1 and now > dev_exp:
            save_db(db)
            return jsonify({'status': 'expired', 'message': 'Key đã hết hạn trên thiết bị này'})
        save_db(db)
        if first_activation:
            tg_notify_key_activated(key, hwid, dev_exp, 'Thiết bị cũ — kích hoạt lại')
        return jsonify({'status': 'success', 'message': 'Key hợp lệ', 'time_left': get_time_left_str(dev_exp)})
    else:
        if len(info['used_devices']) < info['max_devices']:
            dev_exp = -1 if sec == -1 else (now + sec)
            info['used_devices'][hwid] = dev_exp
            save_db(db)
            tg_notify_key_activated(key, hwid, dev_exp, 'Thiết bị mới — đăng ký thành công')
            return jsonify({'status': 'success', 'message': 'Đăng ký thiết bị thành công', 'time_left': get_time_left_str(dev_exp)})
        save_db(db)
        return jsonify({'status': 'device_limit', 'message': f"Đã đạt giới hạn thiết bị ({info['max_devices']})"})


@app.route('/api/check_key', methods=['GET', 'POST', 'OPTIONS'])
def api_check_key():
    if request.method == 'OPTIONS':
        return jsonify({'status': 'ok'}), 200
    k = request.values.get('key', '').strip()
    device_id = request.values.get('device_id', '').strip()
    if not k or not device_id:
        return jsonify({'status': 'error', 'message': 'Thiếu tham số'})
    db = load_db()
    if k not in db or k.startswith('___'):
        return jsonify({'status': 'invalid', 'message': 'Key không tồn tại'})
    info = normalize_devices(db[k])
    now = time.time()
    sec = calc_seconds(info['duration_val'], info['duration_unit']) if info['duration_unit'] != 'permanent' else -1

    first_activation = info.get('status') == 'Chưa kích hoạt'
    if first_activation:
        info['status'] = 'Đã kích hoạt'
        info['activated_time'] = now

    if device_id in info['used_devices']:
        dev_exp = info['used_devices'][device_id]
        if dev_exp != -1 and now > dev_exp:
            save_db(db)
            return jsonify({'status': 'expired', 'message': 'Key trên thiết bị này đã hết hạn!'})
        save_db(db)
        if first_activation:
            tg_notify_key_activated(k, device_id, dev_exp, 'Kích hoạt lần đầu')
        return jsonify({'status': 'success', 'message': 'Key hợp lệ', 'time_left': get_time_left_str(dev_exp)})
    else:
        if len(info['used_devices']) < info['max_devices']:
            dev_exp = -1 if sec == -1 else (now + sec)
            info['used_devices'][device_id] = dev_exp
            save_db(db)
            tg_notify_key_activated(k, device_id, dev_exp, 'Thêm thiết bị thành công')
            return jsonify({'status': 'success', 'message': 'Thêm thiết bị thành công', 'time_left': get_time_left_str(dev_exp)})
        save_db(db)
        return jsonify({'status': 'device_limit', 'message': f"Quá số thiết bị cho phép ({info['max_devices']})"})


@app.route('/api/check-device', methods=['GET', 'POST', 'OPTIONS'])
def api_check_device():
    if request.method == 'OPTIONS':
        return jsonify({'status': 'ok'}), 200
    data = request.get_json(silent=True) or {}
    device_id = (
        data.get('device_id', '') or data.get('deviceId', '') or
        request.form.get('device_id', '') or request.args.get('device_id', '')
    ).strip()
    if not device_id:
        return jsonify({'status': 'error', 'message': 'Thiếu device_id'}), 400
    db = load_db()
    approved = db.get('___APPROVED_DEVICES___', {})
    if device_id not in approved:
        return jsonify({'status': 'not_found', 'message': 'Device chưa được duyệt'})
    dinfo = approved[device_id]
    exp = dinfo.get('expiry', -1)
    if exp == 0:
        exp = -1
    now = time.time()
    if exp != -1 and now > exp:
        return jsonify({'status': 'expired', 'message': 'Thời hạn duyệt đã hết'})
    return jsonify({
        'status': 'approved',
        'expiry': exp,
        'time_left': get_time_left_str(exp),
        'expiry_str': format_ts(exp) if exp != -1 else 'Permanent'
    })


@app.route('/api/check_device_approval', methods=['POST', 'GET', 'OPTIONS'])
def check_device_approval():
    if request.method == 'OPTIONS':
        return jsonify({'status': 'ok'}), 200
    data = request.get_json(silent=True) or {}
    device_id = (
        data.get('device_id', '') or request.form.get('device_id', '') or
        request.args.get('device_id', '')
    ).strip()
    if not device_id:
        return jsonify({'status': 'error', 'msg': 'Thiếu Device ID'})
    db = load_db()
    approved = db.get('___APPROVED_DEVICES___', {})
    if device_id not in approved:
        return jsonify({'status': 'not_found', 'msg': 'Device ID chưa được duyệt'})
    dinfo = approved[device_id]
    exp = dinfo.get('expiry', 0)
    now = time.time()
    if exp != -1 and now > exp:
        return jsonify({'status': 'expired', 'msg': 'Device ID đã hết hạn'})
    return jsonify({
        'status': 'approved',
        'expiry': exp,
        'time_left': get_time_left_str(exp),
        'expiry_str': format_ts(exp) if exp != -1 else 'Vĩnh viễn'
    })


# ============================================================
# DEVICE REQUESTS / APPROVED DEVICES
# ============================================================
@app.route('/api/submit_device_request', methods=['POST', 'OPTIONS'])
def submit_device_request():
    if request.method == 'OPTIONS':
        return jsonify({'status': 'ok'}), 200
    data = request.get_json(silent=True) or {}
    device_id = (data.get('device_id', '') or request.form.get('device_id', '')).strip()
    val = (data.get('val', '') or request.form.get('val', '1')).strip()
    unit = (data.get('unit', '') or request.form.get('unit', 'ngày')).strip()
    note = (data.get('note', '') or request.form.get('note', '')).strip()
    if not device_id:
        return jsonify({'status': 'error', 'msg': 'Thiếu Device ID!'})
    db = load_db()
    requests_map = db.get('___DEVICE_REQUESTS___', {})
    for rid, rinfo in requests_map.items():
        if rinfo.get('device_id') == device_id and rinfo.get('status') == 'pending':
            return jsonify({'status': 'exists', 'msg': 'Device ID này đang chờ duyệt rồi!'})
    approved = db.get('___APPROVED_DEVICES___', {})
    if device_id in approved:
        exp = approved[device_id].get('expiry', 0)
        if exp == -1 or time.time() < exp:
            return jsonify({'status': 'already_approved', 'msg': 'Device ID này đã được duyệt và còn hạn!'})
    req_id = str(int(time.time() * 1000)) + '-' + ''.join(random.choices(string.ascii_uppercase + string.digits, k=4))
    requests_map[req_id] = {
        'device_id': device_id,
        'val': val,
        'unit': unit,
        'note': note,
        'status': 'pending',
        'submitted_at': time.time(),
        'ip': get_real_ip()
    }
    db['___DEVICE_REQUESTS___'] = requests_map
    save_db(db)
    return jsonify({'status': 'success', 'req_id': req_id})


@app.route('/api/list_device_requests', methods=['GET', 'OPTIONS'])
def list_device_requests():
    if request.method == 'OPTIONS':
        return jsonify([]), 200
    if not session.get('is_admin'):
        return jsonify([]), 401
    db = load_db()
    requests_map = db.get('___DEVICE_REQUESTS___', {})
    result = []
    for rid, rinfo in requests_map.items():
        if rinfo.get('status') == 'pending':
            result.append({
                'req_id': rid,
                'device_id': rinfo.get('device_id', ''),
                'val': rinfo.get('val', '1'),
                'unit': rinfo.get('unit', 'ngày'),
                'note': rinfo.get('note', ''),
                'submitted_at_str': format_ts(rinfo.get('submitted_at', 0)),
                'submitted_at_ts': rinfo.get('submitted_at', 0),
                'ip': rinfo.get('ip', '—')
            })
    result.sort(key=lambda x: x['submitted_at_ts'], reverse=True)
    return jsonify(result)


@app.route('/api/approve_device_request', methods=['POST', 'OPTIONS'])
def approve_device_request():
    if request.method == 'OPTIONS':
        return jsonify({'status': 'ok'}), 200
    if not session.get('is_admin'):
        return jsonify({'status': 'error'}), 401
    req_id = request.form.get('req_id', '').strip()
    val = request.form.get('val', '').strip()
    unit = request.form.get('unit', '').strip()
    db = load_db()
    requests_map = db.get('___DEVICE_REQUESTS___', {})
    if req_id not in requests_map:
        return jsonify({'status': 'error', 'msg': 'Yêu cầu không tồn tại!'})
    rinfo = requests_map[req_id]
    device_id = rinfo['device_id']
    now = time.time()
    val_int = int(val) if val and val.isdigit() else int(rinfo.get('val', 1))
    u = unit if unit else rinfo.get('unit', 'ngày')
    sec = calc_seconds(val_int, u)
    expiry = -1 if sec == -1 else (now + sec)
    approved = db.get('___APPROVED_DEVICES___', {})
    approved[device_id] = {
        'expiry': expiry,
        'approved_at': now,
        'val': val_int,
        'unit': u,
        'note': rinfo.get('note', ''),
        'ip': rinfo.get('ip', '')
    }
    db['___APPROVED_DEVICES___'] = approved
    requests_map[req_id]['status'] = 'approved'
    db['___DEVICE_REQUESTS___'] = requests_map
    save_db(db)
    return jsonify({'status': 'success'})


@app.route('/api/reject_device_request', methods=['POST'])
def reject_device_request():
    if not session.get('is_admin'):
        return jsonify({'status': 'error'}), 401
    req_id = request.form.get('req_id', '').strip()
    db = load_db()
    requests_map = db.get('___DEVICE_REQUESTS___', {})
    if req_id in requests_map:
        requests_map[req_id]['status'] = 'rejected'
        db['___DEVICE_REQUESTS___'] = requests_map
        save_db(db)
    return jsonify({'status': 'success'})


@app.route('/api/list_approved_devices', methods=['GET'])
def list_approved_devices():
    if not session.get('is_admin'):
        return jsonify([]), 401
    db = load_db()
    approved = db.get('___APPROVED_DEVICES___', {})
    now = time.time()
    result = []
    for did, dinfo in approved.items():
        exp = dinfo.get('expiry', 0)
        if exp == -1:
            time_left = 'Vĩnh viễn'
            is_expired = False
        else:
            time_left = get_time_left_str(exp)
            is_expired = now > exp
        result.append({
            'device_id': did,
            'expiry': exp,
            'expiry_str': format_ts(exp) if (exp != -1) else 'Vĩnh viễn',
            'time_left': time_left,
            'is_expired': is_expired,
            'approved_at': format_ts(dinfo.get('approved_at', 0)),
            'val': dinfo.get('val', ''),
            'unit': dinfo.get('unit', ''),
            'note': dinfo.get('note', ''),
            'ip': dinfo.get('ip', '—')
        })
    return jsonify(result)


@app.route('/api/delete_approved_device', methods=['POST'])
def delete_approved_device():
    if not session.get('is_admin'):
        return jsonify({'status': 'error'}), 401
    device_id = request.form.get('device_id', '').strip()
    db = load_db()
    approved = db.get('___APPROVED_DEVICES___', {})
    if device_id in approved:
        del approved[device_id]
        db['___APPROVED_DEVICES___'] = approved
        save_db(db)
    return jsonify({'status': 'success'})


@app.route('/api/extend_approved_device', methods=['POST'])
def extend_approved_device():
    if not session.get('is_admin'):
        return jsonify({'status': 'error'}), 401
    device_id = request.form.get('device_id', '').strip()
    val = request.form.get('val', '').strip()
    unit = request.form.get('unit', '').strip()
    db = load_db()
    approved = db.get('___APPROVED_DEVICES___', {})
    if device_id not in approved:
        return jsonify({'status': 'error', 'msg': 'Device ID không tồn tại!'})
    dinfo = approved[device_id]
    now = time.time()
    val_int = int(val) if val and val.isdigit() else 1
    sec = calc_seconds(val_int, unit)
    cur_exp = dinfo.get('expiry', now)
    if cur_exp == -1:
        new_exp = -1
    else:
        base = max(cur_exp, now)
        new_exp = base + sec
    dinfo['expiry'] = new_exp
    dinfo['val'] = val_int
    dinfo['unit'] = unit
    approved[device_id] = dinfo
    db['___APPROVED_DEVICES___'] = approved
    save_db(db)
    return jsonify({'status': 'success'})


@app.route('/api/direct_activate_device', methods=['POST'])
def direct_activate_device():
    device_id = request.form.get('device_id', '').strip()
    expiry_date = request.form.get('expiry_date', '').strip()
    if not device_id:
        return jsonify({'status': 'error', 'msg': 'Thiếu Device ID'})
    db = load_db()
    approved = db.get('___APPROVED_DEVICES___', {})
    now = time.time()
    expiry = -1
    if expiry_date:
        try:
            dt = datetime.strptime(expiry_date, '%Y-%m-%d')
            expiry = dt.replace(tzinfo=timezone.utc).timestamp()
        except Exception:
            expiry = -1
    approved[device_id] = {
        'expiry': expiry,
        'approved_at': now,
        'val': 0,
        'unit': 'permanent' if expiry == -1 else 'ngày',
        'note': 'Kích hoạt trực tiếp bởi Admin',
        'ip': get_real_ip()
    }
    db['___APPROVED_DEVICES___'] = approved
    save_db(db)
    return jsonify({'status': 'success'})


@app.route('/api/add_device_id', methods=['POST'])
def add_device_id():
    device_id = request.form.get('device_id', '').strip()
    val = request.form.get('val', '1').strip()
    unit = request.form.get('unit', 'ngày').strip()
    if not device_id:
        return jsonify({'status': 'error', 'msg': 'Vui lòng nhập Device ID!'})
    db = load_db()
    approved = db.get('___APPROVED_DEVICES___', {})
    now = time.time()
    val_int = int(val) if val and val.isdigit() else 1
    sec = calc_seconds(val_int, unit)
    expiry = -1 if sec == -1 else (now + sec)
    approved[device_id] = {
        'expiry': expiry,
        'approved_at': now,
        'val': val_int,
        'unit': unit,
        'note': 'Thêm ID trực tiếp từ trang đăng ký',
        'ip': get_real_ip()
    }
    db['___APPROVED_DEVICES___'] = approved
    save_db(db)
    return jsonify({'status': 'success'})


# ============================================================
# IP INFO ROUTES
# ============================================================
@app.route('/check-ip-key')
def check_ip_key_page():
    return render_template_string(CHECK_IP_KEY_HTML)


@app.route('/api/get_key_ip_info', methods=['POST'])
def get_key_ip_info():
    k = request.form.get('key', '').strip()
    db = load_db()
    if not k or k not in db or k.startswith('___'):
        return jsonify({'exists': False, 'msg': 'Key không tồn tại trên hệ thống!'})
    info = db[k]
    devices = []
    for did, exp in info.get('used_devices', {}).items():
        devices.append({
            'device_id': did,
            'expiry': exp,
            'expiry_str': format_ts(exp) if (isinstance(exp, (int, float)) and exp != -1) else 'Vĩnh viễn'
        })
    return jsonify({
        'exists': True,
        'key': k,
        'status': info.get('status', '—'),
        'client_ip': info.get('client_ip', ''),
        'creator_info': info.get('creator_info', 'Không có thông tin'),
        'activated_time': format_ts(info.get('activated_time')) if info.get('activated_time') else 'Chưa kích hoạt',
        'created_at': format_ts(info.get('created_at', 0)),
        'devices': devices,
        'duration': f"{info['duration_val']} {info['duration_unit']}" if info.get('duration_unit') != 'permanent' else 'Vĩnh viễn'
    })


# ============================================================
# SPECIAL PAGES
# ============================================================
@app.route('/dang-ky-thiet-bi')
def device_registration_page():
    return render_template_string(DEVICE_REG_HTML)


# ============================================================
# TELEGRAM WEBHOOK ROUTE (nhận update từ Telegram)
# ============================================================
@app.route('/tg_webhook', methods=['POST'])
def tg_webhook():
    data = request.get_json(silent=True) or {}
    threading.Thread(target=handle_tg_update, args=(data,), daemon=True).start()
    return jsonify({'ok': True})


# ============================================================
# TELEGRAM BOT LOGIC — BỘ LỆNH ĐẦY ĐỦ TIẾNG VIỆT
# ============================================================
def handle_tg_update(update):
    """Xử lý mọi update nhận từ Telegram"""
    try:
        msg = update.get('message') or update.get('edited_message')
        if not msg:
            return
        chat_id = msg['chat']['id']
        text = msg.get('text', '').strip()
        user_id = msg['from']['id']

        # Chỉ cho phép admin sử dụng bot
        if user_id != TG_ADMIN_ID:
            tg_send(chat_id, '⛔ Bạn không có quyền sử dụng bot này!')
            return

        if not text:
            return

        parts = text.split()
        cmd = parts[0].lower().split('@')[0]

        if cmd == '/start':
            handle_start(chat_id)
        elif cmd == '/help':
            handle_help(chat_id)
        elif cmd == '/taokey':
            handle_tao_key(chat_id, parts)
        elif cmd == '/taokeycu':
            handle_tao_key_cu(chat_id, parts)
        elif cmd == '/xoakey':
            handle_xoa_key(chat_id, parts)
        elif cmd == '/resetkey':
            handle_reset_key(chat_id, parts)
        elif cmd == '/kiemtrakey':
            handle_kiem_tra_key(chat_id, parts)
        elif cmd == '/danhsachkey':
            handle_danh_sach_key(chat_id)
        elif cmd == '/thongke':
            handle_thong_ke(chat_id)
        elif cmd == '/danhsachthietbi':
            handle_danh_sach_thiet_bi(chat_id)
        elif cmd == '/xoathietbi':
            handle_xoa_thiet_bi(chat_id, parts)
        elif cmd == '/duyetthietbi':
            handle_duyet_thiet_bi(chat_id, parts)
        elif cmd == '/themthietbi':
            handle_them_thiet_bi(chat_id, parts)
        elif cmd == '/keyhoatdong':
            handle_key_hoat_dong(chat_id)
        elif cmd == '/keychuakich':
            handle_key_chua_kich(chat_id)
        elif cmd == '/keyhethan':
            handle_key_het_han(chat_id)
        elif cmd == '/xoahethan':
            handle_xoa_het_han(chat_id)
        elif cmd == '/server':
            handle_server_info(chat_id)
        else:
            tg_send(chat_id, '❓ Lệnh không hợp lệ. Gõ /help để xem danh sách lệnh.')
    except Exception as e:
        pass


def handle_start(chat_id):
    msg = (
        '👑 <b>BOT QUẢN LÝ KEY — VĂN KHÁNH</b>\n'
        '━━━━━━━━━━━━━━━━━━━\n'
        '🤖 Bot đã sẵn sàng hoạt động!\n\n'
        '📋 Gõ /help để xem đầy đủ danh sách lệnh.\n\n'
        '💡 <i>Chỉ Admin mới có quyền sử dụng bot này.</i>'
    )
    tg_send(chat_id, msg)


def handle_help(chat_id):
    msg = (
        '📖 <b>DANH SÁCH LỆNH ĐẦY ĐỦ</b>\n'
        '━━━━━━━━━━━━━━━━━━━\n\n'
        '🔑 <b>QUẢN LÝ KEY</b>\n'
        '/taokey &lt;số&gt; &lt;đơn_vị&gt; &lt;max_tb&gt;\n'
        '  → Tạo key ngẫu nhiên\n'
        '  → Đơn vị: phut, tieng, ngay, thang, nam, vinh_vien\n'
        '  → VD: /taokey 7 ngay 1\n\n'
        '/taokeycu &lt;tên_key&gt; &lt;số&gt; &lt;đơn_vị&gt; &lt;max_tb&gt;\n'
        '  → Tạo key với tên tùy chỉnh\n'
        '  → VD: /taokeycu VIP-PREMIUM 30 ngay 3\n\n'
        '/xoakey &lt;mã_key&gt;\n'
        '  → Xóa vĩnh viễn một key\n\n'
        '/resetkey &lt;mã_key&gt;\n'
        '  → Đặt lại key về chưa kích hoạt\n\n'
        '/kiemtrakey &lt;mã_key&gt;\n'
        '  → Xem thông tin chi tiết key\n\n'
        '/danhsachkey\n'
        '  → Xem tất cả key trong hệ thống\n\n'
        '/keyhoatdong — Chỉ xem key đã KH\n'
        '/keychuakich — Chỉ xem key chưa KH\n'
        '/keyhethan   — Chỉ xem key hết hạn\n'
        '/xoahethan   — Xóa tất cả key hết hạn\n\n'
        '📱 <b>QUẢN LÝ THIẾT BỊ</b>\n'
        '/danhsachthietbi — Danh sách thiết bị đã duyệt\n'
        '/themthietbi &lt;device_id&gt; &lt;số&gt; &lt;đơn_vị&gt;\n'
        '  → Thêm thiết bị vào danh sách đã duyệt\n'
        '/xoathietbi &lt;device_id&gt;\n'
        '  → Xóa thiết bị khỏi danh sách đã duyệt\n'
        '/duyetthietbi &lt;device_id&gt; &lt;số&gt; &lt;đơn_vị&gt;\n'
        '  → Duyệt thiết bị\n\n'
        '📊 <b>THỐNG KÊ</b>\n'
        '/thongke — Tổng quan hệ thống\n'
        '/server  — Trạng thái server\n\n'
        '━━━━━━━━━━━━━━━━━━━\n'
        '<i>Đơn vị hợp lệ: phut | tieng | ngay | thang | nam | vinh_vien</i>'
    )
    tg_send(chat_id, msg)


def parse_unit(u):
    """Chuyển đổi đơn vị từ lệnh bot sang định dạng tiếng Việt"""
    mapping = {
        'phut': 'phút', 'phút': 'phút',
        'tieng': 'tiếng', 'tiếng': 'tiếng', 'gio': 'tiếng', 'h': 'tiếng',
        'ngay': 'ngày', 'ngày': 'ngày', 'd': 'ngày',
        'thang': 'tháng', 'tháng': 'tháng', 'm': 'tháng',
        'nam': 'năm', 'năm': 'năm', 'y': 'năm',
        'vinh_vien': 'permanent', 'vinhvien': 'permanent', 'permanent': 'permanent'
    }
    return mapping.get(u.lower(), 'ngày')


def handle_tao_key(chat_id, parts):
    # /taokey 7 ngay 1
    if len(parts) < 4:
        tg_send(chat_id, '⚠️ Cú pháp: /taokey &lt;số&gt; &lt;đơn_vị&gt; &lt;max_thiết_bị&gt;\nVD: /taokey 7 ngay 1')
        return
    try:
        time_val = parts[1]
        time_unit = parse_unit(parts[2])
        max_dev = int(parts[3])
    except Exception:
        tg_send(chat_id, '❌ Tham số không hợp lệ. VD: /taokey 7 ngay 1')
        return

    db = load_db()
    p1 = ''.join(random.choices(string.ascii_uppercase + string.digits, k=3))
    p2 = ''.join(random.choices(string.ascii_uppercase + string.digits, k=3))
    pref_map = {
        'permanent': 'VIP', 'ngày': f'{time_val}DAY', 'phút': f'{time_val}P',
        'tiếng': f'{time_val}H', 'tháng': f'{time_val}M', 'năm': f'{time_val}Y'
    }
    key_name = f"{pref_map.get(time_unit, 'KEY')}-{p1}-{p2}"
    created_at = time.time()
    db[key_name] = {
        'duration_val': int(time_val) if time_unit != 'permanent' else 0,
        'duration_unit': time_unit,
        'max_devices': max_dev,
        'status': 'Chưa kích hoạt',
        'activated_time': None,
        'created_at': created_at,
        'used_devices': {}
    }
    save_db(db)

    han_str = f'{time_val} {time_unit}' if time_unit != 'permanent' else '♾️ Vĩnh viễn'
    msg = (
        f'✅ <b>TẠO KEY THÀNH CÔNG</b>\n'
        f'━━━━━━━━━━━━━━━━━━━\n'
        f'🔑 <b>Mã Key:</b> <code>{key_name}</code>\n'
        f'⏳ <b>Thời hạn:</b> {han_str}\n'
        f'📱 <b>Thiết bị tối đa:</b> {max_dev}\n'
        f'🕐 <b>Ngày tạo:</b> {format_ts(created_at)}\n'
        f'📌 <b>Trạng thái:</b> Chưa kích hoạt\n'
        f'━━━━━━━━━━━━━━━━━━━\n'
        f'💡 Nhấn vào key để copy: <code>{key_name}</code>'
    )
    tg_send(chat_id, msg)


def handle_tao_key_cu(chat_id, parts):
    # /taokeycu VIP-PREMIUM 30 ngay 3
    if len(parts) < 5:
        tg_send(chat_id, '⚠️ Cú pháp: /taokeycu &lt;tên_key&gt; &lt;số&gt; &lt;đơn_vị&gt; &lt;max_tb&gt;\nVD: /taokeycu VIP-PREMIUM 30 ngay 3')
        return
    try:
        key_name = parts[1]
        time_val = parts[2]
        time_unit = parse_unit(parts[3])
        max_dev = int(parts[4])
    except Exception:
        tg_send(chat_id, '❌ Tham số không hợp lệ.')
        return

    db = load_db()
    if key_name in db:
        tg_send(chat_id, f'❌ Key <code>{key_name}</code> đã tồn tại trong hệ thống!')
        return

    created_at = time.time()
    db[key_name] = {
        'duration_val': int(time_val) if time_unit != 'permanent' else 0,
        'duration_unit': time_unit,
        'max_devices': max_dev,
        'status': 'Chưa kích hoạt',
        'activated_time': None,
        'created_at': created_at,
        'used_devices': {}
    }
    save_db(db)

    han_str = f'{time_val} {time_unit}' if time_unit != 'permanent' else '♾️ Vĩnh viễn'
    msg = (
        f'✅ <b>TẠO KEY TÙY CHỈNH THÀNH CÔNG</b>\n'
        f'━━━━━━━━━━━━━━━━━━━\n'
        f'🔑 <b>Mã Key:</b> <code>{key_name}</code>\n'
        f'⏳ <b>Thời hạn:</b> {han_str}\n'
        f'📱 <b>Thiết bị tối đa:</b> {max_dev}\n'
        f'🕐 <b>Ngày tạo:</b> {format_ts(created_at)}\n'
        f'📌 <b>Trạng thái:</b> Chưa kích hoạt\n'
        f'━━━━━━━━━━━━━━━━━━━'
    )
    tg_send(chat_id, msg)


def handle_xoa_key(chat_id, parts):
    if len(parts) < 2:
        tg_send(chat_id, '⚠️ Cú pháp: /xoakey &lt;mã_key&gt;')
        return
    key_name = parts[1]
    db = load_db()
    if key_name not in db or key_name.startswith('___'):
        tg_send(chat_id, f'❌ Key <code>{key_name}</code> không tồn tại!')
        return
    del db[key_name]
    ip_map = db.get('___IP_KEY_MAP___', {})
    to_remove = [ip for ip, k in ip_map.items() if k == key_name]
    for ip in to_remove:
        del ip_map[ip]
    db['___IP_KEY_MAP___'] = ip_map
    save_db(db)
    tg_send(chat_id, f'🗑️ Đã xóa key <code>{key_name}</code> khỏi hệ thống thành công!')


def handle_reset_key(chat_id, parts):
    if len(parts) < 2:
        tg_send(chat_id, '⚠️ Cú pháp: /resetkey &lt;mã_key&gt;')
        return
    key_name = parts[1]
    db = load_db()
    if key_name not in db or key_name.startswith('___'):
        tg_send(chat_id, f'❌ Key <code>{key_name}</code> không tồn tại!')
        return
    db[key_name]['status'] = 'Chưa kích hoạt'
    db[key_name]['activated_time'] = None
    db[key_name]['used_devices'] = {}
    save_db(db)
    tg_send(chat_id, f'🔄 Đã reset key <code>{key_name}</code> về trạng thái <b>Chưa kích hoạt</b>!')


def handle_kiem_tra_key(chat_id, parts):
    if len(parts) < 2:
        tg_send(chat_id, '⚠️ Cú pháp: /kiemtrakey &lt;mã_key&gt;')
        return
    key_name = parts[1]
    db = load_db()
    if key_name not in db or key_name.startswith('___'):
        tg_send(chat_id, f'❌ Key <code>{key_name}</code> không tồn tại!')
        return
    info = normalize_devices(db[key_name])
    check_and_expire(info, db, key_name)
    devs = info.get('used_devices', {})
    now = time.time()

    dev_lines = ''
    for i, (did, exp) in enumerate(devs.items(), 1):
        exp_str = get_time_left_str(exp) if exp != -1 else '♾️ Vĩnh viễn'
        dev_lines += f'  📱 TB#{i}: <code>{did[:20]}...</code> — {exp_str}\n'

    han_str = f"{info['duration_val']} {info['duration_unit']}" if info.get('duration_unit') != 'permanent' else '♾️ Vĩnh viễn'
    status_icon = '✅' if info.get('status') == 'Đã kích hoạt' else ('⏳' if info.get('status') == 'Chưa kích hoạt' else '❌')

    msg = (
        f'🔍 <b>THÔNG TIN KEY</b>\n'
        f'━━━━━━━━━━━━━━━━━━━\n'
        f'🔑 <b>Mã Key:</b> <code>{key_name}</code>\n'
        f'{status_icon} <b>Trạng thái:</b> {info.get("status", "—")}\n'
        f'⏳ <b>Thời hạn:</b> {han_str}\n'
        f'📱 <b>Thiết bị:</b> {len(devs)}/{info.get("max_devices", 1)}\n'
        f'🕐 <b>Ngày tạo:</b> {format_ts(info.get("created_at", 0))}\n'
        f'⚡ <b>Kích hoạt lúc:</b> {format_ts(info.get("activated_time")) if info.get("activated_time") else "Chưa kích hoạt"}\n'
    )
    if dev_lines:
        msg += f'\n<b>Danh sách thiết bị:</b>\n{dev_lines}'
    msg += '━━━━━━━━━━━━━━━━━━━'
    tg_send(chat_id, msg)


def handle_danh_sach_key(chat_id):
    db = load_db()
    now = time.time()
    keys = [(k, v) for k, v in db.items() if not k.startswith('___')]

    if not keys:
        tg_send(chat_id, '📭 Hệ thống chưa có key nào!')
        return

    total = len(keys)
    hoat_dong = sum(1 for k, v in keys if v.get('status') == 'Đã kích hoạt')
    chua_kich = sum(1 for k, v in keys if v.get('status') == 'Chưa kích hoạt')
    het_han = sum(1 for k, v in keys if v.get('status') == 'Hết hạn')

    # Gửi danh sách theo nhóm 20 key
    chunk_size = 20
    chunks = [keys[i:i+chunk_size] for i in range(0, len(keys), chunk_size)]

    header = (
        f'📋 <b>DANH SÁCH KEY ({total} key)</b>\n'
        f'━━━━━━━━━━━━━━━━━━━\n'
        f'✅ Đã KH: {hoat_dong} | ⏳ Chưa KH: {chua_kich} | ❌ Hết hạn: {het_han}\n'
        f'━━━━━━━━━━━━━━━━━━━\n'
    )

    for ci, chunk in enumerate(chunks):
        lines = header if ci == 0 else f'<b>Trang {ci+1}</b>\n'
        for k, v in chunk:
            st = v.get('status', '—')
            icon = '✅' if st == 'Đã kích hoạt' else ('⏳' if st == 'Chưa kích hoạt' else '❌')
            han = f"{v.get('duration_val','?')} {v.get('duration_unit','?')}" if v.get('duration_unit') != 'permanent' else '♾️'
            lines += f'{icon} <code>{k}</code> — {han}\n'
        tg_send(chat_id, lines)


def handle_thong_ke(chat_id):
    db = load_db()
    keys = [(k, v) for k, v in db.items() if not k.startswith('___')]
    now = time.time()
    total = len(keys)
    hoat_dong = sum(1 for k, v in keys if v.get('status') == 'Đã kích hoạt')
    chua_kich = sum(1 for k, v in keys if v.get('status') == 'Chưa kích hoạt')
    het_han = sum(1 for k, v in keys if v.get('status') == 'Hết hạn')
    free_keys = sum(1 for k, v in keys if k.startswith('FREE-'))
    approved_devs = len(db.get('___APPROVED_DEVICES___', {}))
    pending_reqs = sum(1 for r in db.get('___DEVICE_REQUESTS___', {}).values() if r.get('status') == 'pending')

    msg = (
        f'📊 <b>THỐNG KÊ HỆ THỐNG</b>\n'
        f'━━━━━━━━━━━━━━━━━━━\n'
        f'🔑 <b>Tổng số key:</b> {total}\n'
        f'  ✅ Đã kích hoạt: {hoat_dong}\n'
        f'  ⏳ Chưa kích hoạt: {chua_kich}\n'
        f'  ❌ Hết hạn: {het_han}\n'
        f'  🎁 Key Free: {free_keys}\n\n'
        f'📱 <b>Thiết bị đã duyệt:</b> {approved_devs}\n'
        f'📨 <b>Yêu cầu chờ duyệt:</b> {pending_reqs}\n'
        f'━━━━━━━━━━━━━━━━━━━\n'
        f'🕐 Cập nhật lúc: {datetime.now(VN_TZ).strftime("%d/%m/%Y %H:%M:%S")}'
    )
    tg_send(chat_id, msg)


def handle_danh_sach_thiet_bi(chat_id):
    db = load_db()
    approved = db.get('___APPROVED_DEVICES___', {})
    now = time.time()
    if not approved:
        tg_send(chat_id, '📭 Chưa có thiết bị nào được duyệt!')
        return

    lines = f'📱 <b>THIẾT BỊ ĐÃ DUYỆT ({len(approved)})</b>\n━━━━━━━━━━━━━━━━━━━\n'
    for i, (did, dinfo) in enumerate(approved.items(), 1):
        exp = dinfo.get('expiry', -1)
        if exp == -1:
            exp_str = '♾️ Vĩnh viễn'
            icon = '✅'
        elif now > exp:
            exp_str = '❌ Đã hết hạn'
            icon = '❌'
        else:
            exp_str = get_time_left_str(exp)
            icon = '✅'
        short_id = did[:24] + '...' if len(did) > 24 else did
        lines += f'{icon} #{i}: <code>{short_id}</code>\n   ⏳ {exp_str}\n'
        if i % 20 == 0:
            tg_send(chat_id, lines)
            lines = ''

    if lines:
        tg_send(chat_id, lines)


def handle_xoa_thiet_bi(chat_id, parts):
    if len(parts) < 2:
        tg_send(chat_id, '⚠️ Cú pháp: /xoathietbi &lt;device_id&gt;')
        return
    device_id = parts[1]
    db = load_db()
    approved = db.get('___APPROVED_DEVICES___', {})
    if device_id not in approved:
        tg_send(chat_id, f'❌ Device ID <code>{device_id[:20]}...</code> không tồn tại!')
        return
    del approved[device_id]
    db['___APPROVED_DEVICES___'] = approved
    save_db(db)
    tg_send(chat_id, f'🗑️ Đã xóa thiết bị <code>{device_id[:24]}...</code> khỏi danh sách duyệt!')


def handle_duyet_thiet_bi(chat_id, parts):
    # /duyetthietbi <device_id> <so> <don_vi>
    if len(parts) < 4:
        tg_send(chat_id, '⚠️ Cú pháp: /duyetthietbi &lt;device_id&gt; &lt;số&gt; &lt;đơn_vị&gt;\nVD: /duyetthietbi DEV-ABC123 7 ngay')
        return
    device_id = parts[1]
    try:
        val_int = int(parts[2])
        unit = parse_unit(parts[3])
    except Exception:
        tg_send(chat_id, '❌ Tham số không hợp lệ.')
        return

    db = load_db()
    now = time.time()
    sec = calc_seconds(val_int, unit)
    expiry = -1 if sec == -1 else (now + sec)
    approved = db.get('___APPROVED_DEVICES___', {})
    approved[device_id] = {
        'expiry': expiry,
        'approved_at': now,
        'val': val_int,
        'unit': unit,
        'note': 'Duyệt qua bot Telegram',
        'ip': 'Bot'
    }
    db['___APPROVED_DEVICES___'] = approved
    save_db(db)

    exp_str = f'{val_int} {unit}' if unit != 'permanent' else '♾️ Vĩnh viễn'
    tg_send(chat_id, f'✅ Đã duyệt thiết bị\n<code>{device_id[:32]}...</code>\nThời hạn: <b>{exp_str}</b>')


def handle_them_thiet_bi(chat_id, parts):
    handle_duyet_thiet_bi(chat_id, parts)


def handle_key_hoat_dong(chat_id):
    db = load_db()
    keys = [(k, v) for k, v in db.items() if not k.startswith('___') and v.get('status') == 'Đã kích hoạt']
    if not keys:
        tg_send(chat_id, '📭 Không có key nào đang hoạt động!')
        return
    lines = f'✅ <b>KEY ĐANG HOẠT ĐỘNG ({len(keys)})</b>\n━━━━━━━━━━━━━━━━━━━\n'
    for k, v in keys:
        han = f"{v.get('duration_val','?')} {v.get('duration_unit','?')}" if v.get('duration_unit') != 'permanent' else '♾️'
        devs = len(v.get('used_devices', {}))
        lines += f'✅ <code>{k}</code>\n   ⏳ {han} | 📱 {devs}/{v.get("max_devices",1)} TB\n'
    tg_send(chat_id, lines)


def handle_key_chua_kich(chat_id):
    db = load_db()
    keys = [(k, v) for k, v in db.items() if not k.startswith('___') and v.get('status') == 'Chưa kích hoạt']
    if not keys:
        tg_send(chat_id, '📭 Không có key nào chưa kích hoạt!')
        return
    lines = f'⏳ <b>KEY CHƯA KÍCH HOẠT ({len(keys)})</b>\n━━━━━━━━━━━━━━━━━━━\n'
    for k, v in keys:
        han = f"{v.get('duration_val','?')} {v.get('duration_unit','?')}" if v.get('duration_unit') != 'permanent' else '♾️'
        lines += f'⏳ <code>{k}</code> — {han}\n'
    tg_send(chat_id, lines)


def handle_key_het_han(chat_id):
    db = load_db()
    keys = [(k, v) for k, v in db.items() if not k.startswith('___') and v.get('status') == 'Hết hạn']
    if not keys:
        tg_send(chat_id, '📭 Không có key nào hết hạn!')
        return
    lines = f'❌ <b>KEY HẾT HẠN ({len(keys)})</b>\n━━━━━━━━━━━━━━━━━━━\n'
    for k, v in keys:
        lines += f'❌ <code>{k}</code>\n'
    tg_send(chat_id, lines)


def handle_xoa_het_han(chat_id):
    db = load_db()
    to_delete = [k for k, v in db.items() if not k.startswith('___') and v.get('status') == 'Hết hạn']
    if not to_delete:
        tg_send(chat_id, '📭 Không có key hết hạn nào để xóa!')
        return
    for k in to_delete:
        del db[k]
    save_db(db)
    tg_send(chat_id, f'🗑️ Đã xóa <b>{len(to_delete)}</b> key hết hạn khỏi hệ thống!')


def handle_server_info(chat_id):
    db_size = 0
    if os.path.exists(DB_FILE):
        db_size = os.path.getsize(DB_FILE)
    db = load_db()
    total_keys = sum(1 for k in db if not k.startswith('___'))
    msg = (
        f'🖥️ <b>TRẠNG THÁI SERVER</b>\n'
        f'━━━━━━━━━━━━━━━━━━━\n'
        f'🟢 <b>Server:</b> Đang hoạt động\n'
        f'🗄️ <b>DB File:</b> <code>{DB_FILE}</code>\n'
        f'📦 <b>DB Size:</b> {db_size/1024:.1f} KB\n'
        f'🔑 <b>Tổng key:</b> {total_keys}\n'
        f'🕐 <b>Thời gian:</b> {datetime.now(VN_TZ).strftime("%d/%m/%Y %H:%M:%S")}\n'
        f'━━━━━━━━━━━━━━━━━━━'
    )
    tg_send(chat_id, msg)


# ============================================================
# BOT POLLING — Chạy trong thread riêng khi không có webhook
# ============================================================
def start_bot_polling():
    """Chạy polling bot Telegram trong background thread"""
    offset = 0
    while True:
        try:
            resp = req_lib.get(
                f'{TG_API}/getUpdates',
                params={'offset': offset, 'timeout': 30, 'allowed_updates': ['message']},
                timeout=35
            )
            if resp.ok:
                updates = resp.json().get('result', [])
                for update in updates:
                    offset = update['update_id'] + 1
                    threading.Thread(target=handle_tg_update, args=(update,), daemon=True).start()
        except Exception:
            time.sleep(5)


# ============================================================
# HTML TEMPLATES
# ============================================================
HTML_P1 = """<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no">
<title>Server Key Premium</title>
<link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.4.0/css/all.min.css">
<style>
@import url('https://fonts.googleapis.com/css2?family=Orbitron:wght@500;700;900&family=Inter:wght@400;500;600;700;800&display=swap');
:root {
  --bg: #060b14;
  --panel: rgba(10, 16, 28, 0.92);
  --card: rgba(14, 22, 38, 0.85);
  --border: rgba(0, 200, 255, 0.12);
  --border-h: rgba(0, 200, 255, 0.35);
  --blue: #00c8ff;
  --purple: #a855f7;
  --grad: linear-gradient(135deg, #00c8ff, #a855f7);
  --muted: #6b7a99;
  --text: #e2e8f0;
  --danger: #f43f5e;
  --success: #10d98a;
  --warn: #f59e0b;
}
* { box-sizing: border-box; margin: 0; padding: 0; }
body { background: var(--bg); color: var(--text); font-family: 'Inter', sans-serif; height: 100vh; width: 100vw; display: flex; justify-content: center; align-items: center; overflow: hidden; position: relative; }
#network-canvas { position: fixed; inset: 0; z-index: 0; pointer-events: none; }
#startupLoading { position: fixed; inset: 0; background: var(--bg); z-index: 9999; display: flex; flex-direction: column; justify-content: center; align-items: center; gap: 18px; }
.startup-title { font-family: 'Orbitron', sans-serif; font-size: 1.3rem; font-weight: 900; color: var(--blue); letter-spacing: 2px; text-shadow: 0 0 20px rgba(0,200,255,0.5); }
.progress-wrap { width: min(340px, 80vw); }
.progress-track { width: 100%; height: 10px; background: rgba(255,255,255,0.06); border-radius: 99px; overflow: hidden; border: 1px solid rgba(0,200,255,0.2); }
.progress-fill { height: 100%; width: 0%; background: linear-gradient(90deg, #0ff 0%, #00c8ff 30%, #7c3aed 70%, #a855f7 100%); border-radius: 99px; transition: width 0.12s linear; box-shadow: 0 0 10px rgba(0,200,255,0.6); position: relative; }
.progress-fill::after { content:''; position:absolute; right:0; top:0; bottom:0; width:18px; background: rgba(255,255,255,0.35); border-radius:99px; filter:blur(4px); }
.progress-pct { text-align: center; font-size: 0.82rem; font-weight: 800; background: var(--grad); -webkit-background-clip: text; -webkit-text-fill-color: transparent; margin-top: 8px; letter-spacing: 1px; }
.vip-badge { position: fixed; top: 16px; right: 16px; z-index: 200; background: linear-gradient(135deg, #9f1df5, #00c8ff); padding: 7px 14px; border-radius: 20px; font-size: 0.72rem; font-weight: 800; color: #fff; display: flex; align-items: center; gap: 6px; box-shadow: 0 0 20px rgba(168, 85, 247, 0.45); letter-spacing: 0.4px; text-transform: uppercase; animation: badgePulse 2.5s ease infinite; }
@keyframes badgePulse { 0%, 100% { box-shadow: 0 0 15px rgba(0,200,255,0.4); } 50% { box-shadow: 0 0 28px rgba(168,85,247,0.7); } }
.hamburger { position: fixed; top: 16px; left: 20px; z-index: 200; cursor: pointer; display: flex; flex-direction: column; gap: 5px; padding: 6px; }
.hamburger span { display: block; width: 26px; height: 2.5px; border-radius: 4px; background: var(--blue); transition: all 0.3s ease; box-shadow: 0 0 8px rgba(0,200,255,0.5); }
.hamburger span:nth-child(2) { width: 18px; background: var(--purple); }
.hamburger.open span:nth-child(1) { transform: translateY(7.5px) rotate(45deg); }
.hamburger.open span:nth-child(2) { opacity: 0; }
.hamburger.open span:nth-child(3) { transform: translateY(-7.5px) rotate(-45deg); }
.nav-dropdown { position: fixed; top: 58px; left: 16px; z-index: 199; background: rgba(8, 14, 26, 0.98); border: 1px solid var(--border-h); border-radius: 16px; padding: 8px; min-width: 210px; backdrop-filter: blur(20px); box-shadow: 0 12px 40px rgba(0,0,0,0.6); display: none; flex-direction: column; gap: 4px; }
.nav-dropdown.show { display: flex; animation: navIn 0.3s cubic-bezier(0.175,0.885,0.32,1.275); }
@keyframes navIn { from { opacity: 0; transform: translateY(-10px) scale(0.95); } to { opacity: 1; transform: translateY(0) scale(1); } }
.nav-item { padding: 11px 14px; border: none; background: transparent; color: var(--muted); font-size: 0.83rem; font-weight: 600; cursor: pointer; border-radius: 10px; text-align: left; display: flex; align-items: center; gap: 10px; transition: all 0.2s ease; font-family: 'Inter', sans-serif; }
.nav-item i { width: 16px; text-align: center; font-size: 0.9rem; }
.nav-item:hover { color: var(--text); background: rgba(255,255,255,0.06); }
.nav-item.active { background: var(--grad); color: #000; font-weight: 800; }
.nav-item.active i { color: #000; }
.nav-divider { height: 1px; background: rgba(255,255,255,0.07); margin: 4px 0; }
.nav-item-logout { color: var(--danger) !important; }
.nav-item-logout:hover { background: rgba(244,63,94,0.1) !important; color: #ff6b81 !important; }
.panel { width: min(500px, 94vw); height: 90vh; background: var(--panel); border: 1px solid var(--border); border-radius: 22px; backdrop-filter: blur(30px); box-shadow: 0 30px 80px rgba(0,0,0,0.85), inset 0 1px 0 rgba(255,255,255,0.04); display: flex; flex-direction: column; overflow: hidden; position: relative; z-index: 5; }
.load-overlay { position: absolute; inset: 0; background: rgba(3,6,12,0.85); z-index: 50; display: none; flex-direction: column; justify-content: center; align-items: center; gap: 14px; border-radius: 22px; }
.spinner { width: 36px; height: 36px; border: 3px solid rgba(0,200,255,0.15); border-top-color: var(--blue); border-radius: 50%; animation: spin 0.8s linear infinite; }
.spinner-sm { width: 24px; height: 24px; border: 2px solid rgba(0,200,255,0.15); border-top-color: var(--blue); border-radius: 50%; animation: spin 0.8s linear infinite; margin: 0 auto; }
@keyframes spin { to { transform: rotate(360deg); } }
.login-overlay { position: absolute; inset: 0; background: rgba(3, 6, 12, 0.96); z-index: 100; display: flex; justify-content: center; align-items: center; backdrop-filter: blur(15px); border-radius: 22px; }
.login-card { width: min(360px, 92%); padding: 36px 28px; background: var(--card); border: 1px solid var(--border-h); border-radius: 20px; text-align: center; box-shadow: 0 0 50px rgba(0,200,255,0.1); }
.login-logo { width: 52px; height: 52px; background: var(--grad); border-radius: 50%; display: flex; align-items: center; justify-content: center; margin: 0 auto 18px; font-size: 1.3rem; color: #000; box-shadow: 0 0 25px rgba(0,200,255,0.4); }
.login-title { font-family: 'Orbitron', sans-serif; font-size: 1.2rem; font-weight: 900; margin-bottom: 6px; background: var(--grad); -webkit-background-clip: text; -webkit-text-fill-color: transparent; }
.login-sub { font-size: 0.78rem; color: var(--muted); margin-bottom: 24px; font-weight: 500; }
.login-err { background: rgba(244,63,94,0.08); border: 1px solid rgba(244,63,94,0.25); color: #fb7185; padding: 10px 12px; border-radius: 10px; font-size: 0.82rem; margin-bottom: 16px; display: none; text-align: left; }
.panel-header { padding: 0 20px; border-bottom: 1px solid rgba(255,255,255,0.04); display: flex; justify-content: center; align-items: center; height: 64px; flex-shrink: 0; }
.panel-title { font-family: 'Orbitron', sans-serif; font-size: 1rem; font-weight: 900; color: #fff; letter-spacing: 1.5px; }
.panel-body { flex: 1; overflow-y: auto; padding: 16px; padding-bottom: 70px; }
.panel-body::-webkit-scrollbar { width: 3px; }
.panel-body::-webkit-scrollbar-thumb { background: rgba(0,200,255,0.2); border-radius: 10px; }
.tab { display: none; }
.tab.active { display: block; animation: tabIn 0.42s cubic-bezier(0.22, 1, 0.36, 1) both; }
@keyframes tabIn { from { opacity: 0; transform: translateY(16px) scale(0.985); } to { opacity: 1; transform: translateY(0) scale(1); } }
.card { background: var(--card); border: 1px solid var(--border); border-radius: 16px; padding: 18px; margin-bottom: 14px; }
.card-title { font-size: 0.88rem; font-weight: 800; color: #fff; display: flex; align-items: center; gap: 8px; margin-bottom: 16px; }
.card-title i { color: var(--blue); font-size: 0.95rem; }
.fg { margin-bottom: 13px; }
.fg label { display: block; font-size: 0.73rem; font-weight: 700; color: var(--muted); text-transform: uppercase; letter-spacing: 0.5px; margin-bottom: 7px; }
.fg input, .fg select { width: 100%; padding: 12px 14px; background: rgba(4, 8, 16, 0.8); border: 1px solid rgba(255,255,255,0.08); border-radius: 11px; color: var(--text); font-size: 0.88rem; font-weight: 500; transition: 0.2s; outline: none; font-family: 'Inter', sans-serif; }
.fg input:focus, .fg select:focus { border-color: var(--blue); box-shadow: 0 0 0 3px rgba(0,200,255,0.1); }
.fg select option { background: #0a0e1a; }
.radio-row { display: flex; gap: 10px; }
.radio-opt { flex: 1; padding: 11px 12px; background: rgba(4,8,16,0.8); border: 1px solid rgba(255,255,255,0.08); border-radius: 11px; cursor: pointer; display: flex; align-items: center; gap: 8px; font-size: 0.82rem; font-weight: 600; color: var(--muted); transition: 0.2s; }
.radio-opt:has(input:checked) { border-color: var(--blue); color: var(--blue); background: rgba(0,200,255,0.06); }
.radio-opt input { width: 14px; height: 14px; accent-color: var(--blue); }
.btn { display: inline-flex; align-items: center; justify-content: center; gap: 7px; padding: 13px 18px; border: none; border-radius: 11px; font-weight: 800; font-size: 0.88rem; cursor: pointer; transition: all 0.2s ease; font-family: 'Inter', sans-serif; letter-spacing: 0.3px; }
.btn-primary { background: var(--grad); color: #000; width: 100%; margin-top: 6px; }
.btn-primary:hover { transform: translateY(-2px); box-shadow: 0 8px 25px rgba(0,200,255,0.35); }
.btn-danger { background: linear-gradient(135deg, #f43f5e, #fb923c); color: #fff; width: 100%; margin-top: 6px; }
.btn-sm { padding: 6px 10px; font-size: 0.73rem; border-radius: 7px; border: 1px solid transparent; background: transparent; cursor: pointer; font-weight: 700; font-family: 'Inter', sans-serif; transition: 0.2s; }
.btn-sm-blue { color: var(--blue); border-color: rgba(0,200,255,0.3); background: rgba(0,200,255,0.06); }
.btn-sm-blue:hover { background: rgba(0,200,255,0.15); }
.btn-sm-warn { color: var(--warn); border-color: rgba(245,158,11,0.3); background: rgba(245,158,11,0.06); }
.btn-sm-warn:hover { background: rgba(245,158,11,0.15); }
.btn-sm-red { color: var(--danger); border-color: rgba(244,63,94,0.3); background: rgba(244,63,94,0.06); }
.btn-sm-red:hover { background: rgba(244,63,94,0.15); }
.btn-sm-green { color: var(--success); border-color: rgba(16,217,138,0.3); background: rgba(16,217,138,0.06); }
.btn-sm-green:hover { background: rgba(16,217,138,0.15); }
.badge { display: inline-flex; align-items: center; gap: 4px; padding: 4px 9px; border-radius: 20px; font-size: 0.72rem; font-weight: 800; }
.badge-yes { background: rgba(16,217,138,0.12); color: var(--success); border: 1px solid rgba(16,217,138,0.25); }
.badge-no { background: rgba(244,63,94,0.12); color: var(--danger); border: 1px solid rgba(244,63,94,0.25); }
.badge-warn { background: rgba(245,158,11,0.12); color: var(--warn); border: 1px solid rgba(245,158,11,0.25); }
.tbl-wrap { width: 100%; overflow-x: auto; border-radius: 12px; border: 1px solid var(--border); }
table { width: 100%; border-collapse: collapse; font-size: 0.78rem; }
th { padding: 11px 12px; background: rgba(4,8,16,0.9); color: var(--blue); font-weight: 700; text-transform: uppercase; font-size: 0.7rem; letter-spacing: 0.5px; white-space: nowrap; }
td { padding: 11px 12px; border-top: 1px solid rgba(255,255,255,0.03); vertical-align: middle; }
tr:hover td { background: rgba(255,255,255,0.02); }
.key-val { font-weight: 800; color: #fff; font-family: 'Orbitron', sans-serif; font-size: 0.72rem; letter-spacing: 0.5px; }
.td-actions { display: flex; gap: 5px; flex-wrap: wrap; }
.info-row { display: flex; justify-content: space-between; align-items: center; padding: 10px 0; border-bottom: 1px solid rgba(255,255,255,0.05); font-size: 0.84rem; }
.info-row:last-child { border-bottom: none; }
.info-label { color: var(--muted); font-weight: 600; }
.info-val { color: var(--text); font-weight: 700; text-align: right; }
.ip-box { background: rgba(0,200,255,0.04); border: 1px solid var(--border-h); border-radius: 14px; padding: 14px; margin-top: 12px; font-size: 0.82rem; line-height: 1.7; }
.ip-box .ip-header { font-weight: 800; color: var(--blue); display: flex; align-items: center; gap: 6px; margin-bottom: 8px; font-size: 0.83rem; text-transform: uppercase; letter-spacing: 0.5px; }
.ip-field { display: flex; justify-content: space-between; padding: 5px 0; border-bottom: 1px solid rgba(255,255,255,0.04); }
.ip-field:last-child { border-bottom: none; }
.ip-key { color: var(--muted); font-size: 0.78rem; }
.ip-val { color: var(--text); font-weight: 700; font-size: 0.82rem; }
.music-player-card { background: linear-gradient(160deg, rgba(4,8,20,0.98), rgba(10,4,28,0.98)); border: 1px solid rgba(0,200,255,0.25); border-radius: 20px; padding: 16px; margin-bottom: 14px; overflow: hidden; position: relative; }
.music-player-card::before { content:''; position:absolute; inset:0; background:radial-gradient(ellipse at 50% 0%, rgba(0,200,255,0.07) 0%, transparent 70%); pointer-events:none; }
.dj-header { display:flex; align-items:center; gap:8px; margin-bottom:12px; }
.dj-header-title { font-family:'Orbitron',sans-serif; font-size:0.78rem; font-weight:900; color:var(--blue); text-transform:uppercase; letter-spacing:2px; }
.dj-eq-bars { display:flex; align-items:flex-end; gap:2px; height:18px; margin-left:auto; }
.dj-eq-bar { width:3px; border-radius:2px; background:var(--blue); opacity:0.25; transform-origin:bottom; }
.dj-eq-bar.active { opacity:1; animation:eqAnim 0.55s ease-in-out infinite alternate; }
@keyframes eqAnim { from{transform:scaleY(0.25)} to{transform:scaleY(1)} }
.dj-tracks { display:flex; gap:7px; margin-bottom:13px; }
.dj-track-btn { flex:1; padding:8px 5px; border-radius:10px; border:1px solid rgba(255,255,255,0.07); background:rgba(0,0,0,0.3); cursor:pointer; transition:0.2s; text-align:center; min-width:0; }
.dj-track-btn .dt-num { font-family:'Orbitron',sans-serif; font-size:0.6rem; font-weight:900; color:var(--muted); margin-bottom:3px; }
.dj-track-btn .dt-name { font-size:0.72rem; font-weight:700; color:var(--muted); white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.dj-track-btn:hover { border-color:rgba(0,200,255,0.3); background:rgba(0,200,255,0.05); }
.dj-track-btn.playing { border-color:var(--blue); background:rgba(0,200,255,0.1); box-shadow:0 0 14px rgba(0,200,255,0.18); }
.dj-track-btn.playing .dt-num { color:var(--blue); }
.dj-track-btn.playing .dt-name { color:#fff; font-weight:800; }
.dj-main { display:flex; align-items:center; gap:14px; margin-bottom:13px; }
.vinyl { width:62px; height:62px; border-radius:50%; background:radial-gradient(circle at 50% 50%, #1a1a2e 0%, #16213e 30%, #0f3460 55%, #1a1a2e 70%, #000 100%); position:relative; flex-shrink:0; box-shadow:0 0 20px rgba(0,200,255,0.2); }
.vinyl.spinning { animation:vinylSpin 3s linear infinite; }
@keyframes vinylSpin { to{transform:rotate(360deg)} }
.vinyl-c { position:absolute; top:50%; left:50%; transform:translate(-50%,-50%); width:16px; height:16px; border-radius:50%; background:linear-gradient(135deg,#00c8ff,#a855f7); display:flex; align-items:center; justify-content:center; }
.dj-info { flex:1; min-width:0; }
.music-title-text { font-weight:800; color:#fff; font-size:0.9rem; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.music-status-text { font-size:0.75rem; color:var(--muted); margin-top:3px; }
.dj-controls { display:flex; align-items:center; justify-content:center; gap:10px; margin-bottom:12px; }
.ctrl-btn { width:36px; height:36px; border-radius:50%; background:rgba(0,200,255,0.08); border:1px solid rgba(0,200,255,0.2); color:var(--blue); font-size:0.8rem; cursor:pointer; display:flex; align-items:center; justify-content:center; transition:0.2s; }
.ctrl-btn:hover { background:rgba(0,200,255,0.18); transform:scale(1.1); }
.play-btn { width:52px; height:52px; border-radius:50%; background:var(--grad); border:none; color:#000; font-size:1rem; cursor:pointer; display:flex; align-items:center; justify-content:center; transition:0.2s; box-shadow:0 0 20px rgba(0,200,255,0.35); }
.play-btn:hover { transform:scale(1.1); box-shadow:0 0 30px rgba(0,200,255,0.5); }
.music-seek-wrap { display:flex; flex-direction:column; gap:4px; }
.seek-bar { width:100%; height:4px; -webkit-appearance:none; appearance:none; background:rgba(255,255,255,0.1); border-radius:99px; outline:none; cursor:pointer; }
.seek-bar::-webkit-slider-thumb { -webkit-appearance:none; width:14px; height:14px; border-radius:50%; background:var(--blue); cursor:pointer; }
.seek-times { display:flex; justify-content:space-between; font-size:0.7rem; color:var(--muted); }
.social-btn { display:flex; align-items:center; gap:12px; padding:13px 14px; border-radius:12px; text-decoration:none; margin-bottom:8px; transition:0.2s; border:1px solid rgba(255,255,255,0.06); }
.social-btn:hover { transform:translateX(4px); border-color:rgba(255,255,255,0.14); }
.social-tg { background:rgba(0,136,204,0.08); } .social-tt { background:rgba(0,0,0,0.3); } .social-yt { background:rgba(255,0,0,0.08); } .social-fb { background:rgba(24,119,242,0.08); }
.s-icon { width:36px; height:36px; border-radius:10px; display:flex; align-items:center; justify-content:center; font-size:1rem; flex-shrink:0; }
.social-tg .s-icon { background:rgba(0,136,204,0.2); color:#0088cc; } .social-tt .s-icon { background:rgba(255,255,255,0.1); color:#fff; } .social-yt .s-icon { background:rgba(255,0,0,0.15); color:#ff0000; } .social-fb .s-icon { background:rgba(24,119,242,0.2); color:#1877f2; }
.s-text { flex:1; min-width:0; }
.s-label { display:block; font-size:0.68rem; font-weight:600; color:var(--muted); text-transform:uppercase; margin-bottom:1px; }
.s-name { display:block; font-size:0.85rem; font-weight:700; color:var(--text); white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.s-arrow { color:var(--muted); font-size:0.8rem; }
.input-with-icon { position:relative; }
.input-with-icon i { position:absolute; left:13px; top:50%; transform:translateY(-50%); color:var(--muted); font-size:0.9rem; pointer-events:none; }
.change-pass-card { background:var(--card); border:1px solid var(--border); border-radius:16px; padding:20px; }
.change-pass-header { text-align:center; margin-bottom:18px; }
.change-pass-icon { width:44px; height:44px; background:var(--grad); border-radius:50%; display:flex; align-items:center; justify-content:center; margin:0 auto 10px; font-size:1rem; color:#000; }
.change-pass-title { font-family:'Orbitron',sans-serif; font-size:0.9rem; font-weight:900; color:#fff; margin-bottom:4px; }
.change-pass-sub { font-size:0.75rem; color:var(--muted); }
.change-pass-warn { background:rgba(16,217,138,0.06); border:1px solid rgba(16,217,138,0.2); border-radius:10px; padding:9px 13px; font-size:0.78rem; color:var(--success); margin-bottom:16px; display:flex; align-items:flex-start; gap:8px; }
.result-box { background:rgba(4,8,16,0.8); border:1px solid var(--border); border-radius:14px; padding:16px; }
.result-title { font-size:0.8rem; font-weight:800; color:var(--blue); text-transform:uppercase; letter-spacing:0.5px; margin-bottom:12px; display:flex; align-items:center; gap:7px; }
.dev-row { background:rgba(168,85,247,0.05); border:1px solid rgba(168,85,247,0.15); border-radius:10px; padding:10px 12px; margin-top:8px; }
.free-cd { font-size:0.8rem; }
.free-link-box { background:rgba(16,217,138,0.05); border:1px solid rgba(16,217,138,0.2); border-radius:12px; padding:14px; margin-top:12px; display:flex; flex-direction:column; gap:8px; }
.free-link-label { font-size:0.75rem; color:var(--success); font-weight:700; }
.free-link-input { width:100%; padding:10px 12px; background:rgba(0,0,0,0.4); border:1px solid rgba(16,217,138,0.25); border-radius:9px; color:var(--success); font-size:0.82rem; font-family:'Orbitron',sans-serif; outline:none; }
.check-ip-result { display:none; background:rgba(4,8,16,0.8); border:1px solid var(--border); border-radius:14px; padding:14px; margin-top:12px; }
.ip-info-grid { display:grid; grid-template-columns:1fr 1fr; gap:8px; }
.ip-info-cell { background:rgba(0,0,0,0.3); border-radius:10px; padding:10px; }
.ip-info-cell.full-width { grid-column:1/-1; }
.ic-label { font-size:0.65rem; color:var(--muted); font-weight:700; text-transform:uppercase; margin-bottom:3px; }
.ic-val { font-size:0.84rem; font-weight:700; color:var(--text); }
.badge-pending { background:rgba(245,158,11,0.12); color:var(--warn); border:1px solid rgba(245,158,11,0.25); padding:4px 9px; border-radius:20px; font-size:0.72rem; font-weight:800; display:inline-flex; align-items:center; gap:4px; }
.dev-req-card { background:rgba(168,85,247,0.04); border:1px solid rgba(168,85,247,0.15); border-radius:12px; padding:13px; margin-bottom:8px; }
.dev-req-device { font-size:0.8rem; font-weight:700; color:var(--text); margin-bottom:7px; display:flex; align-items:flex-start; gap:8px; word-break:break-all; }
.dev-req-meta { display:flex; flex-wrap:wrap; gap:6px; margin-bottom:9px; }
.dev-req-meta span { font-size:0.72rem; color:var(--muted); background:rgba(255,255,255,0.04); padding:3px 8px; border-radius:7px; display:flex; align-items:center; gap:5px; }
.dev-req-actions { display:flex; gap:6px; flex-wrap:wrap; align-items:center; }
.dev-empty { text-align:center; color:var(--muted); padding:20px; font-size:0.83rem; display:flex; flex-direction:column; align-items:center; gap:8px; }
.dev-empty i { font-size:1.4rem; opacity:0.4; }
.device-uuid-card { background:linear-gradient(135deg,rgba(0,200,255,0.06),rgba(168,85,247,0.06)); border:1px solid rgba(0,200,255,0.2); border-radius:14px; padding:14px; margin-bottom:14px; }
.device-uuid-title { font-size:0.75rem; font-weight:800; color:var(--blue); text-transform:uppercase; letter-spacing:0.5px; margin-bottom:8px; display:flex; align-items:center; gap:6px; }
.device-uuid-val { font-family:'Orbitron',sans-serif; font-size:0.72rem; color:var(--success); word-break:break-all; background:rgba(0,0,0,0.4); padding:10px 12px; border-radius:9px; border:1px dashed rgba(16,217,138,0.3); letter-spacing:0.5px; }
</style>"""

HTML_P2 = """
<body>
<canvas id="network-canvas"></canvas>
<div class="vip-badge"><i class="fa-solid fa-crown"></i> ADMIN VĂN KHÁNH</div>
<div id="startupLoading">
  <div class="startup-title">ĐANG KẾT NỐI SERVER...</div>
  <div class="progress-wrap">
    <div class="progress-track"><div class="progress-fill" id="pfill"></div></div>
    <div class="progress-pct" id="ppct">0%</div>
  </div>
  <div style="font-size:0.75rem; color: var(--muted); margin-top: 4px;">Vui lòng chờ trong giây lát</div>
</div>
<script>
(function(){
  var p=0,tgt=0,si=0;
  var steps=[[22,280],[48,420],[68,500],[83,380],[93,450],[98,300],[100,180]];
  function nextStep(){ if(si>=steps.length)return; tgt=steps[si][0]; setTimeout(nextStep,steps[si][1]); si++; }
  nextStep();
  function tick(){
    if(p<tgt){p=Math.min(tgt,p+1.5);}
    var d=Math.min(100,Math.floor(p));
    document.getElementById('pfill').style.width=d+'%';
    document.getElementById('ppct').innerText=d+'%';
    if(d<100){requestAnimationFrame(tick);}
    else{setTimeout(function(){document.getElementById('startupLoading').style.display='none';},420);}
  }
  requestAnimationFrame(tick);
})();
</script>
{% if session.get('is_admin') %}
<div class="hamburger" id="hbg" onclick="toggleMenu()"><span></span><span></span><span></span></div>
<div class="nav-dropdown" id="navDrop">
  <button class="nav-item active" onclick="sw('trangchu')"><i class="fa-solid fa-house"></i> Trang Chủ</button>
  <button class="nav-item" onclick="sw('taokhoa')"><i class="fa-solid fa-plus-circle"></i> Tạo Khóa Mới</button>
  <button class="nav-item" onclick="sw('database')"><i class="fa-solid fa-database"></i> Quản Lý Keys</button>
  <button class="nav-item" onclick="sw('checkkey')"><i class="fa-solid fa-shield-halved"></i> Kiểm Tra Key</button>
  <button class="nav-item" onclick="sw('keyfree')"><i class="fa-solid fa-gift"></i> Key Free</button>
  <button class="nav-item" onclick="sw('quyenriengtu')"><i class="fa-solid fa-lock"></i> Bảo Mật</button>
  <button class="nav-item" onclick="sw('checkip')"><i class="fa-solid fa-magnifying-glass-location"></i> Check IP</button>
  <button class="nav-item" onclick="sw('devicereview')"><i class="fa-solid fa-mobile-screen-button"></i> Duyệt Thiết Bị</button>
  <button class="nav-item" onclick="sw('settings')"><i class="fa-solid fa-gear"></i> Settings</button>
  <div class="nav-divider"></div>
  <button class="nav-item" onclick="window.open('/check-ip-key','_blank')"><i class="fa-solid fa-network-wired"></i> Check IP Key</button>
  <a href="/logout" class="nav-item nav-item-logout" style="text-decoration:none;"><i class="fa-solid fa-arrow-right-from-bracket"></i> Đăng Xuất</a>
</div>
{% endif %}
<div class="panel">
  <div class="load-overlay" id="loadOverlay"><div class="spinner"></div><div style="font-size:0.82rem; color:var(--blue); font-weight:800;">ĐANG XỬ LÝ...</div></div>
  {% if not session.get('is_admin') %}
  <div class="login-overlay">
    <div class="login-card">
      <div class="login-logo"><i class="fa-solid fa-shield-halved"></i></div>
      <div class="login-title">SYSTEM LOGIN</div>
      <div class="login-sub">Nhập thông tin quản trị để tiếp tục</div>
      <div class="login-err" id="loginErr"></div>
      <div id="loginSpinner" style="display:none; padding:16px 0;"><div class="spinner" style="margin:auto;"></div></div>
      <form id="loginForm">
        <div class="fg" style="text-align:left;">
          <label>Tài khoản</label>
          <div class="input-with-icon"><i class="fa-solid fa-user"></i><input type="text" id="lu" required placeholder="Nhập tài khoản" style="padding-left:38px;"></div>
        </div>
        <div class="fg" style="text-align:left;">
          <label>Mật khẩu</label>
          <div class="input-with-icon"><i class="fa-solid fa-key"></i><input type="password" id="lp" required placeholder="Nhập mật khẩu" style="padding-left:38px;"></div>
        </div>
        <button type="submit" class="btn btn-primary"><i class="fa-solid fa-right-to-bracket"></i> ĐĂNG NHẬP</button>
      </form>
    </div>
  </div>
  {% endif %}
  <div class="panel-header"><div class="panel-title">SERVER KEY SYSTEM</div></div>
  <div class="panel-body">"""

HTML_P3 = """
    <!-- TAB TRANG CHU -->
    <div id="tab-trangchu" class="tab active">
      <!-- Device UUID Card — hiển thị Device ID ổn định của trình duyệt này -->
      <div class="device-uuid-card">
        <div class="device-uuid-title"><i class="fa-solid fa-fingerprint"></i> Device ID Ổn Định Của Bạn</div>
        <div class="device-uuid-val" id="myDeviceUUID">Đang tạo...</div>
        <div style="display:flex;gap:8px;margin-top:8px;">
          <button class="btn-sm btn-sm-blue" onclick="copyText(document.getElementById('myDeviceUUID').innerText, this)" style="font-size:0.7rem;"><i class="fa-solid fa-copy"></i> Copy ID</button>
          <span style="font-size:0.68rem;color:var(--muted);align-self:center;">ID này ổn định — dùng để xác thực thiết bị</span>
        </div>
      </div>
      <div class="card">
        <div class="card-title"><i class="fa-solid fa-link"></i> Mạng Xã Hội Admin</div>
        <a href="https://t.me/vkhanh3010" target="_blank" class="social-btn social-tg">
          <div class="s-icon"><i class="fa-brands fa-telegram"></i></div>
          <div class="s-text"><span class="s-label">Liên hệ</span><span class="s-name">Telegram Admin</span></div>
          <i class="fa-solid fa-chevron-right s-arrow"></i>
        </a>
        <a href="https://www.tiktok.com/@midu.c2?_r=1&_t=ZS-96dFFSbVHBE" target="_blank" class="social-btn social-tt">
          <div class="s-icon"><i class="fa-brands fa-tiktok"></i></div>
          <div class="s-text"><span class="s-label">Follow</span><span class="s-name">Kênh TikTok Chính Thức</span></div>
          <i class="fa-solid fa-chevron-right s-arrow"></i>
        </a>
        <a href="https://youtube.com/@dokimodsgame?si=hrkcwAeZD7UQKgKTB" target="_blank" class="social-btn social-yt">
          <div class="s-icon"><i class="fa-brands fa-youtube"></i></div>
          <div class="s-text"><span class="s-label">Subscribe</span><span class="s-name">Kênh YouTube DokiMods</span></div>
          <i class="fa-solid fa-chevron-right s-arrow"></i>
        </a>
        <a href="https://www.facebook.com/share/1ERXsth7Zr/" target="_blank" class="social-btn social-fb">
          <div class="s-icon"><i class="fa-brands fa-facebook-f"></i></div>
          <div class="s-text"><span class="s-label">Theo dõi</span><span class="s-name">Facebook</span></div>
          <i class="fa-solid fa-chevron-right s-arrow"></i>
        </a>
      </div>
      <div class="music-player-card">
        <div class="dj-header">
          <i class="fa-solid fa-compact-disc" style="color:var(--blue);font-size:0.85rem;"></i>
          <div class="dj-header-title">DJ Console</div>
          <div class="dj-eq-bars" id="djEqBars">
            <div class="dj-eq-bar" style="height:60%;animation-delay:0s;"></div>
            <div class="dj-eq-bar" style="height:100%;animation-delay:0.1s;"></div>
            <div class="dj-eq-bar" style="height:40%;animation-delay:0.2s;"></div>
            <div class="dj-eq-bar" style="height:80%;animation-delay:0.15s;"></div>
            <div class="dj-eq-bar" style="height:55%;animation-delay:0.05s;"></div>
            <div class="dj-eq-bar" style="height:90%;animation-delay:0.3s;"></div>
            <div class="dj-eq-bar" style="height:35%;animation-delay:0.25s;"></div>
          </div>
        </div>
        <div class="dj-tracks">
          <div class="dj-track-btn playing" id="track-0" onclick="selectTrack(0)"><div class="dt-num">BÀI 1</div><div class="dt-name">Nhạc Nền 1</div></div>
          <div class="dj-track-btn" id="track-1" onclick="selectTrack(1)"><div class="dt-num">BÀI 2</div><div class="dt-name">Nhạc Nền 2</div></div>
          <div class="dj-track-btn" id="track-2" onclick="selectTrack(2)"><div class="dt-num">BÀI 3</div><div class="dt-name">Nhạc Nền 3</div></div>
        </div>
        <div class="dj-main">
          <div class="vinyl" id="vinylDisk"><div class="vinyl-c"><i class="fa-solid fa-music" style="font-size:0.5rem;color:#000;"></i></div></div>
          <div class="dj-info"><div class="music-title-text" id="musicTitle">Nhạc Nền 1</div><div class="music-status-text" id="musicStatus">Đang dừng phát</div></div>
        </div>
        <div class="dj-controls">
          <button class="ctrl-btn" onclick="prevTrack()"><i class="fa-solid fa-backward-step"></i></button>
          <button class="ctrl-btn" onclick="seekBack()"><i class="fa-solid fa-rotate-left"></i></button>
          <button class="play-btn" onclick="toggleMusic()"><i class="fa-solid fa-play" id="playIcon"></i></button>
          <button class="ctrl-btn" onclick="seekForward()"><i class="fa-solid fa-rotate-right"></i></button>
          <button class="ctrl-btn" onclick="nextTrack()"><i class="fa-solid fa-forward-step"></i></button>
        </div>
        <div class="music-seek-wrap">
          <input type="range" class="seek-bar" id="seekBar" value="0" min="0" max="100" step="0.1" oninput="onSeekInput(this.value)">
          <div class="seek-times"><span id="curTime">0:00</span><span id="durTime">0:00</span></div>
        </div>
        <audio id="bgAudio" src="/nhac.mp3"></audio>
      </div>
      {% if session.get('is_admin') %}
      <div class="card" id="ipInfoCard">
        <div class="card-title"><i class="fa-solid fa-globe"></i> Thông Tin IP Của Bạn</div>
        <div id="myIPBox"><div style="color:var(--muted); font-size:0.83rem; display:flex; align-items:center; gap:8px;"><div class="spinner spinner-sm"></div> Đang quét IP thực...</div></div>
      </div>
      {% endif %}
    </div>

    <!-- TAB TẠO KHÓA -->
    <div id="tab-taokhoa" class="tab">
      <div class="card">
        <div class="card-title"><i class="fa-solid fa-wand-magic-sparkles"></i> Tạo Khóa Mới</div>
        <form id="createKeyForm">
          <div class="fg">
            <label>Kiểu tạo</label>
            <div class="radio-row">
              <label class="radio-opt"><input type="radio" name="km" value="random" checked onchange="toggleCustom()"> Random</label>
              <label class="radio-opt"><input type="radio" name="km" value="custom" onchange="toggleCustom()"> Tùy chỉnh</label>
            </div>
          </div>
          <div class="fg" id="customWrap" style="display:none;"><label>Mã Key tự nhập</label><input type="text" id="ck" placeholder="VD: VIP-PRO-2026"></div>
          <div style="display:flex; gap:10px;">
            <div class="fg" style="flex:1;"><label>Thời lượng</label><input type="number" id="tv" value="1" min="1"></div>
            <div class="fg" style="flex:1;"><label>Đơn vị</label><select id="tu"><option value="phút">Phút</option><option value="tiếng">Tiếng</option><option value="ngày" selected>Ngày</option><option value="tháng">Tháng</option><option value="năm">Năm</option><option value="permanent">Vĩnh viễn</option></select></div>
          </div>
          <div class="fg"><label>Số thiết bị tối đa</label><input type="number" id="md" value="1" min="1"></div>
          <button type="submit" class="btn btn-primary"><i class="fa-solid fa-plus"></i> TẠO KEY NGAY</button>
        </form>
        <div id="createResult" style="display:none; margin-top:12px;"></div>
      </div>
    </div>

    <!-- TAB DATABASE -->
    <div id="tab-database" class="tab">
      <div class="card" style="padding:16px 10px;">
        <div class="card-title" style="padding-left:8px;"><i class="fa-solid fa-server"></i> Cơ Sở Dữ Liệu Keys</div>
        <div class="tbl-wrap"><table><thead><tr><th>Mã Key</th><th>Trạng Thái</th><th>Hạn Dùng</th><th>Thiết Bị</th><th>Ngày Tạo</th><th>Kích Hoạt</th><th>Hành Động</th></tr></thead><tbody id="keyTbl"></tbody></table></div>
      </div>
    </div>

    <!-- TAB CHECK KEY -->
    <div id="tab-checkkey" class="tab">
      <div class="card">
        <div class="card-title"><i class="fa-solid fa-magnifying-glass"></i> Kiểm Tra Key</div>
        <form id="checkKeyForm">
          <div class="fg"><label>Nhập mã Key cần tra</label><input type="text" id="sk" required placeholder="Nhập key vào đây..." style="width:100%;padding:12px 14px;background:rgba(4,8,16,0.8);border:1px solid rgba(255,255,255,0.08);border-radius:11px;color:var(--text);font-size:0.88rem;font-weight:500;outline:none;font-family:'Inter',sans-serif;"></div>
          <div style="display:flex; flex-direction:column; align-items:center; gap:9px; margin-bottom:6px;">
            <button type="submit" class="btn btn-primary" style="width:100%; margin-top:0;"><i class="fa-solid fa-search"></i> TRA CỨU KEY</button>
            <button type="button" class="btn btn-primary" style="width:60%; margin-top:0; background:rgba(0,200,255,0.08); color:var(--blue); border:1px solid rgba(0,200,255,0.28);" onclick="scanIPCheck()"><i class="fa-solid fa-location-dot"></i> Quét IP Của Tôi</button>
          </div>
        </form>
        <div id="checkResult" class="result-box" style="display:none;"></div>
        <div id="ipCheckResult" style="display:none; margin-top:10px;"></div>
      </div>
    </div>

    <!-- TAB KEY FREE -->
    <div id="tab-keyfree" class="tab">
      <div class="card">
        <div class="card-title"><i class="fa-solid fa-gear"></i> Cấu Hình Key Free Nhiệm Vụ</div>
        <form id="freeConfigForm">
          <div style="display:flex; gap:10px;">
            <div class="fg" style="flex:1;"><label>Thời gian</label><input type="number" id="fv" value="12" min="1"></div>
            <div class="fg" style="flex:1;"><label>Đơn vị</label><select id="fu"><option value="phút">Phút</option><option value="tiếng" selected>Tiếng</option><option value="ngày">Ngày</option></select></div>
          </div>
          <div class="fg"><label>Số thiết bị</label><input type="number" id="fd" value="99999" min="1"></div>
          <button type="submit" class="btn btn-primary" style="background:linear-gradient(135deg,#10d98a,#00c8ff);"><i class="fa-solid fa-save"></i> LƯU & LẤY LINK</button>
        </form>
        <div id="freeLinkBox" style="display:none;" class="free-link-box">
          <div class="free-link-label">Link chia sẻ cho User nhận Key Free:</div>
          <input type="text" id="taskLink" class="free-link-input" readonly>
          <button class="btn btn-primary" onclick="copyLink()" style="padding:11px;"><i class="fa-solid fa-copy"></i> COPY LINK</button>
        </div>
      </div>
      <div class="card" style="padding:16px 10px; margin-top:4px;">
        <div class="card-title" style="padding-left:8px;"><i class="fa-solid fa-list-check"></i> Danh Sách Key Free</div>
        <div class="tbl-wrap"><table><thead><tr><th>Mã Key</th><th>IP Nguồn</th><th>Tạo lúc</th><th>Kích hoạt</th><th>Trạng Thái</th><th>Hành Động</th></tr></thead><tbody id="freeTbl"></tbody></table></div>
      </div>
    </div>

    <!-- TAB QUYỀN RIÊNG TƯ -->
    <div id="tab-quyenriengtu" class="tab">
      <div class="change-pass-card">
        <div class="change-pass-header">
          <div class="change-pass-icon"><i class="fa-solid fa-user-shield"></i></div>
          <div class="change-pass-title">ĐỔI THÔNG TIN QUẢN TRỊ</div>
          <div class="change-pass-sub">Thay đổi tên đăng nhập & mật khẩu.</div>
        </div>
        <div class="change-pass-warn"><i class="fa-solid fa-circle-check" style="margin-top:2px; flex-shrink:0;"></i> Sau khi lưu, bạn vẫn ở lại trang quản trị bình thường.</div>
        <form id="changeAuthForm">
          <div class="fg"><label>Tài khoản mới</label><div class="input-with-icon"><i class="fa-solid fa-user"></i><input type="text" id="nu" required placeholder="Nhập tên đăng nhập mới" style="padding-left:38px;"></div></div>
          <div class="fg"><label>Mật khẩu mới</label><div class="input-with-icon"><i class="fa-solid fa-lock"></i><input type="password" id="np" required placeholder="Nhập mật khẩu mới" style="padding-left:38px;"></div></div>
          <div class="fg"><label>Xác nhận mật khẩu</label><div class="input-with-icon"><i class="fa-solid fa-check-double"></i><input type="password" id="np2" required placeholder="Nhập lại mật khẩu mới" style="padding-left:38px;"></div></div>
          <div id="changeErr" style="display:none; color:var(--danger); font-size:0.8rem; margin-bottom:8px; padding:9px 12px; background:rgba(244,63,94,0.08); border:1px solid rgba(244,63,94,0.2); border-radius:9px;"></div>
          <button type="submit" class="btn btn-primary"><i class="fa-solid fa-floppy-disk"></i> LƯU THAY ĐỔI</button>
        </form>
      </div>
    </div>

    <!-- TAB CHECK IP -->
    <div id="tab-checkip" class="tab">
      <div class="card">
        <div class="card-title"><i class="fa-solid fa-magnifying-glass-location"></i> Kiểm Tra Thông Tin IP</div>
        <div class="fg">
          <label>Nhập địa chỉ IP cần tra cứu</label>
          <div style="display:flex; flex-direction:column; align-items:center; gap:10px;">
            <input type="text" id="ipInput" placeholder="VD: 1.1.1.1 hoặc 8.8.8.8" style="width:100%; padding:12px 14px; background:rgba(4,8,16,0.8); border:1px solid rgba(255,255,255,0.08); border-radius:11px; color:var(--text); font-size:0.88rem; outline:none; font-family:'Inter',sans-serif;">
            <button class="btn btn-primary" style="width:100%; margin-top:0;" onclick="doCheckIP()"><i class="fa-solid fa-search"></i> Quét</button>
            <button class="btn btn-primary" style="width:100%; background:rgba(0,200,255,0.1); color:var(--blue); border:1px solid rgba(0,200,255,0.25); margin-top:0;" onclick="checkMyIP()"><i class="fa-solid fa-location-crosshairs"></i> Quét IP Của Tôi</button>
          </div>
        </div>
        <div class="check-ip-result" id="ipScanResult">
          <div style="display:flex; align-items:center; gap:8px; margin-bottom:10px;"><div style="width:8px;height:8px;border-radius:50%;background:var(--success);box-shadow:0 0 8px rgba(16,217,138,0.6);"></div><span style="font-size:0.82rem; font-weight:800; color:var(--blue); text-transform:uppercase; letter-spacing:0.5px;">Kết Quả Tra Cứu IP</span></div>
          <div class="ip-info-grid" id="ipInfoGrid"></div>
          <div id="ipMapLink" style="margin-top:10px;"></div>
        </div>
      </div>
    </div>

    <!-- TAB DUYỆT THIẾT BỊ -->
    <div id="tab-devicereview" class="tab">
      <div class="card">
        <div class="card-title" style="border-bottom:1px solid rgba(168,85,247,0.2); padding-bottom:12px; margin-bottom:14px;"><i class="fa-solid fa-inbox" style="color:var(--purple);"></i> YÊU CẦU DUYỆT <span id="devReqBadge" style="display:none; background:var(--danger); color:#fff; font-size:0.68rem; padding:2px 8px; border-radius:20px; margin-left:6px; font-weight:900;"></span></div>
        <div style="display:flex; gap:8px; margin-bottom:14px; flex-wrap:wrap;">
          <button class="btn btn-primary" style="width:auto; margin-top:0; background:rgba(168,85,247,0.15); color:var(--purple); border:1px solid rgba(168,85,247,0.3);" onclick="loadDeviceRequests()"><i class="fa-solid fa-rotate"></i> Làm Mới</button>
          <button class="btn btn-primary" style="width:auto; margin-top:0; background:rgba(0,200,255,0.08); color:var(--blue); border:1px solid rgba(0,200,255,0.25); font-size:0.78rem;" onclick="window.open('/dang-ky-thiet-bi','_blank')"><i class="fa-solid fa-external-link-alt"></i> Trang đăng ký</button>
        </div>
        <div id="deviceReqList"><div style="color:var(--muted);font-size:0.83rem;text-align:center;padding:22px 0;"><div class="spinner" style="margin:0 auto 10px;width:26px;height:26px;border-width:2px;"></div>Đang tải yêu cầu...</div></div>
      </div>
      <div class="card" style="margin-top:8px;">
        <div class="card-title" style="border-bottom:1px solid rgba(16,217,138,0.2); padding-bottom:12px; margin-bottom:14px;"><i class="fa-solid fa-shield-check" style="color:var(--success);"></i> ĐÃ DUYỆT</div>
        <div style="margin-bottom:10px;"><button class="btn btn-primary" style="width:auto; margin-top:0; background:rgba(16,217,138,0.1); color:var(--success); border:1px solid rgba(16,217,138,0.25);" onclick="loadApprovedDevices()"><i class="fa-solid fa-rotate"></i> Làm Mới</button></div>
        <div id="approvedDevList"><div style="color:var(--muted);font-size:0.83rem;text-align:center;padding:22px 0;">Đang tải...</div></div>
      </div>
      <div class="card" style="margin-top:8px; background:linear-gradient(160deg,rgba(0,200,255,0.04),rgba(168,85,247,0.04)); border-color:rgba(0,200,255,0.22);">
        <div class="card-title" style="border-bottom:1px solid rgba(0,200,255,0.18); padding-bottom:12px; margin-bottom:16px;"><i class="fa-solid fa-circle-plus" style="color:var(--blue);"></i> ID ĐÃ DUYỆT — THÊM TRỰC TIẾP</div>
        <form id="adminAddIDForm" onsubmit="doAdminAddID(event)">
          <div class="fg"><label><i class="fa-solid fa-fingerprint" style="color:var(--blue);margin-right:5px;"></i> Device ID / Machine ID</label><input type="text" id="adminDeviceId" required placeholder="Dán Device ID của thiết bị vào đây..." style="width:100%;padding:12px 14px;background:rgba(4,8,16,0.85);border:1px solid rgba(255,255,255,0.1);border-radius:11px;color:var(--text);font-size:0.88rem;outline:none;font-family:'Inter',sans-serif;"></div>
          <div style="display:flex;gap:10px;">
            <div class="fg" style="flex:1;"><label>Thời Gian</label><input type="number" id="adminDevVal" value="7" min="1" style="width:100%;padding:12px 14px;background:rgba(4,8,16,0.85);border:1px solid rgba(255,255,255,0.1);border-radius:11px;color:var(--text);font-size:0.88rem;outline:none;font-family:'Inter',sans-serif;"></div>
            <div class="fg" style="flex:1;"><label>Đơn Vị</label><select id="adminDevUnit" style="width:100%;padding:12px 14px;background:rgba(4,8,16,0.85);border:1px solid rgba(255,255,255,0.1);border-radius:11px;color:var(--text);font-size:0.88rem;outline:none;font-family:'Inter',sans-serif;"><option value="phút">Phút</option><option value="tiếng">Tiếng</option><option value="ngày" selected>Ngày</option><option value="tháng">Tháng</option><option value="năm">Năm</option><option value="permanent">Vĩnh viễn</option></select></div>
          </div>
          <div id="adminAddIDAlert" style="display:none;border-radius:10px;padding:10px 13px;font-size:0.82rem;font-weight:700;margin-bottom:12px;"></div>
          <button type="submit" id="adminAddIDBtn" class="btn btn-primary"><i class="fa-solid fa-circle-plus"></i> DUYỆT & KÍCH HOẠT NGAY</button>
        </form>
      </div>
    </div>

    <!-- TAB SETTINGS -->
    <div id="tab-settings" class="tab">
      <div class="card">
        <div class="card-title"><i class="fa-solid fa-gear"></i> Cài Đặt Hệ Thống</div>
        <div class="info-row"><span class="info-label">Phiên bản</span><span class="info-val" style="color:var(--blue);">v2.0 — Stable</span></div>
        <div class="info-row"><span class="info-label">Lưu trữ dữ liệu</span><span class="info-val" style="color:var(--success);">Persistent Disk</span></div>
        <div class="info-row"><span class="info-label">Bot Telegram</span><span class="info-val" style="color:var(--success);">Đang hoạt động</span></div>
        <div class="info-row"><span class="info-label">Device ID API</span><span class="info-val" style="color:var(--success);">UUID ổn định</span></div>
        <div style="background:rgba(0,200,255,0.04);border:1px solid rgba(0,200,255,0.15);border-radius:12px;padding:14px;margin-top:12px;font-size:0.78rem;color:var(--muted);line-height:1.7;">
          <div style="font-weight:800;color:var(--blue);margin-bottom:6px;"><i class="fa-solid fa-circle-info"></i> Lấy Device ID ổn định cho Python</div>
          <div>import uuid, os, hashlib</div>
          <div>mac = uuid.getnode()</div>
          <div>raw = f"{mac}-{os.name}"</div>
          <div>device_id = "DEV-" + hashlib.md5(raw.encode()).hexdigest()[:12].upper()</div>
        </div>
      </div>
    </div>
"""

HTML_P5 = """
  </div>
</div>

<script>
// ======================================================
// DEVICE UUID ỔN ĐỊNH — Dùng localStorage thay browser fingerprint
// ======================================================
function getStableDeviceUUID() {
  var STORAGE_KEY = '__vk_device_uuid__';
  var stored = localStorage.getItem(STORAGE_KEY);
  if (stored && stored.length > 10) return stored;
  // Tạo UUID v4 ngẫu nhiên
  var uuid = 'DEV-' + 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, function(c) {
    var r = Math.random() * 16 | 0, v = c === 'x' ? r : (r & 0x3 | 0x8);
    return v.toString(16);
  }).toUpperCase();
  localStorage.setItem(STORAGE_KEY, uuid);
  return uuid;
}

// Hiển thị Device UUID ngay khi trang load
(function(){
  var el = document.getElementById('myDeviceUUID');
  if (el) el.innerText = getStableDeviceUUID();
})();

// ======================================================
// NAVIGATION
// ======================================================
function sw(tab) {
  document.querySelectorAll('.tab').forEach(function(t){ t.classList.remove('active'); });
  var el = document.getElementById('tab-' + tab);
  if (el) el.classList.add('active');
  document.querySelectorAll('.nav-item').forEach(function(n){ n.classList.remove('active'); });
  var navEl = document.querySelector('.nav-item[onclick*="' + tab + '"]');
  if (navEl) navEl.classList.add('active');
  var nd = document.getElementById('navDrop');
  if (nd) nd.classList.remove('show');
  var hbg = document.getElementById('hbg');
  if (hbg) hbg.classList.remove('open');
  if (tab === 'database') refreshTables();
  if (tab === 'devicereview') { loadDeviceRequests(); loadApprovedDevices(); }
}

function toggleMenu() {
  var hbg = document.getElementById('hbg'), nd = document.getElementById('navDrop');
  if (hbg) hbg.classList.toggle('open');
  if (nd) nd.classList.toggle('show');
}
document.addEventListener('click', function(e) {
  var hbg = document.getElementById('hbg'), nd = document.getElementById('navDrop');
  if (nd && hbg && !nd.contains(e.target) && !hbg.contains(e.target)) {
    nd.classList.remove('show'); hbg.classList.remove('open');
  }
});

// ======================================================
// MUSIC PLAYER
// ======================================================
var aud = document.getElementById('bgAudio');
var tracks = ['/nhac.mp3', '/nhac2.mp3', '/nhac3.mp3'];
var trackNames = ['Nhạc Nền 1', 'Nhạc Nền 2', 'Nhạc Nền 3'];
var curTrack = 0, isPlaying = false, seekDragging = false;

function fmtTime(s) {
  if(!s || isNaN(s)) return '0:00';
  var m = Math.floor(s/60), sec = Math.floor(s%60);
  return m + ':' + (sec<10?'0':'') + sec;
}
function setEQ(on) {
  document.querySelectorAll('.dj-eq-bar').forEach(function(b){ if(on) b.classList.add('active'); else b.classList.remove('active'); });
}
function setVinyl(on) {
  var v = document.getElementById('vinylDisk');
  if(v) { if(on) v.classList.add('spinning'); else v.classList.remove('spinning'); }
}
function selectTrack(i) {
  curTrack = i;
  document.querySelectorAll('.dj-track-btn').forEach(function(b,idx){ if(idx===i) b.classList.add('playing'); else b.classList.remove('playing'); });
  aud.src = tracks[i];
  document.getElementById('musicTitle').innerText = trackNames[i];
  if(isPlaying) { aud.play(); }
}
function toggleMusic() {
  if(isPlaying) {
    aud.pause(); isPlaying=false;
    document.getElementById('playIcon').className='fa-solid fa-play';
    document.getElementById('musicStatus').innerText='Đang dừng phát';
    setEQ(false); setVinyl(false);
  } else {
    aud.play(); isPlaying=true;
    document.getElementById('playIcon').className='fa-solid fa-pause';
    document.getElementById('musicStatus').innerText='Đang phát: ' + trackNames[curTrack];
    setEQ(true); setVinyl(true);
  }
}
function prevTrack() { selectTrack((curTrack - 1 + tracks.length) % tracks.length); if(isPlaying) aud.play(); }
function nextTrack() { selectTrack((curTrack + 1) % tracks.length); if(isPlaying) aud.play(); }
function seekBack() { aud.currentTime = Math.max(0, aud.currentTime - 10); }
function seekForward() { aud.currentTime = Math.min(aud.duration||0, aud.currentTime + 10); }
function onSeekInput(v) { seekDragging=true; if(aud.duration) aud.currentTime=(v/100)*aud.duration; }
aud.addEventListener('timeupdate', function(){
  if(!seekDragging && aud.duration) {
    var pct=(aud.currentTime/aud.duration)*100;
    document.getElementById('seekBar').value=pct;
    document.getElementById('curTime').innerText=fmtTime(aud.currentTime);
    document.getElementById('durTime').innerText=fmtTime(aud.duration);
  }
});
aud.addEventListener('loadedmetadata', function(){ document.getElementById('durTime').innerText=fmtTime(aud.duration); });
aud.addEventListener('ended', function(){ nextTrack(); });
document.getElementById('seekBar').addEventListener('mouseup', function(){ seekDragging=false; });
document.getElementById('seekBar').addEventListener('touchend', function(){ seekDragging=false; });

// ======================================================
// LOGIN
// ======================================================
var lf = document.getElementById('loginForm');
if(lf) {
  lf.addEventListener('submit', function(e){
    e.preventDefault();
    lf.style.display='none';
    document.getElementById('loginSpinner').style.display='block';
    setTimeout(function(){
      fetch('/login',{method:'POST',headers:{'Content-Type':'application/x-www-form-urlencoded'},body:'user='+encodeURIComponent(document.getElementById('lu').value)+'&pass='+encodeURIComponent(document.getElementById('lp').value)})
      .then(function(r){return r.json();}).then(function(d){
        if(d.status==='success') location.reload();
        else { lf.style.display='block'; document.getElementById('loginSpinner').style.display='none'; var e=document.getElementById('loginErr'); e.innerText=d.message; e.style.display='block'; }
      });
    },1000);
  });
}

// ======================================================
// CHANGE ADMIN
// ======================================================
var caf = document.getElementById('changeAuthForm');
if(caf) {
  caf.addEventListener('submit', function(e){
    e.preventDefault();
    var u=document.getElementById('nu').value.trim(), p=document.getElementById('np').value.trim(), p2=document.getElementById('np2').value.trim();
    var errEl=document.getElementById('changeErr');
    if(p!==p2){errEl.innerText='Mật khẩu xác nhận không khớp!';errEl.style.display='block';return;}
    if(!u||!p){errEl.innerText='Tài khoản và mật khẩu không được để trống!';errEl.style.display='block';return;}
    errEl.style.display='none';
    fetch('/api/change_admin',{method:'POST',headers:{'Content-Type':'application/x-www-form-urlencoded'},body:'u='+encodeURIComponent(u)+'&p='+encodeURIComponent(p)})
    .then(function(r){return r.json();}).then(function(d){
      if(d.status==='success'){
        errEl.style.cssText='display:block;color:var(--success);background:rgba(16,217,138,0.08);border-color:rgba(16,217,138,0.25);';
        errEl.innerHTML='<i class="fa-solid fa-check-circle"></i> Đổi thành công!';
        caf.reset(); setTimeout(function(){errEl.style.display='none';},3000);
      } else { errEl.style.cssText='display:block;'; errEl.innerText=d.message||'Lỗi hệ thống!'; }
    });
  });
}

// ======================================================
// CREATE KEY
// ======================================================
function toggleCustom() {
  document.getElementById('customWrap').style.display = document.querySelector('input[name="km"]:checked').value==='custom'?'block':'none';
}
var ckf = document.getElementById('createKeyForm');
if(ckf) {
  ckf.addEventListener('submit', function(e){
    e.preventDefault();
    document.getElementById('loadOverlay').style.display='flex';
    var payload='mode='+document.querySelector('input[name="km"]:checked').value+'&v='+document.getElementById('tv').value+'&u='+document.getElementById('tu').value+'&d='+document.getElementById('md').value+'&c_key='+encodeURIComponent(document.getElementById('ck').value||'');
    fetch('/admin',{method:'POST',headers:{'Content-Type':'application/x-www-form-urlencoded'},body:payload})
    .then(function(r){return r.json();}).then(function(d){
      document.getElementById('loadOverlay').style.display='none';
      if(d.status==='success'){
        var cr=document.getElementById('createResult');
        cr.style.display='block';
        cr.innerHTML='<div style="background:rgba(16,217,138,0.08);border:1px solid rgba(16,217,138,0.25);border-radius:11px;padding:12px 15px;font-size:0.83rem;"><div style="color:var(--success);font-weight:800;margin-bottom:6px;"><i class="fa-solid fa-check-circle"></i> Tạo Key thành công!</div><div style="color:#fff;font-family:\'Orbitron\',sans-serif;font-size:0.95rem;letter-spacing:1px;">'+(d.key||'')+'</div><button onclick="copyText(\''+(d.key||'')+'\', this)" class="btn-sm btn-sm-blue" style="margin-top:8px;"><i class="fa-solid fa-copy"></i> Copy Key</button></div>';
        ckf.reset(); toggleCustom();
        setTimeout(function(){sw('database');},1500);
      }
    });
  });
}

// ======================================================
// TABLES
// ======================================================
function refreshTables() {
  fetch('/api/list_keys').then(function(r){return r.json();}).then(function(data){
    var kt=document.getElementById('keyTbl'), ft=document.getElementById('freeTbl');
    if(kt) kt.innerHTML='';
    if(ft) ft.innerHTML='';
    var now=Date.now()/1000;
    data.forEach(function(i){
      var sc=i.status==='Đã kích hoạt'?'badge-yes':(i.status==='Chưa kích hoạt'?'badge-warn':'badge-no');
      if(!i.is_free && kt) {
        kt.innerHTML+='<tr><td><span class="key-val">'+i.key+'</span></td><td><span class="badge '+sc+'">'+i.status+'</span></td><td style="color:var(--muted);">'+i.han_dung+'</td><td style="color:var(--purple); font-weight:800;">'+i.thiet_bi+'</td><td style="color:var(--muted); font-size:0.75rem; white-space:nowrap;">'+i.created_at_str+'</td><td style="color:var(--muted); font-size:0.75rem; white-space:nowrap;">'+i.activated_time_str+'</td><td><div class="td-actions"><button class="btn-sm btn-sm-blue" onclick="copyText(\''+i.key+'\',this)"><i class="fa-solid fa-copy"></i></button><button class="btn-sm btn-sm-warn" onclick="resetKey(\''+i.key+'\')"><i class="fa-solid fa-rotate"></i></button><button class="btn-sm btn-sm-red" onclick="delKey(\''+i.key+'\')"><i class="fa-solid fa-trash"></i></button></div></td></tr>';
      }
      if(i.is_free && ft) {
        var ip=i.creator_info||'—';
        var isNew = i.age_hours < 12;
        ft.innerHTML+='<tr><td><span class="key-val" style="color:var(--blue);">'+i.key+'</span></td><td style="font-size:0.73rem; color:var(--muted); max-width:160px; white-space:normal; word-break:break-all;">'+ip+'</td><td style="color:var(--muted); font-size:0.75rem; white-space:nowrap;">'+i.created_at_str+'</td><td style="color:var(--muted); font-size:0.75rem; white-space:nowrap;">'+i.activated_time_str+'</td><td><span class="badge '+sc+'">'+i.status+'</span></td><td><div class="td-actions"><button class="btn-sm btn-sm-blue" onclick="copyText(\''+i.key+'\',this)"><i class="fa-solid fa-copy"></i></button>'+(isNew?'<button class="btn-sm btn-sm-green" onclick="regenFreeKey(\''+(i.client_ip||'')+'\',\''+i.key+'\')"><i class="fa-solid fa-arrows-rotate"></i></button>':'')+'<button class="btn-sm btn-sm-red" onclick="delKey(\''+i.key+'\')"><i class="fa-solid fa-trash"></i></button></div></td></tr>';
      }
    });
  });
}

function regenFreeKey(ip, oldKey) {
  if(!confirm('Tạo lại key mới cho IP: '+(ip||'?')+' và xóa key cũ ['+oldKey+']?')) return;
  fetch('/api/regen_free_key',{method:'POST',headers:{'Content-Type':'application/x-www-form-urlencoded'},body:'ip='+encodeURIComponent(ip)})
  .then(function(r){return r.json();}).then(function(d){ if(d.status==='success'){alert('Đã tạo key mới: '+d.key); refreshTables();} });
}

// COUNTDOWN
setInterval(function(){
  document.querySelectorAll('.free-cd').forEach(function(el){
    var exp=parseFloat(el.getAttribute('data-exp'));
    if(isNaN(exp)) return;
    if(exp===-1){el.innerHTML='Vĩnh viễn';return;}
    var now=Date.now()/1000, diff=exp-now;
    if(diff<=0){el.innerHTML="<span style='color:var(--danger);'>Đã hết hạn</span>";return;}
    var d=Math.floor(diff/86400),h=Math.floor((diff%86400)/3600),m=Math.floor((diff%3600)/60),s=Math.floor(diff%60);
    el.innerHTML="<span style='color:var(--success);'>Còn "+(d>0?d+' ngày ':'')+String(h).padStart(2,'0')+':'+String(m).padStart(2,'0')+':'+String(s).padStart(2,'0')+"</span>";
  });
},1000);

// KEY ACTIONS
function copyText(txt, btn) {
  navigator.clipboard.writeText(txt);
  if(btn){ var orig=btn.innerHTML; btn.innerHTML='<i class="fa-solid fa-check"></i>'; setTimeout(function(){btn.innerHTML=orig;},1200); }
}
function delKey(k) {
  if(confirm('Xóa vĩnh viễn key ['+k+'] khỏi hệ thống?')) fetch('/delete/'+k).then(function(){refreshTables();});
}
function resetKey(k) {
  if(confirm('Đưa key ['+k+'] về trạng thái Chưa Kích Hoạt?')) fetch('/reset/'+k).then(function(){refreshTables();});
}

// FREE CONFIG
var fcf=document.getElementById('freeConfigForm');
if(fcf){
  fcf.addEventListener('submit', function(e){
    e.preventDefault();
    fetch('/admin/free_setup',{method:'POST',headers:{'Content-Type':'application/x-www-form-urlencoded'},body:'v='+document.getElementById('fv').value+'&u='+document.getElementById('fu').value+'&d='+document.getElementById('fd').value})
    .then(function(r){return r.json();}).then(function(d){
      if(d.status==='success'){ var lb=document.getElementById('freeLinkBox'); lb.style.display='block'; document.getElementById('taskLink').value=window.location.origin+'/nhan-key-free'; }
    });
  });
}
function copyLink(){ navigator.clipboard.writeText(document.getElementById('taskLink').value); alert('Đã copy link chia sẻ!'); }

// CHECK KEY
var ckForm=document.getElementById('checkKeyForm');
if(ckForm){
  ckForm.addEventListener('submit', function(e){
    e.preventDefault();
    var b=document.getElementById('checkResult'); b.style.display='block';
    b.innerHTML='<div style="display:flex;align-items:center;gap:10px;"><div class="spinner spinner-sm" style="width:22px;height:22px;border-width:2px;"></div><span style="color:var(--blue);font-weight:700;font-size:0.84rem;">Đang truy xuất dữ liệu...</span></div>';
    setTimeout(function(){
      fetch('/',{method:'POST',headers:{'Content-Type':'application/x-www-form-urlencoded'},body:'key='+encodeURIComponent(document.getElementById('sk').value)})
      .then(function(r){return r.json();}).then(function(d){
        if(d.exists){
          var sc=d.key_status==='Đã kích hoạt'?'badge-yes':(d.key_status==='Chưa kích hoạt'?'badge-warn':'badge-no');
          var devHtml='';
          if(d.key_status==='Đã kích hoạt'){
            for(var did in d.dev_dict){
              devHtml+='<div class="dev-row"><div style="color:var(--muted);font-size:0.76rem;">Thiết bị: <span style="color:var(--purple);">'+did.substring(0,20)+'...</span></div><div class="free-cd" data-exp="'+d.dev_dict[did]+'" style="font-size:0.82rem;margin-top:3px;">Đang tính...</div></div>';
            }
            if(!devHtml) devHtml='<div class="dev-row" style="color:var(--muted);font-size:0.82rem;">Chưa có thiết bị nào kích hoạt</div>';
          }
          b.innerHTML='<div class="result-title"><i class="fa-solid fa-database"></i> KẾT QUẢ TRA CỨU KEY</div><div class="info-row"><span class="info-label">Mã Key</span><span class="info-val" style="font-family:\'Orbitron\',sans-serif;font-size:0.82rem;">'+d.key+'</span></div><div class="info-row"><span class="info-label">Trạng thái</span><span class="badge '+sc+'">'+d.key_status+'</span></div><div class="info-row"><span class="info-label">Hạn dùng</span><span class="info-val">'+d.duration+'</span></div><div class="info-row"><span class="info-label">Ngày tạo</span><span class="info-val">'+d.created_at+'</span></div><div class="info-row"><span class="info-label">Kích hoạt lúc</span><span class="info-val">'+d.activated_time+'</span></div><div class="info-row"><span class="info-label">Thiết bị</span><span class="info-val" style="color:var(--purple);">'+d.used_devices+'/'+d.max_devices+'</span></div>'+devHtml;
        } else {
          b.innerHTML='<div style="text-align:center; color:var(--danger); font-weight:800;"><i class="fa-solid fa-triangle-exclamation"></i> '+d.msg+'</div>';
        }
      });
    },500);
  });
}

// IP SCAN ON ADMIN HOME
function scanAndShowIP(targetEl) {
  fetch('https://get.geojs.io/v1/ip/geo.json')
  .then(function(r){return r.json();}).then(function(d){
    if(d && d.ip){
      targetEl.innerHTML='<div class="ip-box"><div class="ip-header"><i class="fa-solid fa-location-dot"></i> Thông tin IP thực của bạn</div><div class="ip-field"><span class="ip-key">Địa chỉ IP</span><span class="ip-val" style="color:var(--success);">'+d.ip+'</span></div><div class="ip-field"><span class="ip-key">Quốc gia</span><span class="ip-val">'+(d.country||'—')+'</span></div><div class="ip-field"><span class="ip-key">Thành phố</span><span class="ip-val">'+(d.city||'—')+'</span></div><div class="ip-field"><span class="ip-key">ISP</span><span class="ip-val">'+(d.organization_name||d.org||'—')+'</span></div></div>';
    }
  }).catch(function(){ targetEl.innerHTML='<div style="color:var(--danger);font-size:0.82rem;"><i class="fa-solid fa-shield-halved"></i> Tường lửa chặn quét IP.</div>'; });
}
var myIPBox = document.getElementById('myIPBox');
if(myIPBox) scanAndShowIP(myIPBox);

// IP CHECK IN SEARCH
var scannedIP = '';
function scanIPCheck() {
  var ipR=document.getElementById('ipCheckResult');
  ipR.style.display='block';
  ipR.innerHTML='<div style="display:flex;align-items:center;gap:8px;color:var(--muted);font-size:0.8rem;"><div class="spinner spinner-sm" style="width:16px;height:16px;border-width:2px;"></div> Đang quét IP...</div>';
  fetch('https://get.geojs.io/v1/ip/geo.json').then(function(r){return r.json();}).then(function(d){
    if(d && d.ip){ scannedIP=d.ip; ipR.innerHTML='<div class="ip-box" style="margin-top:0;"><div class="ip-header"><i class="fa-solid fa-location-dot"></i> IP của bạn</div><div class="ip-field"><span class="ip-key">IP</span><span class="ip-val" style="color:var(--success);">'+d.ip+'</span></div><div class="ip-field"><span class="ip-key">Quốc gia</span><span class="ip-val">'+(d.country||'—')+'</span></div><div class="ip-field"><span class="ip-key">Thành phố</span><span class="ip-val">'+(d.city||'—')+'</span></div></div>'; }
  }).catch(function(){ ipR.innerHTML='<div style="color:var(--danger);font-size:0.8rem;padding:8px;">Không thể quét IP.</div>'; });
}

// IP CHECK TAB
function renderIPResult(d) {
  var grid=document.getElementById('ipInfoGrid'), mapDiv=document.getElementById('ipMapLink'), resBox=document.getElementById('ipScanResult');
  resBox.style.display='block';
  var unknown='— Không rõ —';
  var cm={'Vietnam':'Việt Nam','United States':'Hoa Kỳ','China':'Trung Quốc','Japan':'Nhật Bản','South Korea':'Hàn Quốc','Singapore':'Singapore','Thailand':'Thái Lan','Germany':'Đức','France':'Pháp','United Kingdom':'Anh','Australia':'Úc','Canada':'Canada','Russia':'Nga','India':'Ấn Độ','Brazil':'Brazil','Indonesia':'Indonesia','Malaysia':'Malaysia','Philippines':'Philippines','Taiwan':'Đài Loan','Hong Kong':'Hồng Kông'};
  var country=cm[d.country]||d.country||unknown;
  grid.innerHTML='<div class="ip-info-cell full-width"><div class="ic-label">Địa Chỉ IP</div><div class="ic-val" style="color:var(--success); font-family:\'Orbitron\',sans-serif; font-size:1rem;">'+(d.ip||unknown)+'</div></div><div class="ip-info-cell"><div class="ic-label">Quốc Gia</div><div class="ic-val">'+country+(d.country_code?' ('+d.country_code+')':'')+'</div></div><div class="ip-info-cell"><div class="ic-label">Thành Phố</div><div class="ic-val">'+(d.city||unknown)+'</div></div><div class="ip-info-cell"><div class="ic-label">Khu Vực</div><div class="ic-val">'+(d.region||d.timezone_region||unknown)+'</div></div><div class="ip-info-cell"><div class="ic-label">Múi Giờ</div><div class="ic-val">'+(d.timezone||unknown)+'</div></div><div class="ip-info-cell full-width"><div class="ic-label">Nhà Mạng</div><div class="ic-val" style="color:var(--blue);">'+(d.organization_name||d.org||unknown)+'</div></div>'+(d.latitude&&d.longitude?'<div class="ip-info-cell"><div class="ic-label">Vĩ Độ</div><div class="ic-val">'+d.latitude+'</div></div><div class="ip-info-cell"><div class="ic-label">Kinh Độ</div><div class="ic-val">'+d.longitude+'</div></div>':'');
  if(d.latitude && d.longitude){ mapDiv.innerHTML='<a href="https://www.google.com/maps?q='+d.latitude+','+d.longitude+'" target="_blank" style="display:inline-flex;align-items:center;gap:7px;color:var(--purple);text-decoration:none;font-weight:700;font-size:0.82rem;border:1px solid rgba(168,85,247,0.3);padding:7px 14px;border-radius:9px;"><i class="fa-solid fa-map-location-dot"></i> Xem trên Google Maps</a>'; }
  else mapDiv.innerHTML='';
}
function doCheckIP() {
  var ip=document.getElementById('ipInput').value.trim();
  if(!ip){alert('Vui lòng nhập địa chỉ IP!');return;}
  var resBox=document.getElementById('ipScanResult'); resBox.style.display='block';
  document.getElementById('ipInfoGrid').innerHTML='<div class="ip-info-cell full-width"><div style="display:flex;align-items:center;gap:8px;color:var(--muted);font-size:0.82rem;"><div class="spinner spinner-sm" style="width:16px;height:16px;border-width:2px;margin-left:0;"></div>Đang tra cứu...</div></div>';
  document.getElementById('ipMapLink').innerHTML='';
  fetch('https://get.geojs.io/v1/ip/geo/'+encodeURIComponent(ip)+'.json').then(function(r){return r.json();}).then(function(d){renderIPResult(d);}).catch(function(){ document.getElementById('ipInfoGrid').innerHTML='<div class="ip-info-cell full-width" style="color:var(--danger);">Không thể tra cứu IP này.</div>'; });
}
function checkMyIP() {
  document.getElementById('ipScanResult').style.display='block';
  document.getElementById('ipInfoGrid').innerHTML='<div class="ip-info-cell full-width"><div style="display:flex;align-items:center;gap:8px;color:var(--muted);font-size:0.82rem;"><div class="spinner spinner-sm" style="width:16px;height:16px;border-width:2px;margin-left:0;"></div>Đang quét...</div></div>';
  document.getElementById('ipMapLink').innerHTML='';
  fetch('https://get.geojs.io/v1/ip/geo.json').then(function(r){return r.json();}).then(function(d){ document.getElementById('ipInput').value=d.ip||''; renderIPResult(d); }).catch(function(){ document.getElementById('ipInfoGrid').innerHTML='<div class="ip-info-cell full-width" style="color:var(--danger);">Tường lửa chặn. Thử lại sau.</div>'; });
}

// DEVICE REVIEW
function loadDeviceRequests() {
  var el=document.getElementById('deviceReqList');
  if(!el) return;
  el.innerHTML='<div style="color:var(--muted);font-size:0.83rem;text-align:center;padding:18px 0;"><div class="spinner" style="margin:0 auto 10px;width:24px;height:24px;border-width:2px;"></div>Đang tải...</div>';
  fetch('/api/list_device_requests').then(function(r){return r.json();}).then(function(data){
    var badge=document.getElementById('devReqBadge');
    if(data.length>0){if(badge){badge.innerText=data.length;badge.style.display='inline';}}
    else{if(badge)badge.style.display='none';}
    if(!data.length){el.innerHTML='<div class="dev-empty"><i class="fa-solid fa-inbox"></i>Không có yêu cầu nào đang chờ duyệt</div>';return;}
    var html='';
    data.forEach(function(r){
      var did=r.device_id||'—';
      var short=did.length>22?did.substring(0,22)+'...':did;
      html+='<div class="dev-req-card"><div class="dev-req-device"><i class="fa-solid fa-fingerprint" style="color:var(--purple);flex-shrink:0;margin-top:2px;"></i>'+short+'</div><div class="dev-req-meta"><span><i class="fa-regular fa-clock"></i> '+r.submitted_at_str+'</span><span><i class="fa-solid fa-hourglass-half"></i> '+r.val+' '+r.unit+'</span><span><i class="fa-solid fa-globe"></i> '+r.ip+'</span>'+(r.note?'<span><i class="fa-solid fa-note-sticky"></i> '+r.note+'</span>':'')+'</div><div class="dev-req-actions"><span class="badge-pending"><i class="fa-solid fa-clock"></i> Chờ duyệt</span><button class="btn-sm btn-sm-green" onclick="approveDeviceReq(\''+r.req_id.replace(/'/g,"\\'")+'\',' + '\''+did.replace(/'/g,"\\'")+'\',\''+r.val+'\',\''+r.unit+'\')"><i class="fa-solid fa-check"></i> Duyệt</button><button class="btn-sm btn-sm-red" onclick="rejectDeviceReq(\''+r.req_id.replace(/'/g,"\\'")+'\')"><i class="fa-solid fa-xmark"></i> Từ chối</button><button class="btn-sm btn-sm-blue" onclick="copyText(\''+did.replace(/'/g,"\\'")+'\', this)"><i class="fa-solid fa-copy"></i></button></div></div>';
    });
    el.innerHTML=html;
  }).catch(function(){el.innerHTML='<div class="dev-empty" style="color:var(--danger);"><i class="fa-solid fa-triangle-exclamation"></i>Lỗi tải dữ liệu</div>';});
}

function approveDeviceReq(reqId, deviceId, defVal, defUnit) {
  var units=['phút','tiếng','ngày','tháng','năm','permanent'];
  var un={'phút':'Phút','tiếng':'Tiếng','ngày':'Ngày','tháng':'Tháng','năm':'Năm','permanent':'Vĩnh viễn'};
  var opts=units.map(function(u){return '<option value="'+u+'"'+(u===defUnit?' selected':'')+'>'+un[u]+'</option>';}).join('');
  var modal=document.createElement('div');
  modal.style.cssText='position:fixed;inset:0;background:rgba(3,6,12,0.92);z-index:9999;display:flex;justify-content:center;align-items:center;backdrop-filter:blur(12px);';
  modal.innerHTML='<div style="background:rgba(10,16,28,0.98);border:1px solid rgba(0,200,255,0.35);border-radius:20px;padding:28px 24px;width:min(360px,92vw);box-shadow:0 0 60px rgba(0,200,255,0.15);"><div style="font-family:\'Orbitron\',sans-serif;font-size:0.95rem;font-weight:900;color:var(--blue);margin-bottom:16px;text-align:center;"><i class="fa-solid fa-shield-check"></i> Duyệt Thiết Bị</div><div style="font-size:0.75rem;color:var(--muted);margin-bottom:4px;text-transform:uppercase;font-weight:700;">Device ID</div><div style="font-size:0.75rem;background:rgba(0,0,0,0.4);padding:8px 12px;border-radius:9px;word-break:break-all;color:var(--text);margin-bottom:16px;">'+deviceId+'</div><div style="display:flex;gap:10px;margin-bottom:14px;"><div style="flex:1;"><div style="font-size:0.73rem;color:var(--muted);font-weight:700;text-transform:uppercase;margin-bottom:6px;">Thời gian</div><input type="number" id="approveVal" value="'+defVal+'" min="1" style="width:100%;padding:10px 12px;background:rgba(4,8,16,0.8);border:1px solid rgba(255,255,255,0.08);border-radius:9px;color:var(--text);font-size:0.88rem;outline:none;"></div><div style="flex:1;"><div style="font-size:0.73rem;color:var(--muted);font-weight:700;text-transform:uppercase;margin-bottom:6px;">Đơn vị</div><select id="approveUnit" style="width:100%;padding:10px 12px;background:rgba(4,8,16,0.8);border:1px solid rgba(255,255,255,0.08);border-radius:9px;color:var(--text);font-size:0.88rem;outline:none;">'+opts+'</select></div></div><div style="display:flex;gap:8px;"><button onclick="this.closest(\'div[style*=fixed]\').remove()" style="flex:1;padding:12px;background:rgba(255,255,255,0.05);border:1px solid rgba(255,255,255,0.1);border-radius:10px;color:var(--muted);font-weight:700;cursor:pointer;font-size:0.85rem;font-family:\'Inter\',sans-serif;">Hủy</button><button onclick="doApproveDevice(\''+reqId.replace(/'/g,"\\'")+'\',document.getElementById(\'approveVal\').value,document.getElementById(\'approveUnit\').value,this.closest(\'div[style*=fixed]\'))" style="flex:2;padding:12px;background:linear-gradient(135deg,#00c8ff,#a855f7);border:none;border-radius:10px;color:#000;font-weight:900;cursor:pointer;font-size:0.85rem;font-family:\'Inter\',sans-serif;"><i class="fa-solid fa-check"></i> XÁC NHẬN DUYỆT</button></div></div>';
  document.body.appendChild(modal);
}

function doApproveDevice(reqId, val, unit, modalEl) {
  fetch('/api/approve_device_request',{method:'POST',headers:{'Content-Type':'application/x-www-form-urlencoded'},body:'req_id='+encodeURIComponent(reqId)+'&val='+val+'&unit='+encodeURIComponent(unit)})
  .then(function(r){return r.json();}).then(function(d){
    if(modalEl) modalEl.remove();
    if(d.status==='success'){loadDeviceRequests(); loadApprovedDevices();}
    else{alert('Lỗi: '+(d.msg||'Không duyệt được!'));}
  });
}

function rejectDeviceReq(reqId) {
  if(!confirm('Từ chối yêu cầu duyệt này?')) return;
  fetch('/api/reject_device_request',{method:'POST',headers:{'Content-Type':'application/x-www-form-urlencoded'},body:'req_id='+encodeURIComponent(reqId)})
  .then(function(){loadDeviceRequests();});
}

function loadApprovedDevices() {
  var el=document.getElementById('approvedDevList');
  if(!el) return;
  el.innerHTML='<div style="color:var(--muted);font-size:0.83rem;text-align:center;padding:14px 0;">Đang tải...</div>';
  fetch('/api/list_approved_devices').then(function(r){return r.json();}).then(function(data){
    if(!data.length){el.innerHTML='<div class="dev-empty"><i class="fa-solid fa-shield-halved"></i>Chưa có thiết bị nào được duyệt</div>';return;}
    var html='';
    data.forEach(function(d){
      var icon=d.is_expired?'badge-no':'badge-yes';
      var short=d.device_id.length>24?d.device_id.substring(0,24)+'...':d.device_id;
      html+='<div style="background:rgba(16,217,138,0.03);border:1px solid rgba(16,217,138,0.12);border-radius:10px;padding:11px 13px;margin-bottom:7px;"><div style="display:flex;align-items:flex-start;justify-content:space-between;gap:8px;"><div style="font-size:0.76rem;color:var(--text);font-weight:700;word-break:break-all;flex:1;">'+short+'</div><span class="badge '+icon+'">'+(d.is_expired?'Hết hạn':'Còn hạn')+'</span></div><div style="font-size:0.72rem;color:var(--muted);margin-top:6px;display:flex;flex-wrap:wrap;gap:5px;"><span>⏳ '+d.time_left+'</span><span>📅 '+d.expiry_str+'</span><span>🌐 '+d.ip+'</span>'+(d.note?'<span>📝 '+d.note+'</span>':'')+'</div><div style="display:flex;gap:5px;margin-top:8px;"><button class="btn-sm btn-sm-green" onclick="extendApprovedDevice(\''+d.device_id.replace(/'/g,"\\'")+'\')"><i class="fa-solid fa-calendar-plus"></i> Gia hạn</button><button class="btn-sm btn-sm-red" onclick="deleteApprovedDevice(\''+d.device_id.replace(/'/g,"\\'")+'\')"><i class="fa-solid fa-trash"></i> Xóa</button><button class="btn-sm btn-sm-blue" onclick="copyText(\''+d.device_id.replace(/'/g,"\\'")+'\',this)"><i class="fa-solid fa-copy"></i></button></div></div>';
    });
    el.innerHTML=html;
  }).catch(function(){el.innerHTML='<div class="dev-empty" style="color:var(--danger);">Lỗi tải dữ liệu</div>';});
}

function doAdminAddID(e) {
  e.preventDefault();
  var did=document.getElementById('adminDeviceId').value.trim();
  var val=document.getElementById('adminDevVal').value;
  var unit=document.getElementById('adminDevUnit').value;
  var alertEl=document.getElementById('adminAddIDAlert');
  var btn=document.getElementById('adminAddIDBtn');
  if(!did){alertEl.style.cssText='display:block;background:rgba(244,63,94,0.1);border:1px solid rgba(244,63,94,0.3);color:var(--danger);border-radius:10px;padding:10px 13px;font-size:0.82rem;font-weight:700;margin-bottom:12px;';alertEl.innerHTML='<i class="fa-solid fa-triangle-exclamation"></i> Vui lòng nhập Device ID!';return;}
  btn.disabled=true;
  fetch('/api/add_device_id',{method:'POST',headers:{'Content-Type':'application/x-www-form-urlencoded'},body:'device_id='+encodeURIComponent(did)+'&val='+val+'&unit='+encodeURIComponent(unit)})
  .then(function(r){return r.json();}).then(function(d){
    if(d.status==='success'){alertEl.style.cssText='display:block;background:rgba(16,217,138,0.1);border:1px solid rgba(16,217,138,0.3);color:var(--success);border-radius:10px;padding:10px 13px;font-size:0.82rem;font-weight:700;margin-bottom:12px;';alertEl.innerHTML='<i class="fa-solid fa-circle-check"></i> Đã kích hoạt thành công!';document.getElementById('adminDeviceId').value='';loadApprovedDevices();}
    else{alertEl.style.cssText='display:block;background:rgba(244,63,94,0.1);border:1px solid rgba(244,63,94,0.3);color:var(--danger);border-radius:10px;padding:10px 13px;font-size:0.82rem;font-weight:700;margin-bottom:12px;';alertEl.innerHTML='<i class="fa-solid fa-triangle-exclamation"></i> '+(d.msg||'Lỗi!');}
    btn.disabled=false;
    setTimeout(function(){alertEl.style.display='none';},3000);
  });
}

function extendApprovedDevice(deviceId) {
  var units=['phút','tiếng','ngày','tháng','năm'];
  var un={'phút':'Phút','tiếng':'Tiếng','ngày':'Ngày','tháng':'Tháng','năm':'Năm'};
  var opts=units.map(function(u){return '<option value="'+u+'"'+(u==='ngày'?' selected':'')+'>'+un[u]+'</option>';}).join('');
  var modal=document.createElement('div');
  modal.style.cssText='position:fixed;inset:0;background:rgba(3,6,12,0.92);z-index:9999;display:flex;justify-content:center;align-items:center;backdrop-filter:blur(12px);';
  modal.innerHTML='<div style="background:rgba(10,16,28,0.98);border:1px solid rgba(16,217,138,0.3);border-radius:20px;padding:28px 24px;width:min(340px,92vw);"><div style="font-family:\'Orbitron\',sans-serif;font-size:0.9rem;font-weight:900;color:var(--success);margin-bottom:14px;text-align:center;"><i class="fa-solid fa-calendar-plus"></i> Gia Hạn Thiết Bị</div><div style="font-size:0.72rem;color:var(--muted);background:rgba(0,0,0,0.4);padding:8px 12px;border-radius:9px;word-break:break-all;margin-bottom:14px;">'+deviceId+'</div><div style="display:flex;gap:10px;margin-bottom:14px;"><div style="flex:1;"><div style="font-size:0.73rem;color:var(--muted);font-weight:700;text-transform:uppercase;margin-bottom:6px;">Thêm</div><input type="number" id="extVal" value="7" min="1" style="width:100%;padding:10px 12px;background:rgba(4,8,16,0.8);border:1px solid rgba(255,255,255,0.08);border-radius:9px;color:var(--text);font-size:0.88rem;outline:none;"></div><div style="flex:1;"><div style="font-size:0.73rem;color:var(--muted);font-weight:700;text-transform:uppercase;margin-bottom:6px;">Đơn vị</div><select id="extUnit" style="width:100%;padding:10px 12px;background:rgba(4,8,16,0.8);border:1px solid rgba(255,255,255,0.08);border-radius:9px;color:var(--text);font-size:0.88rem;outline:none;">'+opts+'</select></div></div><div style="display:flex;gap:8px;"><button onclick="this.closest(\'div[style*=fixed]\').remove()" style="flex:1;padding:12px;background:rgba(255,255,255,0.05);border:1px solid rgba(255,255,255,0.1);border-radius:10px;color:var(--muted);font-weight:700;cursor:pointer;font-size:0.85rem;font-family:\'Inter\',sans-serif;">Hủy</button><button onclick="doExtendDevice(\''+deviceId.replace(/'/g,"\\'")+'\',document.getElementById(\'extVal\').value,document.getElementById(\'extUnit\').value,this.closest(\'div[style*=fixed]\'))" style="flex:2;padding:12px;background:linear-gradient(135deg,#10d98a,#00c8ff);border:none;border-radius:10px;color:#000;font-weight:900;cursor:pointer;font-size:0.85rem;font-family:\'Inter\',sans-serif;"><i class="fa-solid fa-plus"></i> GIA HẠN NGAY</button></div></div>';
  document.body.appendChild(modal);
}

function doExtendDevice(deviceId, val, unit, modalEl) {
  fetch('/api/extend_approved_device',{method:'POST',headers:{'Content-Type':'application/x-www-form-urlencoded'},body:'device_id='+encodeURIComponent(deviceId)+'&val='+val+'&unit='+encodeURIComponent(unit)})
  .then(function(r){return r.json();}).then(function(d){
    if(modalEl) modalEl.remove();
    if(d.status==='success'){loadApprovedDevices();}
    else{alert('Lỗi: '+(d.msg||'Không gia hạn được!'));}
  });
}

function deleteApprovedDevice(deviceId) {
  if(!confirm('Xóa thiết bị đã duyệt: '+deviceId+'?')) return;
  fetch('/api/delete_approved_device',{method:'POST',headers:{'Content-Type':'application/x-www-form-urlencoded'},body:'device_id='+encodeURIComponent(deviceId)})
  .then(function(r){return r.json();}).then(function(){loadApprovedDevices();});
}

// NETWORK CANVAS
(function(){
  var cv=document.getElementById('network-canvas');
  if(!cv) return;
  var ctx=cv.getContext('2d'), pts=[];
  function rs(){cv.width=window.innerWidth;cv.height=window.innerHeight;pts=[];for(var i=0;i<50;i++)pts.push({x:Math.random()*cv.width,y:Math.random()*cv.height,vx:(Math.random()-0.5)*0.6,vy:(Math.random()-0.5)*0.6});}
  window.addEventListener('resize',rs);rs();
  function draw(){
    ctx.clearRect(0,0,cv.width,cv.height);
    pts.forEach(function(p){p.x+=p.vx;p.y+=p.vy;if(p.x<0||p.x>cv.width)p.vx*=-1;if(p.y<0||p.y>cv.height)p.vy*=-1;ctx.beginPath();ctx.arc(p.x,p.y,1.8,0,Math.PI*2);ctx.fillStyle='rgba(0,200,255,0.55)';ctx.fill();});
    for(var i=0;i<pts.length;i++)for(var j=i+1;j<pts.length;j++){var dist=Math.hypot(pts[i].x-pts[j].x,pts[i].y-pts[j].y);if(dist<110){ctx.beginPath();ctx.moveTo(pts[i].x,pts[i].y);ctx.lineTo(pts[j].x,pts[j].y);ctx.strokeStyle='rgba(0,200,255,'+(0.07*(1-dist/110))+')';ctx.lineWidth=1;ctx.stroke();}}
    requestAnimationFrame(draw);
  }
  draw();
})();
</script>
</body>
</html>
"""

FREE_KEY_HTML = """<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no">
<title>Nhận Key Miễn Phí</title>
<link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.4.0/css/all.min.css">
<style>
@import url('https://fonts.googleapis.com/css2?family=Orbitron:wght@700;900&family=Inter:wght@400;500;600;700;800&display=swap');
:root{--bg:#060b14;--blue:#00c8ff;--purple:#a855f7;--grad:linear-gradient(135deg,#00c8ff,#a855f7);--success:#10d98a;--danger:#f43f5e;--muted:#6b7a99;--text:#e2e8f0;}
*{box-sizing:border-box;margin:0;padding:0;font-family:'Inter',sans-serif;}
body{background:var(--bg);color:var(--text);min-height:100vh;display:flex;justify-content:center;align-items:center;padding:20px;position:relative;overflow:hidden;}
canvas{position:fixed;inset:0;z-index:0;pointer-events:none;}
.vip-badge{position:fixed;top:14px;right:14px;z-index:10;background:var(--grad);padding:6px 13px;border-radius:20px;font-size:0.7rem;font-weight:800;color:#000;display:flex;align-items:center;gap:5px;text-transform:uppercase;animation:bp 2.5s ease infinite;box-shadow:0 0 18px rgba(0,200,255,0.4);}
@keyframes bp{0%,100%{box-shadow:0 0 12px rgba(0,200,255,0.35)}50%{box-shadow:0 0 28px rgba(168,85,247,0.6)}}
.card{background:rgba(10,16,28,0.95);border:1px solid rgba(0,200,255,0.2);border-radius:22px;padding:32px 26px;width:min(420px,100%);text-align:center;box-shadow:0 0 60px rgba(0,200,255,0.1);position:relative;z-index:5;}
.spinner{width:50px;height:50px;border:3px solid rgba(0,200,255,0.1);border-top-color:var(--blue);border-radius:50%;animation:spin 1s linear infinite;margin:0 auto 20px;}
@keyframes spin{to{transform:rotate(360deg)}}
.scan-title{font-size:0.95rem;color:var(--blue);font-weight:800;margin-bottom:8px;}
.scan-sub{font-size:0.8rem;color:var(--muted);line-height:1.6;}
.scan-steps{margin-top:16px;text-align:left;display:flex;flex-direction:column;gap:8px;}
.step{display:flex;align-items:center;gap:10px;font-size:0.8rem;color:var(--muted);}
.step-dot{width:8px;height:8px;border-radius:50%;background:var(--blue);flex-shrink:0;animation:pulse 1.5s ease infinite;}
@keyframes pulse{0%,100%{opacity:0.4;transform:scale(0.9)}50%{opacity:1;transform:scale(1.2)}}
.res-icon{width:60px;height:60px;background:var(--grad);border-radius:50%;display:flex;align-items:center;justify-content:center;margin:0 auto 16px;font-size:1.5rem;color:#000;box-shadow:0 0 30px rgba(0,200,255,0.4);}
.res-title{font-family:'Orbitron',sans-serif;font-size:1rem;font-weight:900;color:#fff;margin-bottom:20px;}
.key-display{background:rgba(0,0,0,0.7);border:2px dashed rgba(16,217,138,0.4);border-radius:14px;padding:22px 16px;margin:0 0 18px;}
.key-text{font-family:'Orbitron',sans-serif;font-size:1.4rem;font-weight:900;color:var(--success);letter-spacing:2px;word-break:break-all;text-shadow:0 0 20px rgba(16,217,138,0.4);}
.key-sub{font-size:0.75rem;color:var(--muted);margin-top:8px;}
.copy-btn{display:flex;align-items:center;justify-content:center;gap:8px;width:100%;padding:14px;background:var(--grad);border:none;border-radius:12px;font-weight:900;font-size:0.92rem;cursor:pointer;color:#000;text-transform:uppercase;letter-spacing:0.5px;transition:0.2s;}
.copy-btn:hover{transform:translateY(-2px);box-shadow:0 8px 25px rgba(0,200,255,0.35);}
.footer-info{margin-top:20px;font-size:0.78rem;color:var(--muted);line-height:1.8;padding:14px;background:rgba(255,255,255,0.02);border-radius:12px;border:1px solid rgba(255,255,255,0.04);}
.footer-info strong{color:var(--text);}
</style>
</head>
<body>
<canvas id="fkc"></canvas>
<div class="vip-badge"><i class="fa-solid fa-crown"></i> ADMIN VĂN KHÁNH</div>
<div class="card" id="loadBox">
  <div class="spinner"></div>
  <div class="scan-title">ĐANG QUÉT & TẠO KEY...</div>
  <div class="scan-sub">Hệ thống đang xử lý. Vui lòng không đóng trang này!</div>
  <div class="scan-steps">
    <div class="step"><div class="step-dot"></div> Đang xác thực kết nối bảo mật...</div>
    <div class="step"><div class="step-dot" style="animation-delay:0.3s;"></div> Đang kiểm tra IP người dùng...</div>
    <div class="step"><div class="step-dot" style="animation-delay:0.6s;"></div> Đang phân bổ key từ máy chủ...</div>
  </div>
</div>
<div class="card" id="resBox" style="display:none;">
  <div class="res-icon"><i class="fa-solid fa-key"></i></div>
  <div class="res-title">MÃ KEY CỦA BẠN</div>
  <div class="key-display">
    <div class="key-text" id="keyVal">—</div>
    <div class="key-sub">Nhấn nút bên dưới để sao chép key</div>
  </div>
  <button class="copy-btn" onclick="cpKey()"><i class="fa-solid fa-copy"></i> NHẤN VÀO ĐÂY ĐỂ COPY KEY</button>
  <div class="footer-info">
    <div style="margin-bottom:4px;">Người cấp server: <strong>Văn Khánh VIP</strong></div>
    <div>Hỗ trợ Telegram: <strong style="color:var(--blue);">@vkhanh3010</strong></div>
    <div style="margin-top:8px;font-size:0.72rem;color:rgba(107,122,153,0.7);">Key chỉ dành cho mỗi thiết bị / IP. Không chia sẻ key này.</div>
  </div>
</div>
<script>
(function(){
  var cv=document.getElementById('fkc'),ctx=cv.getContext('2d'),pts=[];
  function rs(){cv.width=window.innerWidth;cv.height=window.innerHeight;pts=[];for(var i=0;i<40;i++)pts.push({x:Math.random()*cv.width,y:Math.random()*cv.height,vx:(Math.random()-0.5)*0.5,vy:(Math.random()-0.5)*0.5});}
  window.addEventListener('resize',rs);rs();
  function draw(){ctx.clearRect(0,0,cv.width,cv.height);pts.forEach(function(p){p.x+=p.vx;p.y+=p.vy;if(p.x<0||p.x>cv.width)p.vx*=-1;if(p.y<0||p.y>cv.height)p.vy*=-1;ctx.beginPath();ctx.arc(p.x,p.y,1.5,0,Math.PI*2);ctx.fillStyle='rgba(0,200,255,0.4)';ctx.fill();});
  for(var i=0;i<pts.length;i++)for(var j=i+1;j<pts.length;j++){var d=Math.hypot(pts[i].x-pts[j].x,pts[i].y-pts[j].y);if(d<100){ctx.beginPath();ctx.moveTo(pts[i].x,pts[i].y);ctx.lineTo(pts[j].x,pts[j].y);ctx.strokeStyle='rgba(168,85,247,'+(0.08*(1-d/100))+')';ctx.lineWidth=1;ctx.stroke();}}
  requestAnimationFrame(draw);}
  draw();
})();
var ipDataStr='',generatedKey=null;
function fetchIPThenGenerate(){
  fetch('https://get.geojs.io/v1/ip/geo.json').then(function(r){return r.json();}).then(function(d){if(d&&d.ip)ipDataStr='Client IP: '+d.ip+' | '+(d.city||'')+', '+(d.country||'');checkAndGenerate();}).catch(function(){checkAndGenerate();});
}
function checkAndGenerate(){
  var storedKey=localStorage.getItem('my_free_key');
  if(storedKey){fetch('/api/check_free_key_status',{method:'POST',headers:{'Content-Type':'application/x-www-form-urlencoded'},body:'key='+storedKey}).then(function(r){return r.json();}).then(function(d){if(d.valid){showKey(storedKey);}else{localStorage.removeItem('my_free_key');generateNew();}}).catch(function(){generateNew();});}
  else{setTimeout(generateNew,1800);}
}
function generateNew(){
  document.getElementById('loadBox').style.display='block';document.getElementById('resBox').style.display='none';
  fetch('/api/gen_free_task',{method:'POST',headers:{'Content-Type':'application/x-www-form-urlencoded'},body:'ip_info='+encodeURIComponent(ipDataStr)}).then(function(r){return r.json();}).then(function(d){if(d.key){localStorage.setItem('my_free_key',d.key);showKey(d.key);}}).catch(function(){document.getElementById('loadBox').innerHTML='<div style="color:#f43f5e;font-weight:800;">Lỗi kết nối máy chủ. Thử tải lại trang!</div>';});
}
function showKey(k){generatedKey=k;document.getElementById('loadBox').style.display='none';document.getElementById('resBox').style.display='block';document.getElementById('keyVal').innerText=k;}
function cpKey(){if(!generatedKey)return;navigator.clipboard.writeText(generatedKey).then(function(){alert('✅ Đã sao chép key thành công!');}).catch(function(){prompt('Sao chép thủ công:',generatedKey);});}
fetchIPThenGenerate();
</script>
</body>
</html>"""

CHECK_IP_KEY_HTML = """<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1.0,maximum-scale=1.0,user-scalable=no">
<title>Check IP Key</title>
<link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.4.0/css/all.min.css">
<style>
@import url('https://fonts.googleapis.com/css2?family=Orbitron:wght@500;700;900&family=Inter:wght@400;500;600;700;800&display=swap');
:root{--bg:#050c18;--panel:rgba(8,14,26,0.96);--border:rgba(0,210,255,0.13);--bh:rgba(0,210,255,0.35);--blue:#00d2ff;--purple:#a855f7;--g:linear-gradient(135deg,#00d2ff,#a855f7);--mt:#e2e8f0;--dim:#5a6a8a;--ok:#10d98a;--err:#f43f5e;--warn:#f59e0b;}
*{box-sizing:border-box;margin:0;padding:0;}
body{background:var(--bg);color:var(--mt);font-family:'Inter',sans-serif;min-height:100vh;padding-bottom:60px;overflow-x:hidden;}
canvas#nbg{position:fixed;inset:0;z-index:0;pointer-events:none;}
.topbar{position:fixed;top:0;left:0;right:0;z-index:50;height:56px;background:rgba(5,12,24,0.94);border-bottom:1px solid var(--border);backdrop-filter:blur(18px);display:flex;align-items:center;padding:0 14px;gap:10px;}
.bk{display:inline-flex;align-items:center;gap:6px;color:var(--blue);font-weight:700;font-size:0.8rem;text-decoration:none;padding:7px 12px;border:1px solid rgba(0,210,255,0.25);border-radius:10px;background:rgba(0,210,255,0.05);transition:all .2s;}
.bk:hover{background:rgba(0,210,255,0.12);}
.ttl{font-family:'Orbitron',sans-serif;font-size:0.82rem;font-weight:900;background:var(--g);-webkit-background-clip:text;-webkit-text-fill-color:transparent;letter-spacing:1.5px;}
.wrap{width:min(580px,100%);margin:0 auto;padding:74px 14px 0;position:relative;z-index:2;}
.sc{background:var(--panel);border:1.5px solid var(--bh);border-radius:18px;padding:20px;margin-bottom:16px;backdrop-filter:blur(22px);}
.slbl{font-size:0.69rem;font-weight:700;color:var(--dim);text-transform:uppercase;letter-spacing:.5px;margin-bottom:8px;}
.srow{display:flex;gap:9px;}
.sinp{flex:1;min-width:0;padding:13px 15px;background:rgba(3,7,14,.9);border:1.5px solid rgba(255,255,255,.07);border-radius:12px;color:var(--mt);font-size:0.88rem;font-weight:600;outline:none;font-family:'Inter',sans-serif;transition:.2s;}
.sinp:focus{border-color:var(--blue);box-shadow:0 0 0 3px rgba(0,210,255,.09);}
.sbtn{flex-shrink:0;padding:13px 18px;background:var(--g);border:none;border-radius:12px;color:#000;font-weight:900;font-size:0.86rem;cursor:pointer;display:flex;align-items:center;gap:6px;transition:.2s;font-family:'Inter',sans-serif;}
.sbtn:hover{transform:translateY(-2px);box-shadow:0 8px 24px rgba(0,210,255,.35);}
.sbtn:disabled{opacity:.4;cursor:not-allowed;}
.ebox{background:rgba(244,63,94,.06);border:1px solid rgba(244,63,94,.28);border-radius:16px;padding:20px;display:none;margin-bottom:16px;text-align:center;}
.emsg{font-size:.86rem;font-weight:700;color:var(--err);}
.results{display:none;}
.card{background:var(--panel);border:1px solid var(--border);border-radius:16px;padding:16px 18px;margin-bottom:12px;backdrop-filter:blur(18px);}
.card-hd{display:flex;align-items:center;gap:8px;margin-bottom:12px;padding-bottom:10px;border-bottom:1px solid rgba(255,255,255,.05);}
.card-dot{width:8px;height:8px;border-radius:50%;background:var(--ok);box-shadow:0 0 9px rgba(16,217,138,.7);}
.card-ttl{font-size:.78rem;font-weight:800;color:var(--blue);text-transform:uppercase;letter-spacing:.6px;}
.drow{display:flex;align-items:flex-start;gap:12px;padding:10px 0;border-bottom:1px solid rgba(255,255,255,.04);}
.drow:last-child{border-bottom:none;}
.dic{width:32px;height:32px;border-radius:9px;background:rgba(0,210,255,.08);display:flex;align-items:center;justify-content:center;font-size:.8rem;color:var(--blue);flex-shrink:0;}
.dlabel{font-size:.68rem;color:var(--dim);font-weight:700;text-transform:uppercase;letter-spacing:.4px;margin-bottom:3px;}
.dval{font-size:.88rem;font-weight:700;color:var(--mt);}
.b-act{background:rgba(16,217,138,.1);color:var(--ok);border:1px solid rgba(16,217,138,.25);padding:3px 10px;border-radius:20px;font-size:.72rem;font-weight:800;}
.b-inact{background:rgba(245,158,11,.1);color:var(--warn);border:1px solid rgba(245,158,11,.25);padding:3px 10px;border-radius:20px;font-size:.72rem;font-weight:800;}
.b-exp{background:rgba(244,63,94,.1);color:var(--err);border:1px solid rgba(244,63,94,.25);padding:3px 10px;border-radius:20px;font-size:.72rem;font-weight:800;}
.devitem{background:rgba(168,85,247,.05);border:1px solid rgba(168,85,247,.15);border-radius:11px;padding:12px;margin-bottom:8px;}
.devnum{font-size:.72rem;font-weight:800;color:var(--purple);text-transform:uppercase;letter-spacing:.5px;margin-bottom:8px;}
.devrow{display:flex;justify-content:space-between;align-items:center;padding:4px 0;font-size:.78rem;}
.dkey{color:var(--dim);}
.dval2{color:var(--mt);font-weight:700;display:flex;align-items:center;gap:5px;}
.cpb{background:rgba(0,210,255,.08);border:1px solid rgba(0,210,255,.2);color:var(--blue);border-radius:6px;cursor:pointer;font-family:'Inter',sans-serif;font-weight:700;}
.gcell{background:rgba(0,0,0,.3);border-radius:10px;padding:10px 12px;}
.gcell.full{grid-column:1/-1;}
.glbl{font-size:.65rem;color:var(--dim);font-weight:700;text-transform:uppercase;margin-bottom:4px;}
.gval{font-size:.84rem;font-weight:700;}
.geo-grid{display:grid;grid-template-columns:1fr 1fr;gap:8px;}
</style>
</head>
<body>
<canvas id="nbg"></canvas>
<div class="topbar">
  <a href="/" class="bk"><i class="fa-solid fa-arrow-left"></i> Quay lại</a>
  <div class="ttl">CHECK IP KEY</div>
</div>
<div class="wrap">
  <div class="sc">
    <div class="slbl">Nhập mã key để kiểm tra chi tiết</div>
    <div class="srow">
      <input class="sinp" id="inp" type="text" placeholder="Nhập mã key..." autocomplete="off">
      <button class="sbtn" id="sbtn" onclick="doCheck()"><i class="fa-solid fa-magnifying-glass"></i> Kiểm Tra</button>
    </div>
  </div>
  <div class="ebox" id="ebox"><div class="emsg" id="emsg"></div></div>
  <div class="results" id="results">
    <div class="card">
      <div class="card-hd"><div class="card-dot"></div><div class="card-ttl">Thông Tin Key</div></div>
      <div class="drow"><div class="dic"><i class="fa-solid fa-key"></i></div><div><div class="dlabel">Mã Key</div><div class="dval" id="r-key">—</div></div></div>
      <div class="drow"><div class="dic"><i class="fa-solid fa-circle-dot"></i></div><div><div class="dlabel">Trạng Thái</div><div id="r-status-wrap">—</div></div></div>
      <div class="drow"><div class="dic"><i class="fa-solid fa-clock"></i></div><div><div class="dlabel">Thời Hạn</div><div class="dval" id="r-dur">—</div></div></div>
      <div class="drow"><div class="dic"><i class="fa-solid fa-globe"></i></div><div><div class="dlabel">IP Kích Hoạt</div><div class="dval" id="r-ip">—</div></div></div>
      <div class="drow"><div class="dic"><i class="fa-solid fa-bolt"></i></div><div><div class="dlabel">Kích Hoạt Lúc</div><div class="dval" id="r-act">—</div></div></div>
      <div class="drow"><div class="dic"><i class="fa-solid fa-calendar"></i></div><div><div class="dlabel">Ngày Tạo</div><div class="dval" id="r-created">—</div></div></div>
      <div class="drow"><div class="dic"><i class="fa-solid fa-user"></i></div><div><div class="dlabel">Thông Tin Tạo</div><div class="dval" id="r-creator">—</div></div></div>
    </div>
    <div class="card" id="geoCard" style="display:none;">
      <div class="card-hd"><div class="card-dot" style="background:var(--purple);box-shadow:0 0 9px rgba(168,85,247,.7);"></div><div class="card-ttl" style="color:var(--purple);">Vị Trí IP</div></div>
      <div class="geo-grid" id="geoGrid"></div>
    </div>
    <div class="card" id="devCard" style="display:none;">
      <div class="card-hd"><div class="card-dot" style="background:var(--warn);box-shadow:0 0 9px rgba(245,158,11,.7);"></div><div class="card-ttl" style="color:var(--warn);">Thiết Bị Đã Kích Hoạt</div></div>
      <div id="devList"></div>
    </div>
  </div>
</div>
<script>
(function(){
  var cv=document.getElementById('nbg'),ctx=cv.getContext('2d'),pts=[];
  function rs(){cv.width=window.innerWidth;cv.height=window.innerHeight;pts=[];for(var i=0;i<45;i++)pts.push({x:Math.random()*cv.width,y:Math.random()*cv.height,vx:(Math.random()-0.5)*0.55,vy:(Math.random()-0.5)*0.55});}
  window.addEventListener('resize',rs);rs();
  function draw(){ctx.clearRect(0,0,cv.width,cv.height);pts.forEach(function(p){p.x+=p.vx;p.y+=p.vy;if(p.x<0||p.x>cv.width)p.vx*=-1;if(p.y<0||p.y>cv.height)p.vy*=-1;ctx.beginPath();ctx.arc(p.x,p.y,1.6,0,Math.PI*2);ctx.fillStyle='rgba(0,210,255,0.45)';ctx.fill();});
  for(var i=0;i<pts.length;i++)for(var j=i+1;j<pts.length;j++){var d=Math.hypot(pts[i].x-pts[j].x,pts[i].y-pts[j].y);if(d<105){ctx.beginPath();ctx.moveTo(pts[i].x,pts[i].y);ctx.lineTo(pts[j].x,pts[j].y);ctx.strokeStyle='rgba(168,85,247,'+(0.07*(1-d/105))+')';ctx.lineWidth=1;ctx.stroke();}}
  requestAnimationFrame(draw);}
  draw();
})();
function cpTxt(t,btn){navigator.clipboard.writeText(t);if(btn){var o=btn.innerHTML;btn.innerHTML='<i class="fa-solid fa-check"></i>';setTimeout(function(){btn.innerHTML=o;},1200);}}
function renderGeo(ip,geo){
  var cm={'Vietnam':'Việt Nam','United States':'Hoa Kỳ','China':'Trung Quốc','Japan':'Nhật Bản','South Korea':'Hàn Quốc','Singapore':'Singapore','Thailand':'Thái Lan','Germany':'Đức','United Kingdom':'Anh','Australia':'Úc','Canada':'Canada','Russia':'Nga','India':'Ấn Độ'};
  var country=cm[geo.country]||geo.country||'—';
  var lat=geo.latitude||'',lng=geo.longitude||'';
  var mapLink=lat&&lng?'<a href="https://www.google.com/maps?q='+lat+','+lng+'" target="_blank" style="display:inline-flex;align-items:center;gap:5px;color:var(--purple);text-decoration:none;font-weight:700;font-size:0.78rem;border:1px solid rgba(168,85,247,0.25);padding:5px 12px;border-radius:8px;margin-top:8px;"><i class="fa-solid fa-map-location-dot"></i> Xem bản đồ Google Maps</a>':'';
  document.getElementById('geoGrid').innerHTML='<div class="gcell full"><div class="glbl">Địa Chỉ IP</div><div class="gval" style="font-family:\'Orbitron\',sans-serif;color:var(--ok);">'+(geo.ip||ip)+'</div></div><div class="gcell"><div class="glbl">Quốc Gia</div><div class="gval">'+country+'</div></div><div class="gcell"><div class="glbl">Thành Phố</div><div class="gval">'+(geo.city||'—')+'</div></div><div class="gcell"><div class="glbl">Múi Giờ</div><div class="gval">'+(geo.timezone||'—')+'</div></div><div class="gcell"><div class="glbl">Khu Vực</div><div class="gval">'+(geo.region||'—')+'</div></div><div class="gcell full"><div class="glbl">Nhà Mạng</div><div class="gval" style="color:var(--blue);">'+(geo.organization_name||geo.org||'—')+'</div></div>'+(lat&&lng?'<div class="gcell"><div class="glbl">Vĩ Độ</div><div class="gval">'+lat+'</div></div><div class="gcell"><div class="glbl">Kinh Độ</div><div class="gval">'+lng+'</div></div>':'')+'<div class="gcell full">'+mapLink+'</div>';
}
function doCheck(){
  var key=document.getElementById('inp').value.trim();
  if(!key){alert('Vui lòng nhập mã key!');return;}
  var btn=document.getElementById('sbtn'); btn.disabled=true;
  document.getElementById('results').style.display='none';
  document.getElementById('ebox').style.display='none';
  document.getElementById('geoCard').style.display='none';
  document.getElementById('devCard').style.display='none';
  fetch('/api/get_key_ip_info',{method:'POST',headers:{'Content-Type':'application/x-www-form-urlencoded'},body:'key='+encodeURIComponent(key)})
  .then(function(r){return r.json();}).then(function(d){
    if(!d.exists){document.getElementById('emsg').innerHTML='<i class="fa-solid fa-triangle-exclamation"></i> '+(d.msg||'Key không tồn tại!');document.getElementById('ebox').style.display='block';btn.disabled=false;return;}
    document.getElementById('r-key').innerText=d.key||'—';
    document.getElementById('r-dur').innerText=d.duration||'—';
    var st=d.status||'';
    var scls=st==='Đã kích hoạt'?'b-act':(st==='Chưa kích hoạt'?'b-inact':'b-exp');
    document.getElementById('r-status-wrap').innerHTML='<span class="'+scls+'">'+st+'</span>';
    document.getElementById('r-ip').innerText=d.client_ip||'— Chưa có —';
    document.getElementById('r-act').innerText=d.activated_time||'—';
    document.getElementById('r-created').innerText=d.created_at||'—';
    document.getElementById('r-creator').innerText=d.creator_info||'—';
    document.getElementById('results').style.display='block';
    var devs=d.devices||[];
    if(devs.length>0){
      var dh='';
      devs.forEach(function(dev,idx){
        var did=dev.device_id||'—',exp=dev.expiry_str||'—',short=did.length>22?did.substring(0,22)+'...':did;
        dh+='<div class="devitem"><div class="devnum"><i class="fa-solid fa-mobile-screen-button"></i> Thiết Bị #'+(idx+1)+'</div><div class="devrow"><span class="dkey">Machine ID</span><span class="dval2">'+short+' <button class="cpb" style="padding:3px 6px;font-size:.62rem;" onclick="cpTxt(\''+did.replace(/'/g,"\\'")+'\',this)"><i class=\'fa-solid fa-copy\'></i></button></span></div><div class="devrow"><span class="dkey">Hạn sử dụng</span><span class="dval2">'+exp+'</span></div></div>';
      });
      document.getElementById('devList').innerHTML=dh;
      document.getElementById('devCard').style.display='block';
    }
    if(d.client_ip){
      document.getElementById('geoCard').style.display='block';
      fetch('https://get.geojs.io/v1/ip/geo/'+encodeURIComponent(d.client_ip)+'.json').then(function(r){return r.json();}).then(function(geo){renderGeo(d.client_ip,geo);}).catch(function(){document.getElementById('geoGrid').innerHTML='<div class="gcell full" style="color:var(--err);">Không thể tra cứu vị trí IP.</div>';});
    }
    btn.disabled=false;
  }).catch(function(){document.getElementById('emsg').innerHTML='<i class="fa-solid fa-plug-circle-xmark"></i> Lỗi kết nối máy chủ.';document.getElementById('ebox').style.display='block';btn.disabled=false;});
}
(function(){var params=new URLSearchParams(window.location.search),k=params.get('key');if(k){document.getElementById('inp').value=k;setTimeout(doCheck,300);}})();
</script>
</body>
</html>"""

DEVICE_REG_HTML = """<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no">
<title>Đăng Ký Thiết Bị</title>
<link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.4.0/css/all.min.css">
<style>
@import url('https://fonts.googleapis.com/css2?family=Orbitron:wght@700;900&family=Inter:wght@400;500;600;700;800&display=swap');
:root{--bg:#060b14;--blue:#00c8ff;--purple:#a855f7;--grad:linear-gradient(135deg,#00c8ff,#a855f7);--success:#10d98a;--danger:#f43f5e;--warn:#f59e0b;--muted:#6b7a99;--text:#e2e8f0;}
*{box-sizing:border-box;margin:0;padding:0;font-family:'Inter',sans-serif;}
body{background:var(--bg);color:var(--text);min-height:100vh;display:flex;justify-content:center;align-items:flex-start;padding:20px 16px 40px;position:relative;overflow-x:hidden;}
canvas{position:fixed;inset:0;z-index:0;pointer-events:none;}
.vip-badge{position:fixed;top:14px;right:14px;z-index:10;background:var(--grad);padding:6px 13px;border-radius:20px;font-size:0.7rem;font-weight:800;color:#000;display:flex;align-items:center;gap:5px;text-transform:uppercase;animation:bp 2.5s ease infinite;box-shadow:0 0 18px rgba(0,200,255,0.4);}
@keyframes bp{0%,100%{box-shadow:0 0 12px rgba(0,200,255,0.35)}50%{box-shadow:0 0 28px rgba(168,85,247,0.6)}}
.wrap{width:min(440px,100%);margin:0 auto;padding-top:72px;position:relative;z-index:5;}
.header{text-align:center;margin-bottom:28px;}
.hd-icon{width:66px;height:66px;background:var(--grad);border-radius:50%;display:flex;align-items:center;justify-content:center;margin:0 auto 14px;font-size:1.6rem;color:#000;box-shadow:0 0 30px rgba(0,200,255,0.4);}
.hd-title{font-family:'Orbitron',sans-serif;font-size:1.3rem;font-weight:900;background:var(--grad);-webkit-background-clip:text;-webkit-text-fill-color:transparent;letter-spacing:2px;margin-bottom:6px;}
.hd-sub{font-size:0.8rem;color:var(--muted);}
.card{background:rgba(10,16,28,0.95);border:1px solid rgba(0,200,255,0.18);border-radius:20px;padding:24px;margin-bottom:14px;box-shadow:0 20px 60px rgba(0,0,0,0.7);backdrop-filter:blur(24px);}
.fg{margin-bottom:14px;}
.fg label{display:block;font-size:0.72rem;font-weight:700;color:var(--muted);text-transform:uppercase;letter-spacing:0.5px;margin-bottom:7px;}
.fg input,.fg select,.fg textarea{width:100%;padding:12px 14px;background:rgba(4,8,16,0.85);border:1px solid rgba(255,255,255,0.08);border-radius:11px;color:var(--text);font-size:0.88rem;font-weight:500;outline:none;font-family:'Inter',sans-serif;transition:0.2s;}
.fg input:focus,.fg select:focus,.fg textarea:focus{border-color:var(--blue);box-shadow:0 0 0 3px rgba(0,200,255,0.1);}
.fg textarea{resize:none;height:70px;}
.fg select option{background:#0a0e1a;}
.row2{display:flex;gap:10px;}
.row2>div{flex:1;}
.btn-sub{width:100%;padding:14px;background:var(--grad);border:none;border-radius:12px;color:#000;font-weight:900;font-size:0.92rem;cursor:pointer;display:flex;align-items:center;justify-content:center;gap:8px;transition:0.2s;letter-spacing:0.4px;margin-top:4px;}
.btn-sub:hover{transform:translateY(-2px);box-shadow:0 8px 28px rgba(0,200,255,0.35);}
.btn-sub:disabled{opacity:0.5;cursor:not-allowed;transform:none;}
.alert{border-radius:12px;padding:14px 16px;font-size:0.84rem;font-weight:700;display:none;margin-top:12px;}
.alert-success{background:rgba(16,217,138,0.08);border:1px solid rgba(16,217,138,0.3);color:var(--success);}
.alert-error{background:rgba(244,63,94,0.08);border:1px solid rgba(244,63,94,0.3);color:var(--danger);}
.info-box{background:rgba(0,200,255,0.04);border:1px solid rgba(0,200,255,0.15);border-radius:14px;padding:14px 16px;font-size:0.8rem;color:var(--muted);line-height:1.75;}
.info-box strong{color:var(--text);}
.uuid-display{background:rgba(0,0,0,0.4);border:1px dashed rgba(16,217,138,0.3);border-radius:9px;padding:10px 13px;font-family:'Orbitron',sans-serif;font-size:0.7rem;color:var(--success);word-break:break-all;margin-bottom:10px;letter-spacing:0.5px;}
</style>
</head>
<body>
<canvas id="drCv"></canvas>
<div class="vip-badge"><i class="fa-solid fa-crown"></i> ADMIN VĂN KHÁNH</div>
<div class="wrap">
  <div class="header">
    <div class="hd-icon"><i class="fa-solid fa-mobile-screen-button"></i></div>
    <div class="hd-title">ĐĂNG KÝ THIẾT BỊ</div>
    <div class="hd-sub">Gửi yêu cầu duyệt Device ID của bạn tới Admin</div>
  </div>
  <div class="card">
    <!-- Hiển thị Device ID ổn định của thiết bị này -->
    <div style="margin-bottom:16px;">
      <div style="font-size:0.72rem;font-weight:700;color:var(--muted);text-transform:uppercase;letter-spacing:0.5px;margin-bottom:7px;"><i class="fa-solid fa-fingerprint" style="color:var(--blue);margin-right:5px;"></i> Device ID Ổn Định Của Bạn</div>
      <div class="uuid-display" id="myDevUUID">Đang tạo...</div>
      <div style="font-size:0.7rem;color:var(--muted);">ID này được tạo một lần và lưu vào thiết bị. Dùng ID này để đăng ký.</div>
    </div>
    <form id="devRegForm" onsubmit="submitDeviceReq(event)">
      <div class="fg">
        <label><i class="fa-solid fa-fingerprint" style="color:var(--blue);"></i> Device ID / Machine ID</label>
        <input type="text" id="devId" required placeholder="Dán Device ID của thiết bị vào đây...">
      </div>
      <div class="fg">
        <label><i class="fa-solid fa-hourglass-half" style="color:var(--purple);"></i> Thời gian sử dụng mong muốn</label>
        <div class="row2">
          <div><input type="number" id="devVal" value="7" min="1" placeholder="Số lượng"></div>
          <div><select id="devUnit"><option value="phút">Phút</option><option value="tiếng">Tiếng</option><option value="ngày" selected>Ngày</option><option value="tháng">Tháng</option><option value="năm">Năm</option></select></div>
        </div>
      </div>
      <div class="fg">
        <label><i class="fa-solid fa-note-sticky" style="color:var(--warn);"></i> Ghi chú (tuỳ chọn)</label>
        <textarea id="devNote" placeholder="Lý do xin duyệt, tên thiết bị,..."></textarea>
      </div>
      <div class="alert alert-success" id="alertOk"></div>
      <div class="alert alert-error" id="alertErr"></div>
      <button type="submit" class="btn-sub" id="subBtn"><i class="fa-solid fa-paper-plane"></i> GỬI YÊU CẦU DUYỆT</button>
    </form>
  </div>
  <div class="info-box">
    <div style="font-weight:800;color:var(--blue);margin-bottom:8px;"><i class="fa-solid fa-circle-info"></i> Hướng dẫn</div>
    <div>1. Device ID ổn định đã được điền tự động phía trên. Copy và dán vào ô Device ID.</div>
    <div>2. Chọn thời gian sử dụng mong muốn.</div>
    <div>3. Nhấn <strong>Gửi Yêu Cầu</strong> và chờ Admin duyệt.</div>
    <div style="margin-top:8px;">Liên hệ Admin: <strong style="color:var(--blue);">@vkhanh3010</strong></div>
  </div>
</div>
<script>
(function(){
  var cv=document.getElementById('drCv');
  if(!cv)return;
  var ctx=cv.getContext('2d'),pts=[];
  function rs(){cv.width=window.innerWidth;cv.height=window.innerHeight;pts=[];for(var i=0;i<45;i++)pts.push({x:Math.random()*cv.width,y:Math.random()*cv.height,vx:(Math.random()-0.5)*0.55,vy:(Math.random()-0.5)*0.55});}
  window.addEventListener('resize',rs);rs();
  function draw(){ctx.clearRect(0,0,cv.width,cv.height);pts.forEach(function(p){p.x+=p.vx;p.y+=p.vy;if(p.x<0||p.x>cv.width)p.vx*=-1;if(p.y<0||p.y>cv.height)p.vy*=-1;ctx.beginPath();ctx.arc(p.x,p.y,1.6,0,Math.PI*2);ctx.fillStyle='rgba(0,200,255,0.45)';ctx.fill();});
  for(var i=0;i<pts.length;i++)for(var j=i+1;j<pts.length;j++){var d=Math.hypot(pts[i].x-pts[j].x,pts[i].y-pts[j].y);if(d<105){ctx.beginPath();ctx.moveTo(pts[i].x,pts[i].y);ctx.lineTo(pts[j].x,pts[j].y);ctx.strokeStyle='rgba(168,85,247,'+(0.07*(1-d/105))+')';ctx.lineWidth=1;ctx.stroke();}}
  requestAnimationFrame(draw);}
  draw();
})();
// Generate stable UUID
function getStableDeviceUUID(){
  var k='__vk_device_uuid__',stored=localStorage.getItem(k);
  if(stored&&stored.length>10)return stored;
  var uuid='DEV-'+'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g,function(c){var r=Math.random()*16|0,v=c==='x'?r:(r&0x3|0x8);return v.toString(16);}).toUpperCase();
  localStorage.setItem(k,uuid);return uuid;
}
var myUUID=getStableDeviceUUID();
document.getElementById('myDevUUID').innerText=myUUID;
// Auto-fill Device ID field
document.getElementById('devId').value=myUUID;
function submitDeviceReq(e){
  e.preventDefault();
  var did=document.getElementById('devId').value.trim();
  var val=document.getElementById('devVal').value;
  var unit=document.getElementById('devUnit').value;
  var note=document.getElementById('devNote').value.trim();
  var ok=document.getElementById('alertOk'),err=document.getElementById('alertErr'),btn=document.getElementById('subBtn');
  ok.style.display='none';err.style.display='none';
  if(!did){err.innerHTML='<i class="fa-solid fa-triangle-exclamation"></i> Vui lòng nhập Device ID!';err.style.display='block';return;}
  btn.disabled=true;btn.innerHTML='<div style="width:20px;height:20px;border:2px solid rgba(0,0,0,0.2);border-top-color:#000;border-radius:50%;animation:spin 0.75s linear infinite;display:inline-block;vertical-align:middle;margin-right:6px;"></div> Đang gửi...';
  fetch('/api/submit_device_request',{method:'POST',headers:{'Content-Type':'application/x-www-form-urlencoded'},body:'device_id='+encodeURIComponent(did)+'&val='+val+'&unit='+encodeURIComponent(unit)+'&note='+encodeURIComponent(note)})
  .then(function(r){return r.json();}).then(function(d){
    btn.disabled=false;btn.innerHTML='<i class="fa-solid fa-paper-plane"></i> GỬI YÊU CẦU DUYỆT';
    if(d.status==='success'){ok.innerHTML='<i class="fa-solid fa-circle-check"></i> Đã gửi yêu cầu! Chờ Admin duyệt.';ok.style.display='block';}
    else if(d.status==='exists'){err.innerHTML='<i class="fa-solid fa-clock"></i> Device ID này đang chờ duyệt rồi!';err.style.display='block';}
    else if(d.status==='already_approved'){ok.innerHTML='<i class="fa-solid fa-shield-check"></i> Device ID này đã được duyệt và còn hạn!';ok.style.display='block';}
    else{err.innerHTML='<i class="fa-solid fa-triangle-exclamation"></i> '+(d.msg||'Lỗi gửi yêu cầu!');err.style.display='block';}
  }).catch(function(){btn.disabled=false;btn.innerHTML='<i class="fa-solid fa-paper-plane"></i> GỬI YÊU CẦU DUYỆT';err.innerHTML='<i class="fa-solid fa-triangle-exclamation"></i> Lỗi kết nối máy chủ!';err.style.display='block';});
}
</script>
</body>
</html>"""

UI_TEMPLATE = HTML_P1 + HTML_P2 + HTML_P3 + HTML_P5

# ============================================================
# STARTUP — Khởi động bot polling trong thread riêng
# ============================================================
def _start_polling_thread():
    """Chờ 3 giây rồi bắt đầu polling để server kịp khởi động"""
    time.sleep(3)
    tg_send(TG_ADMIN_ID,
        f'🟢 <b>SERVER ĐÃ KHỞI ĐỘNG</b>\n'
        f'━━━━━━━━━━━━━━━━━━━\n'
        f'🖥️ Server đã sẵn sàng hoạt động!\n'
        f'📂 DB: <code>{DB_FILE}</code>\n'
        f'🕐 {datetime.now(VN_TZ).strftime("%d/%m/%Y %H:%M:%S")}\n'
        f'━━━━━━━━━━━━━━━━━━━\n'
        f'Gõ /help để xem danh sách lệnh.'
    )
    start_bot_polling()


# Chỉ start polling khi chạy thực tế (không phải khi import)
import sys
if 'gunicorn' in sys.modules or __name__ == '__main__':
    bot_thread = threading.Thread(target=_start_polling_thread, daemon=True)
    bot_thread.start()

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 8000))
    app.run(port=port, host='0.0.0.0', threaded=True)
