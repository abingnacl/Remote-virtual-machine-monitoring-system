# VMware虚拟机监控系统

一个基于Flask的Web应用，用于实时监控VMware虚拟机的状态信息。

## 功能特性

- ✅ 实时显示虚拟机开关机状态
- ✅ 监控CPU使用率和核心数
- ✅ 监控内存使用率和总容量
- ✅ 显示虚拟机开机时间和运行时长
- ✅ 显示虚拟机IP地址和操作系统
- ✅ 自动刷新（每30秒）
- ✅ 美观的响应式界面

## 系统要求

- Python 3.7+
- VMware ESXi / vCenter Server
- 网络连接到VMware服务器

## 安装步骤

### 1. 安装Python依赖

```bash
pip install -r requirements.txt
```

### 2. 配置VMware连接信息

打开 `app.py` 文件，修改以下配置：

```python
VMWARE_CONFIG = {
    'host': '192.168.1.100',  # 修改为你的VMware服务器IP
    'user': 'root',            # 修改为你的用户名
    'password': 'password',    # 修改为你的密码
    'port': 443
}
```

### 3. 启动应用

```bash
python app.py
```

### 4. 访问监控页面

打开浏览器，访问：
```
http://localhost:5000
```

如果需要从其他电脑访问，使用：
```
http://<你的电脑IP>:5000
```

## 支持的VMware版本

- VMware ESXi 6.0+
- VMware vCenter Server 6.0+
- VMware Workstation (需要开启API)

## API接口说明

### 获取所有虚拟机信息
```
GET /api/vms
```

返回示例：
```json
{
  "success": true,
  "timestamp": "2026-03-04 10:30:00",
  "vms": [
    {
      "name": "VM-001",
      "power_state": "poweredOn",
      "cpu_count": 4,
      "cpu_usage_percent": 25.5,
      "memory_mb": 8192,
      "memory_usage_percent": 45.2,
      "boot_time": "2026-03-04 08:00:00",
      "uptime": "2:30:00",
      "ip_address": "192.168.1.101",
      "guest_os": "Ubuntu Linux (64-bit)"
    }
  ]
}
```

### 获取单个虚拟机信息
```
GET /api/vm/<vm_name>
```

## 故障排除

### 连接失败
- 检查VMware服务器IP地址是否正确
- 确认用户名和密码正确
- 检查防火墙是否允许443端口
- 确认VMware API服务已启动

### SSL证书错误
代码已禁用SSL证书验证，适用于自签名证书的环境。生产环境建议配置正确的证书。

### 虚拟机信息不完整
- 确认VMware Tools已安装并运行
- 某些信息需要虚拟机处于运行状态

## 安全建议

1. 不要在公网直接暴露此应用
2. 使用强密码
3. 考虑添加用户认证
4. 生产环境应使用HTTPS
5. 定期更新依赖包

## 项目结构

```
ware/
├── app.py              # Flask后端应用
├── templates/
│   └── index.html      # 前端监控页面
├── requirements.txt    # Python依赖
├── config.md          # 配置说明
├── .env.example       # 环境变量示例
└── README.md          # 项目说明
```

## 许可证

MIT License

## 作者

AI Assistant

## 更新日志

### v1.0.0 (2026-03-04)
- 初始版本
- 支持基本的虚拟机监控功能


## TODO

- 实现实时的CPU等读取,需要借助第三方软件或vmrun来实现
- 实现能够读取所有的虚拟机
