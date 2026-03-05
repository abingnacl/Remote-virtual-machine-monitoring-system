from flask import Flask, jsonify, render_template
import importlib
import os
import re
import getpass
import shlex
import subprocess
import time
from datetime import datetime, timedelta


load_dotenv = None
if importlib.util.find_spec('dotenv') is not None:  # pragma: no cover
    load_dotenv = importlib.import_module('dotenv').load_dotenv

paramiko = None
if importlib.util.find_spec('paramiko') is not None:  # pragma: no cover
    paramiko = importlib.import_module('paramiko')


app = Flask(__name__)

if load_dotenv:
    load_dotenv()


# VMware Workstation（Ubuntu）主机：通过 SSH 远程执行 vmrun/ps/find 来采集虚拟机状态。
WORKSTATION_CONFIG = {
    'host': os.getenv('VMWARE_HOST', '192.168.0.221'),
    # 'user': os.getenv('VMWARE_USER', getpass.getuser()),
    'user': os.getenv('VMWARE_USER', 'user'),
    'password': os.getenv('VMWARE_PASSWORD', ''),
    'port': int(os.getenv('VMWARE_SSH_PORT', '22')),
    'ssh_key': os.getenv('VMWARE_SSH_KEY', ''),
}


def _guess_default_ssh_key_path() -> str:
    candidates = [
        os.path.expanduser('~/.ssh/id_ed25519'),
        os.path.expanduser('~/.ssh/id_rsa'),
        os.path.expanduser('~/.ssh/id_ecdsa'),
        os.path.expanduser('~/.ssh/id_dsa'),
    ]
    for path in candidates:
        if os.path.exists(path):
            return path
    return ''


if not WORKSTATION_CONFIG['ssh_key']:
    WORKSTATION_CONFIG['ssh_key'] = _guess_default_ssh_key_path()

WORKSTATION_CONNECT_TIMEOUT = int(os.getenv('VMWARE_CONNECT_TIMEOUT', '8'))
VM_SCAN_ROOTS = [
    p.strip()
    for p in os.getenv('VMWARE_VM_SCAN_ROOTS', '/home,/vm,/data,/opt').split(',')
    if p.strip()
]

VMRUN_TARGET = os.getenv('VMWARE_VMRUN_TARGET', 'ws').strip()  # ws/player/fusion/server
VMRUN_CMD = os.getenv('VMWARE_VMRUN_CMD', 'vmrun').strip() or 'vmrun'

# 缓存配置（减少全盘扫描和卡顿）
VM_CACHE_TTL = int(os.getenv('VMWARE_CACHE_TTL', '15'))
VMX_CACHE_TTL = int(os.getenv('VMWARE_VMX_CACHE_TTL', '60'))

_last_vms_cache = {
    'timestamp': 0.0,
    'vms': [],
}

_last_vmx_cache = {
    'timestamp': 0.0,
    'vmx_paths': [],
}


def _shell_quote(value: str) -> str:
    return "'" + value.replace("'", "'\"'\"'") + "'"


def _ssh_exec(command: str, timeout: int = 20):
    """在 Linux Workstation 主机上执行命令。优先 paramiko，回退系统 ssh。

    注意：系统 ssh 回退模式无法交互输入密码；建议配置免密密钥。
    """
    host = WORKSTATION_CONFIG['host']
    user = WORKSTATION_CONFIG['user']
    port = WORKSTATION_CONFIG['port']
    password = WORKSTATION_CONFIG['password']
    key_file = WORKSTATION_CONFIG['ssh_key']

    if paramiko is not None:
        client = paramiko.SSHClient()
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        try:
            connect_kwargs = {
                'hostname': host,
                'port': port,
                'username': user,
                'timeout': WORKSTATION_CONNECT_TIMEOUT,
                'banner_timeout': WORKSTATION_CONNECT_TIMEOUT,
                'auth_timeout': WORKSTATION_CONNECT_TIMEOUT,
                'look_for_keys': True,
                'allow_agent': True,
            }
            if key_file:
                connect_kwargs['key_filename'] = key_file
            if password:
                connect_kwargs['password'] = password

            client.connect(**connect_kwargs)
            stdin, stdout, stderr = client.exec_command(command, timeout=timeout)
            out = stdout.read().decode('utf-8', errors='replace')
            err = stderr.read().decode('utf-8', errors='replace')
            status = stdout.channel.recv_exit_status()
            return status, out, err
        except Exception as e:
            msg = str(e)
            if 'No authentication methods available' in msg or 'Authentication failed' in msg:
                hint = (
                    'SSH 认证失败：请配置 VMWARE_SSH_KEY(推荐) 或 VMWARE_PASSWORD。'
                    '注意：VMWARE_PASSWORD 只有在已安装 paramiko 时才可用；'
                    '若仅使用系统 ssh 回退模式，必须使用密钥免密登录。'
                )
                return 255, '', f'{type(e).__name__}: {msg}\n{hint}'
            return 255, '', f'{type(e).__name__}: {msg}'
        finally:
            client.close()

    ssh_cmd = [
        'ssh',
        '-o', 'StrictHostKeyChecking=no',
        '-o', f'ConnectTimeout={WORKSTATION_CONNECT_TIMEOUT}',
        '-o', 'BatchMode=yes',
        '-p', str(port),
    ]
    if key_file:
        ssh_cmd.extend(['-i', key_file, '-o', 'IdentitiesOnly=yes'])

    ssh_cmd.append(f'{user}@{host}')
    ssh_cmd.append(command)

    completed = subprocess.run(
        ssh_cmd,
        capture_output=True,
        text=True,
        encoding='utf-8',
        errors='replace',
        timeout=timeout,
    )
    return completed.returncode, completed.stdout, completed.stderr


def _run_remote_or_raise(command: str, timeout: int = 20) -> str:
    code, out, err = _ssh_exec(command, timeout=timeout)
    if code != 0:
        message = (err or out or '远程命令执行失败').strip()
        raise RuntimeError(message)
    return out


def _parse_vmrun_list(output: str):
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    if not lines:
        return set()
    vmx_paths = set()
    for line in lines[1:]:
        vmx_paths.add(line)
    return vmx_paths


def _read_vmx_config(vmx_path: str):
    quoted = _shell_quote(vmx_path)
    cmd = (
        "awk -F= '/^(displayName|memsize|numvcpus|guestOS)[[:space:]]*=/{"
        "k=$1; v=$2; "
        "gsub(/^[ \\t\"]+|[ \\t\"]+$/, \"\", k);"
        "gsub(/^[ \\t\"]+|[ \\t\"]+$/, \"\", v);"
        "print k \"=\" v}' "
        f"{quoted} 2>/dev/null"
    )
    out = _run_remote_or_raise(cmd, timeout=12)
    data = {}
    for line in out.splitlines():
        if '=' in line:
            k, v = line.split('=', 1)
            data[k.strip()] = v.strip()
    return data


def _get_running_process_stats():
    """返回 {vmx_path: {'cpu_percent': float, 'rss_kb': int, 'elapsed_sec': int}}"""
    cmd = "ps -eo etimes=,pcpu=,rss=,args= | grep '[v]mware-vmx' || true"
    out = _run_remote_or_raise(cmd, timeout=12)
    result = {}
    for raw in out.splitlines():
        line = raw.strip()
        if not line:
            continue
        parts = line.split(None, 3)
        if len(parts) < 4:
            continue
        etimes_text, pcpu_text, rss_text, args_text = parts
        match = re.search(r'(/.*?\.vmx)', args_text)
        if not match:
            continue
        vmx_path = match.group(1).replace('\\ ', ' ')
        try:
            result[vmx_path] = {
                'cpu_percent': float(pcpu_text),
                'rss_kb': int(float(rss_text)),
                'elapsed_sec': int(float(etimes_text)),
            }
        except ValueError:
            continue
    return result


def _collect_workstation_vms():
    vmrun_out = _run_remote_or_raise(
        f"{shlex.quote(VMRUN_CMD)} -T {shlex.quote(VMRUN_TARGET)} list",
        timeout=12,
    )
    running_vmx = _parse_vmrun_list(vmrun_out)

    now_ts = time.time()
    if now_ts - _last_vmx_cache['timestamp'] < VMX_CACHE_TTL:
        all_vmx = list(_last_vmx_cache['vmx_paths'])
    else:
        find_parts = []
        for root in VM_SCAN_ROOTS:
            find_parts.append(f"find {_shell_quote(root)} -type f -name '*.vmx' 2>/dev/null")
        find_cmd = ' ; '.join(find_parts) + ' | sort -u'
        all_vmx_out = _run_remote_or_raise(find_cmd, timeout=20)
        all_vmx = [line.strip() for line in all_vmx_out.splitlines() if line.strip()]
        _last_vmx_cache['timestamp'] = now_ts
        _last_vmx_cache['vmx_paths'] = list(all_vmx)

    for path in sorted(running_vmx):
        if path not in all_vmx:
            all_vmx.append(path)

    proc_stats = _get_running_process_stats()
    now = datetime.now()
    vms = []

    for vmx_path in all_vmx:
        cfg = {}
        try:
            cfg = _read_vmx_config(vmx_path)
        except Exception:
            cfg = {}

        vm_name = cfg.get('displayName') or os.path.splitext(os.path.basename(vmx_path))[0]
        cpu_count = int(cfg.get('numvcpus', '0') or 0)
        memory_mb = int(cfg.get('memsize', '0') or 0)
        guest_os = cfg.get('guestOS', 'Unknown')

        power_state = 'poweredOn' if vmx_path in running_vmx else 'poweredOff'
        stat = proc_stats.get(vmx_path)

        cpu_percent = round(stat['cpu_percent'], 2) if stat else 0
        memory_usage_mb = int((stat['rss_kb'] / 1024)) if stat else 0
        memory_usage_percent = round((memory_usage_mb / memory_mb) * 100, 2) if memory_mb > 0 else 0

        boot_time = None
        uptime = None
        if stat:
            elapsed = max(stat['elapsed_sec'], 0)
            boot_dt = now - timedelta(seconds=elapsed)
            boot_time = boot_dt.strftime('%Y-%m-%d %H:%M:%S')
            uptime = str(timedelta(seconds=elapsed))

        vms.append({
            'name': vm_name,
            'power_state': power_state,
            'cpu_count': cpu_count,
            'cpu_usage_mhz': 0,
            'cpu_usage_percent': cpu_percent,
            'memory_mb': memory_mb,
            'memory_usage_mb': memory_usage_mb,
            'memory_usage_percent': memory_usage_percent,
            'guest_os': guest_os,
            'boot_time': boot_time,
            'uptime': uptime,
            'ip_address': 'N/A',
            'tools_status': 'Unknown',
            'vmx_path': vmx_path,
        })

    return sorted(vms, key=lambda x: x['name'].lower())

@app.route('/')
def index():
    """主页"""
    return render_template('index.html')

@app.route('/api/vms')
def get_vms():
    """获取 VMware Workstation 虚拟机信息"""
    try:
        now_ts = time.time()
        if now_ts - _last_vms_cache['timestamp'] < VM_CACHE_TTL:
            vms_info = _last_vms_cache['vms']
        else:
            vms_info = _collect_workstation_vms()
            _last_vms_cache['timestamp'] = now_ts
            _last_vms_cache['vms'] = vms_info
        return jsonify({
            'success': True,
            'timestamp': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            'vms': vms_info
        })
        
    except Exception as e:
        # 若采集失败，回退最近缓存，避免前端一直转圈
        if _last_vms_cache['vms']:
            return jsonify({
                'success': True,
                'timestamp': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                'vms': _last_vms_cache['vms'],
                'warning': f'使用缓存数据：{e}'
            })
        return jsonify({'success': False, 'error': str(e)}), 500


@app.route('/api/connection-check')
def connection_check():
    try:
        whoami = _run_remote_or_raise('whoami', timeout=10).strip()
        vmrun_path = _run_remote_or_raise(f"command -v {shlex.quote(VMRUN_CMD)}", timeout=10).strip()
        vmrun_out = _run_remote_or_raise(
            f"{shlex.quote(VMRUN_CMD)} -T {shlex.quote(VMRUN_TARGET)} list",
            timeout=12,
        )
        running = len(_parse_vmrun_list(vmrun_out))

        return jsonify({
            'success': True,
            'target': {
                'host': WORKSTATION_CONFIG['host'],
                'port': WORKSTATION_CONFIG['port'],
                'timeout_sec': WORKSTATION_CONNECT_TIMEOUT,
            },
            'ssh': {
                'user': whoami,
            },
            'workstation': {
                'vmrun': vmrun_path,
                'vmrun_cmd': VMRUN_CMD,
                'vmrun_target': VMRUN_TARGET,
                'running_vms': running,
            },
        })
    except Exception as e:
        return jsonify({
            'success': False,
            'error': f'{type(e).__name__}: {e}',
            'target': {
                'host': WORKSTATION_CONFIG['host'],
                'port': WORKSTATION_CONFIG['port'],
                'timeout_sec': WORKSTATION_CONNECT_TIMEOUT,
            },
            'diagnostic': {
                'paramiko_available': paramiko is not None,
                'ssh_key_configured': bool(WORKSTATION_CONFIG.get('ssh_key')),
                'password_configured': bool(WORKSTATION_CONFIG.get('password')),
                'configured_user': WORKSTATION_CONFIG.get('user'),
                'configured_ssh_key': WORKSTATION_CONFIG.get('ssh_key') or None,
                'legacy_VMWARE_PORT_env': os.getenv('VMWARE_PORT'),
                'vmrun_cmd': VMRUN_CMD,
                'vmrun_target': VMRUN_TARGET,
            },
        }), 500

@app.route('/api/vm/<vm_name>')
def get_vm_detail(vm_name):
    """获取单个虚拟机详细信息"""
    try:
        for vm_info in _collect_workstation_vms():
            if vm_info['name'] == vm_name:
                return jsonify({
                    'success': True,
                    'vm': vm_info
                })
        return jsonify({
            'success': False,
            'error': '未找到虚拟机'
        }), 404
        
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500

if __name__ == '__main__':
    flask_host = os.getenv('FLASK_HOST', '0.0.0.0')
    flask_port = int(os.getenv('FLASK_PORT', '5000'))
    flask_debug = os.getenv('FLASK_DEBUG', 'True').lower() in ('1', 'true', 'yes', 'y', 'on')
    app.run(host=flask_host, port=flask_port, debug=flask_debug)
